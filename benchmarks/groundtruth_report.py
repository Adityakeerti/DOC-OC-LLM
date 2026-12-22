"""Build a private marksheet comparison from full-file SHA-256 extraction snapshots."""

import argparse
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from benchmarks.benchmark import Scores, gold_path
from dataset.migrate_labels import read_gold

EXTENSIONS = {".jpg", ".jpeg", ".png", ".pdf", ".webp"}


def files_in(collection: Path):
    # The random-review directory contains aliases, and demos are synthetic.
    for path in sorted(collection.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in EXTENSIONS:
            continue
        if {"ground_truth", "random_review"} & set(path.relative_to(collection).parts[:-1]):
            continue
        if path.stat().st_size < 200 and path.read_bytes().startswith(b"version https://git-lfs.github.com/spec/v1"):
            continue
        yield path


def block(value):
    # Four or more backticks prevent extracted strings from closing the block.
    serialized = json.dumps(value, ensure_ascii=False, indent=2)
    length = max([3] + [len(part) for part in re.findall(r"`+", serialized)]) + 1
    fence = "`" * length
    return f"{fence}json\n{serialized}\n{fence}\n"


def build(collections, caches, output):
    paths = list(dict.fromkeys(path for folder in collections for path in files_in(folder)))
    items = [(path, sha256(path.read_bytes()).hexdigest()) for path in paths]
    annotated = {}
    for collection in collections:
        direct = list(files_in(collection))
        stems = Counter(p.stem for p in direct if p.parent == collection)
        for path, digest in items:
            if path.parent != collection:
                continue
            label = gold_path(collection / "ground_truth", path.name, stems)
            if label.exists():
                annotated[digest] = read_gold(label)
            sample = collection / "random_review" / "ground_truth" / f"{path.name}.json"
            if sample.exists() and digest not in annotated:
                annotated[digest] = read_gold(sample)

    lines = [
        "# Private marksheet extraction comparison", "",
        "This report contains private student data. Keep the report and source scans local.", "",
        "A human-reviewed reference appears only where a reviewed label exists. Model output is a prediction.",
        "Exact copies share an extraction snapshot and keep their own source links.", "",
    ]
    found = reviewed = failures = 0
    for index, (path, digest) in enumerate(items, 1):
        title = str(path).replace("\n", " ")
        link = quote(os.path.relpath(path, output.parent), safe="/._-")
        entry = next((folder / f"{digest}.json" for folder in caches if (folder / f"{digest}.json").exists()), None)
        lines.extend((f"## {index}. {title}", "", f"[Open original]({link})", ""))
        if path.suffix.lower() != ".pdf":
            lines.extend((f"![Original marksheet]({link})", ""))
        reference = annotated.get(digest)
        if reference:
            reviewed += 1
            lines.extend(("### Reviewed reference", "", block(reference)))
        else:
            lines.extend(("### Reviewed reference", "", "Pending manual transcription.", ""))
        if entry is None:
            lines.extend(("### Extraction", "", "Extraction snapshot unavailable.", ""))
            continue
        payload = json.loads(entry.read_text(encoding="utf-8"))
        if "error" in payload:
            failures += 1
            lines.extend(("### Extraction", "", f"Failed with `{payload['error']}`.", ""))
            continue
        found += 1
        record = payload["data"]
        lines.extend(("### Extracted prediction", "", block(record)))
        if payload.get("warnings"):
            lines.extend(("### Review warnings", "", block(payload["warnings"])))
        if reference:
            metrics = Scores()
            metrics.add(record, reference)
            totals = metrics.summary()["fields"].get("subjects.total")
            if totals:
                lines.extend((f"Subject-total field matches on this file **{totals['correct']}/{totals['expected']}**.", ""))
    lines[2:2] = [
        f"Listed **{len(items)}** source paths and **{len(set(digest for _, digest in items))}** byte-distinct files.",
        f"Displayed **{found}** successful predictions, **{failures}** failures, and **{reviewed}** source paths with reviewed references.", "",
    ]
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile("w", encoding="utf-8", dir=output.parent, delete=False) as temp:
        temp.write("\n".join(lines))
        generated = Path(temp.name)
    generated.replace(output)
    return len(items), found, reviewed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collection", action="append", type=Path, required=True)
    parser.add_argument("--cache", action="append", type=Path, required=True,
                        help="Private JSON snapshots. Each filename is the source file's full SHA-256.")
    parser.add_argument("--output", type=Path, default=Path("dataset/groundtruth.md"))
    args = parser.parse_args()
    docs, found, reviewed = build(args.collection, args.cache, args.output)
    print(f"Listed {docs} files with {found} predictions and {reviewed} reviewed source paths.")


if __name__ == "__main__":
    main()
