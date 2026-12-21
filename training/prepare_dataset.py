"""
prepare_dataset.py — Prepare multimodal conversation JSONL dataset for VLM fine-tuning.

Converts marksheet images and gold/audited labels into standard LLaVA/ShareGPT
conversational JSONL format for LoRA/QLoRA supervised fine-tuning (SFT).
"""

import argparse
from collections import Counter
import json
from tempfile import TemporaryDirectory
from uuid import uuid4
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dataset.migrate_labels import read_gold
from dataset.groups import group_records, gold_path

def build_conversation_entry(entry_id: str, image_rel_path: str, target_json: dict) -> dict:
    """Format single sample into multimodal conversation structure."""
    json_str = json.dumps(target_json, ensure_ascii=False, indent=2)
    return {
        "id": entry_id,
        "source": "reviewed_annotation",
        "image": image_rel_path,
        "conversations": [
            {
                "from": "human",
                "value": "<image>\nExtract all data from this marksheet image into strict JSON according to the schema and layout rules."
            },
            {
                "from": "gpt",
                "value": json_str
            }
        ]
    }


def publish(splits, destination):
    """Publish the complete run by renaming a private sibling directory."""
    if destination.exists():
        raise FileExistsError("Choose a new output directory to preserve earlier runs")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as directory:
        for name, entries in splits.items():
            with (Path(directory) / name).open("x", encoding="utf-8") as stream:
                for item in entries:
                    stream.write(json.dumps(item, ensure_ascii=False) + "\n")
        Path(directory).rename(destination)


def build_splits(dataset, labels=None):
    manifest = json.loads((dataset / "manifest.json").read_text(encoding="utf-8"))
    records = manifest["records"]
    if not records or len(records) != manifest["total_images"]:
        raise ValueError("Incomplete manifest")
    labels = labels or dataset / "ground_truth"
    files = {"train": "train.jsonl", "validation": "val.jsonl", "test": "test.jsonl"}
    splits = {file: [] for file in files.values()}
    splits["needs_review.jsonl"] = []
    stems = Counter(Path(r["filename"]).stem for r in records)
    for rec in group_records(dataset, records, labels):
        filename = rec["filename"]
        image = dataset / filename
        if not image.is_file():
            raise FileNotFoundError("Missing image. No split published.")
        if rec.get("duplicate_of"):
            splits["needs_review.jsonl"].append({
                "image": str(image), "source": "duplicate", "duplicate_of": rec["duplicate_of"],
            })
            continue
        label = gold_path(labels, filename, stems)
        if not label.is_file():
            if rec.get("has_ground_truth"):
                raise FileNotFoundError("Missing expected annotation. No split published.")
            splits["needs_review.jsonl"].append({
                "image": str(image), "split": rec["split"], "source": "unlabeled",
            })
            continue
        target = read_gold(label)
        if not target.get("subjects") or not target.get("student_info") or not target.get("result"):
            raise ValueError("Incomplete annotation. No split published.")
        splits[files[rec["split"]]].append(build_conversation_entry(filename, str(image), target))
    return splits


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=Path("dataset"))
    parser.add_argument("--labels", type=Path)
    parser.add_argument("--output", type=Path, default=Path("training/data") / uuid4().hex)
    args = parser.parse_args()
    splits = build_splits(args.dataset, args.labels)
    publish(splits, args.output)
    print({name: len(rows) for name, rows in splits.items()})
    print(f"Saved local split directory {args.output}")


if __name__ == "__main__":
    main()
