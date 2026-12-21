"""
prepare_dataset.py — Prepare multimodal conversation JSONL dataset for VLM fine-tuning.

Converts marksheet images and gold/audited labels into standard LLaVA/ShareGPT
conversational JSONL format for LoRA/QLoRA supervised fine-tuning (SFT).
"""

import json
from tempfile import TemporaryDirectory
from uuid import uuid4
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import prepare, extract, validate

DATASET_DIR = Path("dataset")
MANIFEST_PATH = DATASET_DIR / "manifest.json"
GROUND_TRUTH_DIR = DATASET_DIR / "ground_truth"
OUTPUT_DIR = Path("training/data")


def load_ground_truth(filename: str) -> dict | None:
    """Find and return audited ground truth JSON if available."""
    stem = Path(filename).stem
    candidates = [
        GROUND_TRUTH_DIR / f"{stem}.json",
        GROUND_TRUTH_DIR / f"{filename}.json"
    ]
    for c in candidates:
        if c.exists():
            with open(c, "r", encoding="utf-8") as f:
                return json.load(f)
    return None


def build_conversation_entry(entry_id: str, image_rel_path: str, target_json: dict) -> dict:
    """Format single sample into multimodal conversation structure."""
    json_str = json.dumps(target_json, ensure_ascii=False, indent=2)
    return {
        "id": entry_id,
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


def main():
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    records = manifest["records"]
    if not records or len(records) != manifest["total_images"]:
        raise ValueError("Incomplete manifest")
    files = {"train": "train.jsonl", "validation": "val.jsonl", "test": "test.jsonl"}
    splits = {file: [] for file in files.values()}
    for rec in records:
        filename = rec["filename"]
        image = DATASET_DIR / filename
        if not image.is_file():
            raise FileNotFoundError("Missing image. No split published.")
        target = load_ground_truth(filename)
        if target is None:
            sheet, _ = validate(extract(prepare(image)))
            target = sheet.model_dump()
        splits[files[rec["split"]]].append(build_conversation_entry(filename, str(image), target))
    destination = OUTPUT_DIR / uuid4().hex
    publish(splits, destination)
    print(f"Saved {len(records)} records to {destination}")


if __name__ == "__main__":
    main()
