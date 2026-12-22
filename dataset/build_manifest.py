"""Index local scans and existing labels without generating or replacing annotations."""
import argparse
import sys
from collections import Counter
from hashlib import file_digest
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dataset.groups import group_records, gold_path


# Board and class read from the original scan headers, including renamed
# copies. Short content fingerprints prevent reusing metadata on new uploads
# that happen to share an old filename. Never use these for authentication.
ORIGINAL_SCANS = {
    "56e8429c67cf3e69b7036d87": ("CBSE", 10, "train"),
    "e621e5b1b35765874d9fe879": ("CBSE", 10, "test"),
    "2356e24174e78239933b9eff": ("CBSE", 10, "train"),
    "3026aef61e918b87b12f734c": ("CBSE", 10, "train"),
    "9f2a57ff0be8d1fec981d077": ("CBSE", 10, "train"),
    "4c43a59cb1b85eeb32bf3214": ("CBSE", 10, "train"),
    "edaa9622d7a7789c1083bb7f": ("CBSE", 10, "validation"),
    "3b55b2e429079e4c315a4475": ("CBSE", 10, "train"),
    "9f0a31d13881c09e4f39ef9a": ("CBSE", 12, "train"),
    "b2f1b95241c08eb6a22cb9a0": ("CBSE", 12, "test"),
    "84602a0294f1ead571c7c99a": ("CBSE", 12, "train"),
    "934884828fdae689946e7a16": ("CBSE", 12, "train"),
    "fd3cffef2a79ace916a171d7": ("CBSE", 12, "train"),
    "0792cc4a797a0c661fc12742": ("CBSE", 12, "train"),
    "a4e56295b845fb7a1461cfcc": ("CBSE", 12, "train"),
    "743de2bd6b6b0f6c54767850": ("CBSE", 12, "train"),
    "cb567f43a664b2ebe27adcb0": ("CBSE", 12, "validation"),
    "898ec46d83ed88a657e970f8": ("CISCE", 10, "test"),
    "746f8b4b0934581e1e0f0191": ("CISCE", 10, "train"),
    "aba3eaecc078418825af3fe2": ("CISCE", 10, "train"),
    "6c0a8cf0589bd7e0b9592bf9": ("CISCE", 10, "train"),
    "2a163f5a1a442135576c6014": ("CISCE", 10, "train"),
    "de46732a499ee7f244a379a5": ("CISCE", 12, "train"),
    "a11cb1cfeadefad267f4d8d5": ("CISCE", 12, "test"),
    "f6795c06d390ce1c376eb3ff": ("CISCE", 12, "train"),
    "25d0cc3e173eaa96851df156": ("UBSE", 10, "test"),
    "2178bb57d75838c041e15cd2": ("UBSE", 10, "validation"),
    "b9ce8f2e846340e39bf371af": ("UBSE", 10, "train"),
    "7ed96132c578ff7f9ddc139a": ("UBSE", 12, "validation"),
    "ee486c30a46fcd1d52c3c719": ("UBSE", 12, "test"),
    "589d06c319b3308bb578277f": ("UBSE", 12, "train"),
    "38947fd1e029949efb89cf3b": ("BSEH", 10, "validation"),
    "2f7a953dfe2ef3911a4b15e1": ("BSEH", 12, "train"),
    "9f64694761ccbf7c7cef9ce3": ("UPMSP", 10, "validation"),
}


def metadata(path, previous):
    with path.open("rb") as source:
        key = file_digest(source, "sha256").hexdigest()[:24]
    board, grade, split = ORIGINAL_SCANS.get(key, ("Unknown", None, "train"))
    if key == previous.get("fingerprint"):
        board = previous.get("board", board)
        grade = previous.get("class", grade)
    return {"board": board, "class": grade, "fingerprint": key, "split": previous.get("split", split)}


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
        record = old.get(path.name, {})
        records.append({
            **record,
            "filename": path.name, **metadata(path, record),
            "width": width, "height": height, "format": fmt,
            "size_kb": round(path.stat().st_size / 1024, 1),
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
               "board_counts": dict(Counter(r["board"] for r in records)),
               "unique_images": sum("duplicate_of" not in r for r in records),
               "records": records}
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory, delete=False) as temp:
        json.dump(payload, temp, indent=2, ensure_ascii=False)
    Path(temp.name).replace(output)
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="?", default=Path(__file__).resolve().parent)
    print("Indexed", build(parser.parse_args().directory)["total_images"], "documents")
