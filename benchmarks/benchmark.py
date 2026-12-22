"""Field-level evaluation. Store only counts, case numbers and timings."""
import argparse
from collections import Counter, defaultdict, deque
from decimal import Decimal, InvalidOperation
import json
import os
import hashlib
from pathlib import Path
import sys
import time
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import prepare, extract, validate
from dataset.migrate_labels import read_gold
from dataset.groups import group_records, gold_path

STATUSES = ("PASS", "FAIL", "COMPARTMENT", "QUALIFIED")
SUFFIXES = {".jpg", ".jpeg", ".png", ".pdf"}
FIELDS = {
    "": ("board", "examination"),
    "student_info": ("name", "roll_no", "father_name", "mother_name", "school_name", "dob", "unique_id", "index_no"),
    "result": ("total_obtained", "maximum_marks", "percentage", "status", "cgpa", "counting_rule"),
}
NUMERIC = {"cgpa", "internal_assessment", "theory", "practical", "total", "max_marks", "total_obtained", "maximum_marks"}


def norm(value):
    return " ".join(str(value).casefold().split())


def equal(field, actual, expected):
    if actual is None or expected is None:
        return actual is expected
    if field in NUMERIC:
        try:
            a, b = Decimal(str(actual)), Decimal(str(expected))
            return a.is_finite() and b.is_finite() and a == b
        except InvalidOperation:
            return False
    return norm(actual) == norm(expected)


class Scores:
    """Count reviewed fields only. Missing expected values and surplus rows stay visible."""

    def __init__(self):
        self.statuses = Counter()
        self.status_correct = Counter()
        self.correct = Counter()
        self.expected = Counter()
        self.missing = self.extra = self.documents = self.exact = 0

    def add(self, prediction, gold):
        self.documents += 1
        exact = prediction is not None
        prediction = prediction if isinstance(prediction, dict) else {}

        def check(prefix, key, actual, expected, present=True):
            nonlocal exact
            label = prefix + key
            self.expected[label] += 1
            matched = present and equal(key, actual, expected)
            self.correct[label] += int(matched)
            exact &= matched
            if label == "result.status":
                status = norm(expected).upper()
                bucket = status if status in STATUSES else "OTHER"
                self.statuses[bucket] += 1
                self.status_correct[bucket] += int(matched)

        for group, fields in FIELDS.items():
            source = prediction.get(group) if group else prediction
            source = source if isinstance(source, dict) else {}
            target = gold.get(group, {}) if group else gold
            for field in fields:
                if field in target:
                    check(group + "." if group else "", field, source.get(field), target[field],
                          field in source)

        rows = defaultdict(deque)
        subjects = prediction.get("subjects")
        for row in subjects if isinstance(subjects, list) else []:
            row = row if isinstance(row, dict) else {}
            rows[norm(row.get("name"))].append(row)
        for target in gold["subjects"]:
            candidates = rows[norm(target["name"])]
            row = candidates.popleft() if candidates else {}
            self.missing += int(not row)
            for field in ("name", "code", "category", "theory", "practical", "internal_assessment",
                          "total", "max_marks", "grade"):
                if field in target:
                    check("subjects.", field, row.get(field), target[field], field in row)
        extra = sum(map(len, rows.values()))
        self.extra += extra
        self.exact += int(exact and not extra)

    def summary(self):
        return {
            "reviewed_documents": self.documents,
            "exact_documents": self.exact,
            "missing_subjects": self.missing,
            "extra_subjects": self.extra,
            "status_coverage": {
                key: {"expected": self.statuses[key], "correct": self.status_correct[key]}
                for key in (*STATUSES, "OTHER")
            },
            "untested_statuses": [key for key in STATUSES if not self.statuses[key]],
            "fields": {
                key: {"correct": self.correct[key], "expected": count,
                      "ratio": self.correct[key] / count}
                for key, count in sorted(self.expected.items())
            },
        }


def cases(dataset, split=None, labels=None):
    manifest = dataset / "manifest.json"
    if manifest.is_file():
        records = json.loads(manifest.read_text(encoding="utf-8"))["records"]
        if split:
            records = [r for r in group_records(dataset, records, labels)
                       if r["split"] == split and not r.get("duplicate_of")]
        return [dataset / r["filename"] for r in records]
    if split:
        raise ValueError("Split selection requires a manifest")
    return sorted(p for p in dataset.iterdir() if p.suffix.lower() in SUFFIXES)


def load_replay(folder):
    predictions = {}
    for path in sorted(folder.glob("*.jsonl")):
        if path.name == "needs_review.jsonl":
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            name = Path(record["image"]).name
            if name in predictions:
                raise ValueError("Duplicate image in replay")
            predictions[name] = json.loads(record["conversations"][-1]["value"])
    return predictions


from pipeline.extract import extraction_settings


def evaluate(paths, label_dir, replay=None, *, include_input_hashes=False):
    raw_scores, final_scores = Scores(), Scores()
    details = []
    stems = Counter(p.stem for p in paths)
    for number, path in enumerate(paths, 1):
        item = {"case": number, "warnings": 0}
        details.append(item)
        label = gold_path(label_dir, path.name, stems)
        gold = read_gold(label) if label.exists() else None
        item["labeled"] = gold is not None
        raw = final = None
        start = time.perf_counter()
        try:
            if not path.is_file():
                raise FileNotFoundError
            if include_input_hashes:
                with path.open("rb") as source:
                    item["input_sha256"] = hashlib.file_digest(source, "sha256").hexdigest()
            raw = replay[path.name] if replay is not None else extract(prepare(path))
            sheet, warnings = validate(raw)
            final = sheet.model_dump()
            item.update(status="completed", warnings=len(warnings))
        except Exception as exc:
            # Errors can include personal information. Record only the exception type.
            item.update(status="error", error=type(exc).__name__)
        item["seconds"] = round(time.perf_counter() - start, 3)
        if gold is not None:
            raw_scores.add(raw, gold)
            final_scores.add(final, gold)
    return {
        "mode": "stored target replay (not model accuracy)" if replay is not None else "live inference",
        "extraction_settings": extraction_settings() if replay is None else None,
        "requested": len(details),
        "completed": sum(i["status"] == "completed" for i in details),
        "with_warnings": sum(bool(i["warnings"]) for i in details),
        "unlabeled": sum(not i["labeled"] for i in details),
        "raw": raw_scores.summary(), "final": final_scores.summary(), "cases": details,
    }


def private_report(path, flags):
    return os.open(path, flags, 0o600)


def main(legacy=False):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output" if legacy else "dataset", nargs="?", type=Path,
                        default=None if legacy else Path("dataset"))
    parser.add_argument("--dataset" if legacy else "--output", type=Path,
                        default=Path("dataset") if legacy else None)
    parser.add_argument("--split", choices=["train", "validation", "test"])
    parser.add_argument("--labels", type=Path)
    parser.add_argument("--replay", type=Path, help="Directory of stored JSONL targets. No inference.")
    parser.add_argument("--include-input-hashes", action="store_true",
                        help="Keep file fingerprints in a private benchmark report.")
    args = parser.parse_args()
    if not args.dataset.is_dir():
        parser.error("Provide a local dataset directory")
    paths = cases(args.dataset, args.split, args.labels)
    if not paths:
        parser.error("No documents to evaluate")
    out = args.output or Path("results") / f"benchmark-{uuid4().hex}.json"
    if out.exists():
        parser.error("Report exists. Choose a new output path.")
    predictions = load_replay(args.replay) if args.replay else None
    report = evaluate(paths, args.labels or args.dataset / "ground_truth", predictions,
                      include_input_hashes=args.include_input_hashes)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8", opener=private_report) as stream:
        json.dump(report, stream, indent=2)
    print(f"Report saved to {out}", file=sys.stderr)
    print(json.dumps({key: v for key, v in report.items() if key != "cases"}, indent=2))
    return int(report["completed"] != report["requested"])


if __name__ == "__main__":
    raise SystemExit(main())
