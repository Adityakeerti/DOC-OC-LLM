"""Capture local extraction snapshots keyed by marksheet file content."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from benchmarks.groundtruth_report import files_in
from pipeline import extract, prepare, validate
from pipeline.ocr_evidence import corroborate_totals
from pipeline.preprocess import evidence_warnings, page_warnings


def capture(collections, output, workers, reuse=None):
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    files = {}
    for collection in collections:
        for path in files_in(collection):
            files.setdefault(sha256(path.read_bytes()).hexdigest(), path)

    def process(item):
        fingerprint, path = item
        destination = output / f"{fingerprint}.json"
        if destination.exists():
            return "cached"
        try:
            image = prepare(path)
            prior = reuse / destination.name if reuse else None
            if prior is not None and prior.exists():
                base = json.loads(prior.read_text(encoding="utf-8"))["raw"]
                raw = corroborate_totals(base, image)
                mode = "saved extraction with new local OCR"
            else:
                raw = extract(image)
                mode = "live"
            data, warnings = validate(raw)
            snapshot = {"raw": raw, "data": data.model_dump(), "mode": mode,
                        "warnings": page_warnings(image) + warnings
                        + evidence_warnings(image.info.get("_pdf_lines", ()), data)}
        except Exception as exc:
            snapshot = {"error": type(exc).__name__}
        with NamedTemporaryFile(mode="w", dir=output, encoding="utf-8", delete=False) as temp:
            json.dump(snapshot, temp, ensure_ascii=False)
            generated = Path(temp.name)
        generated.replace(destination)
        return "error" if "error" in snapshot else "captured"

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(process, files.items()))
    return len(files), results.count("captured"), results.count("cached"), results.count("error")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collection", action="append", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="Private directory for protected snapshots")
    parser.add_argument("--reuse", type=Path, help="Apply current local OCR to saved raw readings with matching file hashes")
    parser.add_argument("--workers", type=int, choices=(1, 2, 3, 4), default=1)
    args = parser.parse_args()
    total, new, cached, errors = capture(args.collection, args.output, args.workers, args.reuse)
    print(f"Unique files {total}. Captured {new}. Cached {cached}. Failed {errors}.")
    return bool(errors)


if __name__ == "__main__":
    sys.exit(main())
