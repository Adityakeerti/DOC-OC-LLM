"""Run and score local Gemma marksheet predictions against reviewed JSONL."""

import argparse
from collections import defaultdict, deque
from decimal import Decimal
import json
from pathlib import Path
import re

from pipeline.preprocess import prepare
from pipeline.validate import validate
from training.marksheet_format import MARKSHEET_PROMPT, MARKSHEET_SCHEMA, marksheet_messages


MAX_NEW_TOKENS = 2048
MISSING = object()
NUMERIC = {
    "theory", "practical", "internal_assessment", "total", "max_marks",
    "total_obtained", "maximum_marks", "cgpa",
}
IDENTIFIER = {"code", "roll_no", "unique_id", "dob"}
COMPONENTS = {"theory", "practical", "internal_assessment"}
TOTALS = {"total", "total_obtained"}
JSON_FENCE = re.compile(r"\s*```(?:json)?[ \t]*\r?\n(.*?)\r?\n[ \t]*```\s*", re.I | re.S)


def read_jsonl(path):
    records = {}
    with Path(path).open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            try:
                row = json.loads(line)
                row_id = row["id"]
                if not isinstance(row_id, str) or not row_id or row_id in records:
                    raise ValueError
            except (KeyError, TypeError, ValueError):
                raise ValueError(f"Invalid JSONL record or duplicate ID at line {line_number}") from None
            records[row_id] = row
    return records


def _unique_keys(pairs):
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise ValueError("Duplicate JSON key")
        fields[key] = value
    return fields


def _invalid_constant(_value):
    raise ValueError("Non-JSON numeric constant")


def parse_raw(text):
    if not isinstance(text, str):
        return None
    fence = JSON_FENCE.fullmatch(text)
    if fence:
        text = fence.group(1)
    try:
        value = json.loads(text, object_pairs_hook=_unique_keys, parse_constant=_invalid_constant)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


def _text(value):
    return " ".join(value.casefold().split()) if isinstance(value, str) else None


def _number(value):
    if isinstance(value, (int, float, str)) and not isinstance(value, bool):
        text = str(value).strip()
        if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", text):
            return Decimal(text)
    return None


def _matches(field, expected, actual):
    if expected is None or actual is None or actual is MISSING:
        return expected is actual
    if field in IDENTIFIER:
        return isinstance(actual, str) and actual == expected
    if field in NUMERIC:
        number = _number(expected)
        return number is not None and number == _number(actual)
    return isinstance(actual, str) and _text(expected) == _text(actual)


def _row_key(row, field):
    if not isinstance(row, dict):
        return None
    value = row.get(field)
    if field == "name":
        value = _text(value)
    return value if isinstance(value, str) and value else None


def align_rows(expected, actual):
    """Pair name and code together first, then match by name or exact code."""
    matched = {}
    used = set()
    for fields in (("name", "code"), ("name",), ("code",)):
        actual_indices = defaultdict(deque)
        for index, row in enumerate(actual):
            key = tuple(_row_key(row, field) for field in fields)
            if index not in used and all(key):
                actual_indices[key].append(index)
        for index, row in enumerate(expected):
            key = tuple(_row_key(row, field) for field in fields)
            if index not in matched and actual_indices[key]:
                partner = actual_indices[key].popleft()
                matched[index] = actual[partner]
                used.add(partner)
    return matched, len(actual) - len(used)


def _object(value):
    return value if isinstance(value, dict) else {}


def _field_group(section, field):
    if section == "student_info":
        return "identity"
    if section == "subjects" and field == "code":
        return "subject_codes"
    if section == "subjects" and field in COMPONENTS:
        return "component_marks"
    if field in TOTALS:
        return "totals"
    return None


def _score_view(labels, outputs):
    counts = defaultdict(lambda: {"correct": 0, "reviewed": 0})
    exact = reviewed_records = parsed = missing = extra = partial_unmatched = 0

    def add(key, correct):
        counts[key]["reviewed"] += 1
        counts[key]["correct"] += int(correct)

    for row_id, label in labels.items():
        expected = label["expected"]
        scope = label["label_scope"]
        if scope not in {"reviewed_record", "printed_subject_totals_only"}:
            raise ValueError("Unsupported label scope")
        complete = scope == "reviewed_record"
        output = outputs.get(row_id)
        parsed += int(output is not None)
        actual = _object(output)
        actual_rows = actual.get("subjects")
        actual_rows = actual_rows if isinstance(actual_rows, list) else []
        expected_rows = expected["subjects"]
        matched, unmatched = align_rows(expected_rows, actual_rows)
        missing += len(expected_rows) - len(matched)
        extra += unmatched if complete else 0
        partial_unmatched += unmatched if not complete else 0
        checks = []

        def score_fields(section, annotations, prediction):
            for field, value in annotations.items():
                if not complete and (section != "subjects" or field != "total"):
                    continue
                correct = _matches(field, value, prediction.get(field, MISSING))
                checks.append(correct)
                path = f"{section}.{field}" if section else field
                add(path, correct)
                group = _field_group(section, field)
                if group:
                    add(group, correct)
                if field in TOTALS:
                    add("reviewed_blank_totals" if value is None else "printed_numeric_totals", correct)
                    subtotal = "reviewed_blank" if value is None else "printed_numeric"
                    add(f"{path}.{subtotal}", correct)

        if complete:
            score_fields("", {
                key: val for key, val in expected.items()
                if key not in {"subjects", "student_info", "result"}
            }, actual)
            for section in ("student_info", "result"):
                score_fields(section, expected.get(section, {}), _object(actual.get(section)))
        for index, row in enumerate(expected_rows):
            score_fields("subjects", row, _object(matched.get(index)))
        if complete:
            reviewed_records += 1
            exact += int(output is not None and all(checks) and len(matched) == len(expected_rows) and not unmatched)

    return {
        "parsed_objects": parsed,
        "missing_reviewed_subject_rows": missing,
        "extra_subject_rows_on_reviewed_records": extra,
        "unmatched_subject_rows_on_totals_only_records": partial_unmatched,
        "exact_record": {"correct": exact, "reviewed": reviewed_records},
        "fields": dict(sorted(counts.items())),
    }


def score_predictions(labels, predictions):
    if predictions.keys() - labels.keys():
        raise ValueError("Predictions contain IDs outside the supplied label file")
    raw = {}
    validated = {}
    validation_errors = fenced_json_objects = 0
    for row_id, prediction in predictions.items():
        text = prediction.get("raw_text")
        parsed = parse_raw(text)
        raw[row_id] = parsed
        if parsed is not None:
            fenced_json_objects += int(JSON_FENCE.fullmatch(text) is not None)
            try:
                result, _ = validate(parsed)
                validated[row_id] = result.model_dump()
            except (TypeError, ValueError, AttributeError):
                validation_errors += 1
    return {
        "records": len(labels),
        "predictions_present": len(predictions),
        "generation_successes": sum(isinstance(row.get("raw_text"), str) for row in predictions.values()),
        "fenced_json_objects": fenced_json_objects,
        "validation_errors": validation_errors,
        "raw": _score_view(labels, raw),
        "validated": _score_view(labels, validated),
    }


def _gguf_generator(port):
    import httpx

    client = httpx.Client(timeout=180, follow_redirects=False, trust_env=False)

    def generate(image):
        from pipeline.extract import image_to_base64

        encoded = image_to_base64(image)
        response = client.post(
            f"http://127.0.0.1:{port}/v1/chat/completions",
            json={
                "messages": [{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{encoded}"}},
                    {"type": "text", "text": MARKSHEET_PROMPT},
                ]}],
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {"name": "marksheet", "strict": True, "schema": MARKSHEET_SCHEMA},
                },
                "temperature": 0.0,
                "max_tokens": MAX_NEW_TOKENS,
                "seed": 42,
            },
        )
        response.raise_for_status()
        choice = response.json()["choices"][0]
        return {"raw_text": choice["message"]["content"], "finish_reason": choice.get("finish_reason")}

    return generate


def _transformers_generator(adapter, model_id=None, revision=None, constrained_json=True):
    import torch

    from training.finetune_marksheets import MODEL_ID, MODEL_REVISION, load_adapter, load_base

    model, processor = load_base(model_id or MODEL_ID, revision or MODEL_REVISION)
    if adapter is not None:
        model = load_adapter(model, adapter)
    model.eval()
    compiled_grammar = None
    if constrained_json:
        import xgrammar
        from xgrammar.contrib.hf import LogitsProcessor

        tokenizer_info = xgrammar.TokenizerInfo.from_huggingface(
            processor.tokenizer,
            vocab_size=model.config.get_text_config().vocab_size,
            stop_token_ids=model.generation_config.eos_token_id,
        )
        compiled_grammar = xgrammar.GrammarCompiler(tokenizer_info).compile_json_schema(MARKSHEET_SCHEMA)

    def generate(image):
        inputs = processor.apply_chat_template(
            marksheet_messages(image),
            tokenize=True,
            add_generation_prompt=True,
            enable_thinking=False,
            return_dict=True,
            return_tensors="pt",
        ).to(device="cuda", dtype=torch.bfloat16)
        generation_options = {}
        if compiled_grammar is not None:
            # A fresh matcher is required for each independent image.
            generation_options["logits_processor"] = [LogitsProcessor(compiled_grammar)]
        with torch.inference_mode():
            generated = model.generate(
                **inputs, max_new_tokens=MAX_NEW_TOKENS, do_sample=False, **generation_options
            )
        new_tokens = generated[0, inputs.input_ids.shape[-1]:]
        return {
            "raw_text": processor.decode(new_tokens, skip_special_tokens=True, clean_up_tokenization_spaces=False),
            "finish_reason": "length" if len(new_tokens) == MAX_NEW_TOKENS else "stop",
        }

    return generate


def _infer(args, labels):
    import os

    if args.backend == "gguf" and any((args.adapter, args.model, args.revision)):
        raise ValueError("Choose the GGUF model when starting llama-server")
    if args.backend == "gguf" and args.unconstrained_json:
        raise ValueError("The GGUF backend always uses schema-constrained decoding")
    if args.adapter is not None and not args.adapter.is_dir():
        raise ValueError("The adapter must be a local directory")
    destination = args.predictions.resolve()
    private_root = Path("results").resolve()
    if not destination.is_relative_to(private_root):
        raise ValueError("Write raw predictions under the ignored results directory")
    old_umask = os.umask(0o077)
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        if args.backend == "gguf":
            generate = _gguf_generator(args.port)
        else:
            generate = _transformers_generator(
                args.adapter, args.model, args.revision, constrained_json=not args.unconstrained_json
            )
        with destination.open("x", encoding="utf-8") as stream:
            for index, (row_id, label) in enumerate(labels.items(), 1):
                try:
                    with prepare(label["image"]) as image:
                        prediction = generate(image)
                except Exception as error:
                    prediction = {"inference_error": type(error).__name__}
                stream.write(json.dumps({"id": row_id, **prediction}, ensure_ascii=False) + "\n")
                stream.flush()
                print(f"Processed {index}/{len(labels)}", flush=True)
    finally:
        os.umask(old_umask)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subcommands = parser.add_subparsers(dest="command", required=True)
    infer = subcommands.add_parser("infer")
    score = subcommands.add_parser("score")
    for command in (infer, score):
        command.add_argument("--labels", required=True, type=Path)
        command.add_argument("--predictions", required=True, type=Path)
    infer.add_argument("--backend", choices=("gguf", "transformers"), required=True)
    infer.add_argument("--port", default=18081, type=int)
    infer.add_argument("--adapter", type=Path)
    infer.add_argument("--model", help="Local Gemma checkpoint directory or cached HF identifier.")
    infer.add_argument("--revision", help="Gemma checkpoint revision, if using a cached HF identifier.")
    infer.add_argument("--unconstrained-json", action="store_true", help="Reproduce the earlier native free-decoding baseline.")
    score.add_argument("--scope", choices=("reviewed_record", "printed_subject_totals_only"))
    score.add_argument("--filter-predictions", action="store_true", help="Use a subset of a larger prediction file.")
    args = parser.parse_args()
    labels = read_jsonl(args.labels)
    if args.command == "infer":
        _infer(args, labels)
    else:
        predictions = read_jsonl(args.predictions)
        if args.scope:
            labels = {key: row for key, row in labels.items() if row["label_scope"] == args.scope}
        if args.filter_predictions or args.scope:
            predictions = {key: row for key, row in predictions.items() if key in labels}
        report = score_predictions(labels, predictions)
        print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
