"""Run sequential, measured QLoRA sweeps and select using validation only."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from training.score_marksheets import read_jsonl, score_predictions
from training.finetune_marksheets import MODEL_ID, MODEL_REVISION, load_split


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save_json(path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2)
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def validation_key(metrics):
    """Count each reviewed leaf once; ignore aggregate and diagnostic buckets."""
    raw = metrics["raw"]
    fields = raw["fields"]
    leaves = [key for key in fields if key in ("board", "examination") or (
        key.count(".") == 1 and key.startswith(("student_info.", "subjects.", "result."))
    )]
    return (
        raw["exact_record"]["correct"],
        sum(fields[key]["correct"] for key in leaves),
        fields.get("subjects.total.printed_numeric", {}).get("correct", 0),
    )


def adapter_key(candidate):
    return (*validation_key(candidate["metrics"]), -candidate["trainable_parameters"], -candidate["epoch"])


def log_stats(path):
    entries = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("{"):
            try:
                entries.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    phase = [row for row in entries if row.get("phase") == "completed_step"]
    summaries = [row for row in entries if row.get("phase") == "run_summary"]
    trainable = [row["trainable_parameters"] for row in entries if "trainable_parameters" in row]
    result = {
        "steps": len(phase),
        "peak_allocated_mib": max((row.get("peak_allocated_mib", 0) for row in phase), default=None),
        "peak_reserved_mib": max((row.get("peak_reserved_mib", 0) for row in phase), default=None),
        "min_free_mib": min((row.get("device_free_mib", float("inf")) for row in phase), default=None),
        "trainable_parameters": trainable[-1] if trainable else None,
        "trainer_summary": summaries[-1] if summaries else None,
        "oom": any(str(row.get("phase", "")).startswith("out_of_memory") for row in entries),
    }
    if summaries:
        summary = summaries[-1]
        result["peak_allocated_mib"] = max(result["peak_allocated_mib"] or 0, summary["peak_allocated_mib"])
        result["peak_reserved_mib"] = max(result["peak_reserved_mib"] or 0, summary["peak_reserved_mib"])
        result["min_free_mib"] = min(result["min_free_mib"] or float("inf"), summary["min_device_free_mib"])
    return result


def run_logged(command, path):
    """Keep subprocess output (including errors) private and record real wall time."""
    started = time.monotonic()
    with path.open("x", encoding="utf-8") as stream:
        result = subprocess.run(command, stdout=stream, stderr=subprocess.STDOUT,
                                env={**os.environ, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_VERBOSITY": "error"})
    return {"returncode": result.returncode, "wall_seconds": round(time.monotonic() - started, 3),
            "command": command, "log": str(path)}


def new_attempt(directory, stem, suffix):
    attempt = 1
    while (path := directory / f"{stem}-{attempt}{suffix}").exists() or path.with_suffix(".log").exists():
        attempt += 1
    return path


def trainer_command(args, rank, target, directory):
    return [sys.executable, "-m", "training.optimize_marksheets", "--train", str(args.train),
            "--validation", str(args.validation), "--model", args.model, "--revision", args.revision,
            "--output", str(directory), "--epochs", str(args.epochs), "--rank", str(rank),
            "--target", target, "--grad-accum", str(args.grad_accum), "--learning-rate", str(args.learning_rate),
            "--seed", str(args.seed), "--warmup-ratio", str(args.warmup_ratio),
            "--max-grad-norm", str(args.max_grad_norm)]


def evaluate(args, directory, run, adapter=None):
    predictions = new_attempt(directory, run, ".raw.private.jsonl")
    log = predictions.with_suffix(".log")
    cmd = [sys.executable, "-m", "training.score_marksheets", "infer", "--backend", "transformers",
           "--model", args.model, "--revision", args.revision, "--labels", str(args.validation),
           "--predictions", str(predictions)]
    if adapter is not None:
        cmd.extend(("--adapter", str(adapter)))
    result = run_logged(cmd, log)
    if result["returncode"] != 0:
        raise RuntimeError(f"Validation inference failed; see local {log}")
    labels = read_jsonl(args.validation)
    try:
        raw = read_jsonl(predictions)
    except (OSError, ValueError) as error:
        raise RuntimeError(f"Validation predictions unreadable; see local {log}") from error
    if labels.keys() != raw.keys():
        raise RuntimeError("Validation output incomplete")
    metrics = score_predictions(labels, raw)
    if metrics["generation_successes"] != len(labels):
        raise RuntimeError("Validation inference failed on one or more images")
    result.update(metrics=metrics, predictions=str(predictions))
    save_json(predictions.with_suffix(".metrics.json"), metrics)
    return result


def assert_private_path(path, root):
    if not path.resolve().is_relative_to(Path(root).resolve()):
        raise ValueError(f"Output must remain under ignored {root}")


def experiment_spec(args):
    paths = [args.train, args.validation, Path("training/optimize_marksheets.py"), Path(__file__),
             Path("training/finetune_marksheets.py"), Path("training/score_marksheets.py"),
             Path("training/marksheet_format.py"), Path("pipeline/preprocess.py"),
             Path("pipeline/validate.py"), Path("training/requirements-finetuning.txt")]
    return {"hashes": {str(path): file_hash(path) for path in paths},
            "parameters": {name: str(value) if isinstance(value, Path) else value
                           for name, value in vars(args).items() if name != "resume"}}


def run(args):
    assert_private_path(args.output, "training/data")
    assert_private_path(args.results, "results")
    train = load_split(args.train, "train")
    validation = load_split(args.validation, "validation")
    if {row["id"] for row in train} & {row["id"] for row in validation} or (
        {row["group"] for row in train} & {row["group"] for row in validation}
    ):
        raise ValueError("Training and validation overlap")
    spec = experiment_spec(args)
    state_path = args.output / "sweep.private.json"
    if args.resume:
        state = json.loads(state_path.read_text(encoding="utf-8"))
        if state["spec"] != spec:
            raise ValueError("Resume configuration or approved data changed")
    else:
        args.output.mkdir(parents=True, exist_ok=False)
        state = {"spec": spec, "runs": {}, "baseline": None, "selected": None}
        save_json(state_path, state)
    args.results.mkdir(parents=True, exist_ok=True)
    if state["baseline"] is None:
        state["baseline"] = evaluate(args, args.results, "base-validation")
        save_json(state_path, state)
        print(f"Base validation: {validation_key(state['baseline']['metrics'])}", flush=True)
    candidates = []
    for target in args.targets:
        for rank in args.ranks:
            name = f"{target}-r{rank}"
            directory = args.output / name
            logs = args.results / name
            logs.mkdir(exist_ok=True)
            config = state["runs"].setdefault(name, {"rank": rank, "target": target, "probe": None, "epochs": [], "status": "pending"})
            command = trainer_command(args, rank, target, directory)
            if config["status"] in ("completed", "early_stop"):
                candidates.extend(config["epochs"])
                continue
            if config["status"] in ("probe_failed", "unsafe_memory", "train_failed"):
                continue
            if config["status"] == "validation_failed" and args.resume:
                config["status"] = "training"
            if config["probe"] is None:
                probe_log = new_attempt(logs, "probe", ".private.log")
                probe = run_logged(command + ["--probe"], probe_log)
                probe.update(log_stats(probe_log))
                config["probe"] = probe
                if probe["returncode"] or not probe["steps"] or not probe["trainable_parameters"]:
                    config["status"] = "probe_failed"
                elif probe["min_free_mib"] < args.min_free_mib:
                    config["status"] = "unsafe_memory"
                else:
                    config["status"] = "training"
                save_json(state_path, state)
                print(f"{name}: probe {config['status']} ({probe['peak_reserved_mib']} MiB reserved, {probe['min_free_mib']} MiB free)", flush=True)
            if config["status"] != "training":
                continue
            for epoch in range(len(config["epochs"]) + 1, args.epochs + 1):
                adapter = directory / f"epoch-{epoch}"
                marker = adapter / "trainer_state.pt"
                train_cmd = command + ["--stop-after-epoch", str(epoch)]
                if epoch > 1:
                    train_cmd += ["--resume", str(directory / f"epoch-{epoch-1}")]
                pending = config.get("pending_training")
                if pending and pending["epoch"] == epoch and marker.is_file() and (adapter / "adapter_model.safetensors").is_file():
                    training = pending.get("result")
                    if training is None:
                        train_log = Path(pending["log"])
                        training = {"returncode": 0, "wall_seconds": None, "command": train_cmd,
                                    "log": str(train_log), **log_stats(train_log)}
                        print(f"{name}: recovered checkpoint for epoch {epoch}", flush=True)
                else:
                    train_log = new_attempt(logs, f"train-epoch-{epoch}", ".private.log")
                    config["pending_training"] = {"epoch": epoch, "log": str(train_log)}
                    save_json(state_path, state)
                    if epoch == 1 and directory.exists() and not marker.is_file():
                        archived = new_attempt(args.output, f"{name}-interrupted", "")
                        directory.rename(archived)
                    training = run_logged(train_cmd, train_log)
                    training.update(log_stats(train_log))
                config["pending_training"]["result"] = training
                save_json(state_path, state)
                if training["returncode"] or not marker.is_file() or not (adapter / "adapter_model.safetensors").is_file() or not training["steps"]:
                    config["status"] = "train_failed"
                    save_json(state_path, state)
                    break
                if training["min_free_mib"] < args.min_free_mib:
                    config["status"] = "unsafe_memory"
                    save_json(state_path, state)
                    break
                try:
                    evaluation = evaluate(args, logs, f"validation-epoch-{epoch}", adapter)
                except RuntimeError:
                    config["status"] = "validation_failed"
                    save_json(state_path, state)
                    break
                result = {"epoch": epoch, "adapter": str(adapter), "rank": rank, "target": target,
                          "trainable_parameters": config["probe"]["trainable_parameters"], "training": training, **evaluation}
                config["epochs"].append(result)
                config["pending_training"] = None
                best = max(config["epochs"], key=adapter_key)
                if epoch - best["epoch"] >= args.patience:
                    config["status"] = "early_stop"
                elif epoch == args.epochs:
                    config["status"] = "completed"
                save_json(state_path, state)
                print(f"{name} epoch {epoch}: {validation_key(result['metrics'])}", flush=True)
                if config["status"] == "early_stop":
                    break
            if config["status"] in ("completed", "early_stop"):
                candidates.extend(config["epochs"])
    if candidates:
        state["selected"] = max(candidates, key=adapter_key)
        save_json(state_path, state)
        selected = state["selected"]
        print(f"Selected {selected['target']}-r{selected['rank']} epoch {selected['epoch']}: {validation_key(selected['metrics'])}", flush=True)
    else:
        raise RuntimeError("No configuration completed reliably")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", type=Path, required=True)
    parser.add_argument("--validation", type=Path, required=True)
    parser.add_argument("--model", default=MODEL_ID)
    parser.add_argument("--revision", default=MODEL_REVISION)
    parser.add_argument("--output", type=Path, default=Path("training/data/marksheet-sweep"))
    parser.add_argument("--results", type=Path, default=Path("results/finetuning/marksheet-sweep"))
    parser.add_argument("--ranks", type=int, nargs="+", default=[8, 16, 32, 64])
    parser.add_argument("--targets", choices=("attention", "broad"), nargs="+", default=["attention", "broad"])
    parser.add_argument("--epochs", type=int, default=4)
    parser.add_argument("--grad-accum", type=int, default=2)
    parser.add_argument("--patience", type=int, default=2)
    parser.add_argument("--learning-rate", type=float, default=2e-4)
    parser.add_argument("--seed", type=int, default=4050)
    parser.add_argument("--warmup-ratio", type=float, default=.1)
    parser.add_argument("--max-grad-norm", type=float, default=1.)
    parser.add_argument("--min-free-mib", type=int, default=512)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if min(args.ranks + [args.epochs, args.grad_accum, args.patience, args.min_free_mib]) < 1:
        parser.error("Ranks, epochs, accumulation, patience and memory limit must be positive")
    os.umask(0o077)
    run(args)


if __name__ == "__main__":
    main()
