"""Index local scans and existing labels without generating or replacing annotations."""
import argparse
import sys
from collections import Counter
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dataset.groups import group_records, gold_path


TEST = {"10_1", "10_2", "10_3", "12_1", "12_3", "12_4"}
VALIDATION = {"10_4", "12_2", "cbse_sample_ajay", "state_sample_ms7", "haryana_10th", "up_board_10th"}


def board_for(stem):
    if "cbse" in stem.lower() or stem in {"10_3", "12_3"}:
        return "CBSE"
    if "icse" in stem.lower() or stem in {"10_1", "12_1"}:
        return "CISCE (ICSE/ISC)"
    if "haryana" in stem.lower():
        return "BSEH (Haryana)"
    if "up_board" in stem.lower():
        return "UPMSP (Uttar Pradesh)"
    if stem in {"10_2", "10_4", "12_2", "12_4"}:
        return "UBSE (Uttarakhand)"
    return "General / Multi-board"


def build(directory):
    output = directory / "manifest.json"
    previous = json.loads(output.read_text(encoding="utf-8"))["records"] if output.exists() else []
    old = {r["filename"]: r for r in previous}
    records = []
    for path in sorted(directory.iterdir()):
        if path.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
            continue
        with Image.open(path) as image:
            width, height = image.size
            fmt = image.format
            image.verify()
        stem = path.stem
        split = "test" if stem in TEST else "validation" if stem in VALIDATION else "train"
        record = old.get(path.name, {})
        records.append({
            **record,
            "filename": path.name, "board": record.get("board", board_for(stem)),
            "width": width, "height": height, "format": fmt,
            "size_kb": round(path.stat().st_size / 1024, 1),
            "split": record.get("split", split),
            "has_ground_truth": (directory / "ground_truth" / f"{stem}.json").is_file(),
        })
    if not records or old.keys() - {r["filename"] for r in records}:
        raise ValueError("No images or previously indexed images missing. Existing manifest preserved.")
    records = group_records(directory, records)
    stems = Counter(Path(r["filename"]).stem for r in records)
    for r in records:
        r["has_ground_truth"] = gold_path(directory / "ground_truth", r["filename"], stems).is_file()
    payload = {"dataset_name": "DOC-OC Marksheet Benchmark & Training Dataset", "version": "6.0",
               "total_images": len(records), "split_counts": dict(Counter(r["split"] for r in records)),
               "records": records}
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory, delete=False) as temp:
        json.dump(payload, temp, indent=2, ensure_ascii=False)
    Path(temp.name).replace(output)
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?", default=Path(__file__).resolve().parent)
    print("Indexed", build(parser.parse_args().directory)["total_images"], "documents")
