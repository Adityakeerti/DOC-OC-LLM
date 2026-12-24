"""Probe and train resumable, micro-batch-one Gemma language adapters."""

import argparse
import hashlib
import json
import math
import random
import tempfile
import time
from pathlib import Path

from training.finetune_marksheets import (
    MODEL_ID,
    MODEL_REVISION,
    add_adapter,
    completion_batch,
    completion_loss,
    cuda_stats,
    load_base,
    load_split,
)


def fingerprint(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def configuration(args):
    return {
        **{name: getattr(args, name) for name in (
            "model", "revision", "rank", "target", "epochs", "grad_accum",
            "learning_rate", "warmup_ratio", "max_grad_norm", "seed"
        )},
        "train_sha256": fingerprint(args.train),
        "validation_sha256": fingerprint(args.validation),
    }


def epoch_order(records, seed, epoch):
    order = list(records)
    random.Random(seed + epoch).shuffle(order)
    return order


def accumulation_windows(records, size):
    for offset in range(0, len(records), size):
        yield records[offset:offset + size]


def emit(**values):
    print(json.dumps(values), flush=True)


def save_checkpoint(root, epoch, model, optimizer, scheduler, config, steps):
    import torch

    root.mkdir(parents=True, exist_ok=True)
    destination = root / f"epoch-{epoch}"
    if destination.exists():
        raise FileExistsError("Epoch checkpoint already exists")
    # Same-filesystem rename makes either the whole checkpoint or no checkpoint
    # visible, including optimizer and scheduler state.
    with tempfile.TemporaryDirectory(dir=root, prefix=".checkpoint-") as directory:
        temporary = Path(directory)
        model.save_pretrained(temporary, safe_serialization=True)
        torch.save({
            "configuration": config,
            "epoch": epoch,
            "optimizer_steps": steps,
            "optimizer": optimizer.state_dict(),
            "scheduler": scheduler.state_dict(),
            "random_state": random.getstate(),
            "torch_rng": torch.get_rng_state(),
            "cuda_rng": torch.cuda.get_rng_state_all(),
        }, temporary / "trainer_state.pt")
        temporary.rename(destination)


def restore_checkpoint(path, model, optimizer, scheduler, config):
    import torch
    from peft import set_peft_model_state_dict
    from peft.utils.save_and_load import load_peft_weights

    path = Path(path)
    state = torch.load(path / "trainer_state.pt", map_location="cpu", weights_only=True)
    if state["configuration"] != config:
        raise ValueError("Resume configuration or approved manifests changed")
    weights = load_peft_weights(str(path), device="cpu", local_files_only=True)
    result = set_peft_model_state_dict(model, weights)
    if result.unexpected_keys or any(".lora_" in key for key in result.missing_keys):
        raise ValueError("Resume adapter does not match the configured trainable modules")
    optimizer.load_state_dict(state["optimizer"])
    scheduler.load_state_dict(state["scheduler"])
    random.setstate(state["random_state"])
    torch.set_rng_state(state["torch_rng"])
    torch.cuda.set_rng_state_all(state["cuda_rng"])
    return state["epoch"], state["optimizer_steps"]


def memory_snapshot():
    import torch

    torch.cuda.synchronize()
    free, _ = torch.cuda.mem_get_info()
    return {
        "peak_allocated_mib": round(torch.cuda.max_memory_allocated() / 2**20, 1),
        "peak_reserved_mib": round(torch.cuda.max_memory_reserved() / 2**20, 1),
        "min_device_free_mib": round(free / 2**20, 1),
    }


def merge_memory(summary, sample):
    for key in ("peak_allocated_mib", "peak_reserved_mib"):
        summary[key] = max(summary[key], sample[key])
    summary["min_device_free_mib"] = min(
        summary["min_device_free_mib"], sample["min_device_free_mib"]
    )


def train(args, records):
    import torch
    from transformers import get_cosine_schedule_with_warmup

    started = time.monotonic()
    random.seed(args.seed)
    torch.manual_seed(args.seed)
    phase = "load"
    try:
        cuda_stats("before_load")
        base, processor = load_base(args.model, args.revision)
        cuda_stats("loaded_base")
        phase = "add_adapter"
        model = add_adapter(base, args.rank, args.target)
        model.train()
        base.model.vision_tower.eval()
        if base.model.audio_tower is not None:
            base.model.audio_tower.eval()
        parameters = [p for p in model.parameters() if p.requires_grad]
        count = sum(p.numel() for p in parameters)
        optimizer = torch.optim.AdamW(parameters, lr=args.learning_rate, foreach=False)
        total_steps = math.ceil(len(records) / args.grad_accum) * args.epochs
        warmup = min(math.ceil(total_steps * args.warmup_ratio), total_steps - 1)
        scheduler = get_cosine_schedule_with_warmup(optimizer, warmup, total_steps)
        config = configuration(args)
        completed = steps = 0
        if args.resume:
            completed, steps = restore_checkpoint(args.resume, model, optimizer, scheduler, config)
        emit(phase="configuration", trainable_parameters=count, total_steps=total_steps,
             warmup_steps=warmup, resumed_epoch=completed)
        summary = memory_snapshot()
        if args.probe:
            phase = "probe_batch_selection"
            probe = max(
                (completion_batch(processor, row) for row in records),
                key=lambda entry: entry[0]["input_ids"].numel(),
            )
        for epoch in range(completed + 1, args.stop_after_epoch + 1):
            order = epoch_order(records, args.seed, epoch)
            windows = [[probe] * args.grad_accum] if args.probe else accumulation_windows(order, args.grad_accum)
            for window in windows:
                torch.cuda.reset_peak_memory_stats()
                optimizer.zero_grad(set_to_none=True)
                losses = []
                input_tokens = []
                step_started = time.monotonic()
                for item in window:
                    phase = "batch"
                    batch, target, width = item if args.probe else completion_batch(processor, item)
                    batch = batch.to(device="cuda", dtype=torch.bfloat16)
                    target = target.to("cuda")
                    phase = "forward"
                    loss = completion_loss(model, batch, target, width)
                    value = loss.item()
                    if not math.isfinite(value):
                        raise RuntimeError("Non-finite completion loss")
                    losses.append(value)
                    input_tokens.append(batch["input_ids"].numel())
                    phase = "backward"
                    # Normalize by actual window length, including a short last window.
                    (loss / len(window)).backward()
                    del batch, target, loss
                    merge_memory(summary, memory_snapshot())
                phase = "optimizer"
                norm = torch.nn.utils.clip_grad_norm_(
                    parameters, args.max_grad_norm, error_if_nonfinite=True, foreach=False
                )
                learning_rate = optimizer.param_groups[0]["lr"]
                optimizer.step()
                scheduler.step()
                steps += 1
                merge_memory(summary, memory_snapshot())
                emit(phase="optimizer_step", epoch=epoch, step=steps, micro_batches=len(window),
                     loss=sum(losses) / len(losses), input_tokens=max(input_tokens),
                     learning_rate=learning_rate, grad_norm=norm.item(),
                     elapsed_seconds=round(time.monotonic() - step_started, 3))
                cuda_stats("completed_step")
                optimizer.zero_grad(set_to_none=True)
                if args.probe:
                    emit(phase="run_summary", elapsed_seconds=round(time.monotonic() - started, 3),
                         trainable_parameters=count, epochs_completed=completed,
                         optimizer_steps=steps, **summary)
                    return
            phase = "save_checkpoint"
            save_checkpoint(args.output, epoch, model, optimizer, scheduler, config, steps)
            completed = epoch
            emit(phase="epoch_completed", epoch=epoch, optimizer_steps=steps,
                 elapsed_seconds=round(time.monotonic() - started, 3), **summary)
        emit(phase="run_summary", elapsed_seconds=round(time.monotonic() - started, 3),
             trainable_parameters=count, epochs_completed=completed, optimizer_steps=steps, **summary)
    except torch.cuda.OutOfMemoryError:
        cuda_stats(f"out_of_memory_{phase}")
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train", required=True, type=Path)
    parser.add_argument("--validation", required=True, type=Path)
    parser.add_argument("--model", default=MODEL_ID)
    parser.add_argument("--revision", default=MODEL_REVISION)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--rank", type=int, default=8)
    parser.add_argument("--target", choices=("attention", "broad"), default="attention")
    parser.add_argument("--epochs", type=int, default=4)
    parser.add_argument("--stop-after-epoch", type=int)
    parser.add_argument("--grad-accum", type=int, default=2)
    parser.add_argument("--learning-rate", type=float, default=2e-4)
    parser.add_argument("--warmup-ratio", type=float, default=0.1)
    parser.add_argument("--max-grad-norm", type=float, default=1.0)
    parser.add_argument("--seed", type=int, default=4050)
    parser.add_argument("--probe", action="store_true")
    parser.add_argument("--resume", type=Path)
    parser.add_argument("--check-splits", action="store_true")
    args = parser.parse_args(argv)
    if args.stop_after_epoch is None:
        args.stop_after_epoch = args.epochs
    if min(args.rank, args.epochs, args.grad_accum, args.stop_after_epoch) < 1:
        parser.error("rank, epochs, stop-after-epoch and gradient accumulation must be positive")
    if args.stop_after_epoch > args.epochs:
        parser.error("stop-after-epoch must not exceed planned epochs")
    if not all(math.isfinite(value) and value > 0 for value in (args.learning_rate, args.max_grad_norm)):
        parser.error("learning rate and max gradient norm must be finite and positive")
    if not 0 <= args.warmup_ratio < 1:
        parser.error("warmup ratio must be in [0, 1)")
    if not args.output.resolve().is_relative_to(Path("training/data").resolve()):
        parser.error("checkpoints must stay under ignored training/data")
    if args.probe and args.resume:
        parser.error("memory probes start from the pretrained model")
    if not args.probe and not args.check_splits:
        if args.resume:
            if args.resume.resolve().parent != args.output.resolve():
                parser.error("resume checkpoint must belong to this run")
            if not args.resume.joinpath("trainer_state.pt").is_file():
                parser.error("resume checkpoint is incomplete")
            if args.output.joinpath(f"epoch-{args.stop_after_epoch}").exists():
                parser.error("requested final epoch already exists")
        elif args.output.exists() and any(args.output.glob("epoch-*")):
            parser.error("new run already has epoch checkpoints; use --resume")
    records = load_split(args.train, "train")
    validation = load_split(args.validation, "validation")
    if {r["group"] for r in records} & {r["group"] for r in validation}:
        parser.error("train and validation groups overlap")
    if {r["id"] for r in records} & {r["id"] for r in validation}:
        parser.error("train and validation IDs overlap")
    emit(train_records=len(records), validation_records=len(validation))
    if not args.check_splits:
        train(args, records)


if __name__ == "__main__":
    main()
