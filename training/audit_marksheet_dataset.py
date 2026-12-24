"""Inventory local development scans and prepare the reviewed Gemma splits."""
import argparse
from collections import Counter, defaultdict
from contextlib import redirect_stdout
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import sys
import tempfile
import unicodedata

from PIL import Image, ImageChops, ImageOps

from pipeline.preprocess import load_image


ROOTS = ("dataset", "MainDataset", "TestSamples")
MEDIA = {".jpg", ".jpeg", ".png", ".webp", ".pdf"}
HANDOFF = Path("dataset/finetuning_reviewed.private.jsonl")
OUTPUT = Path("training/data")
EXTRA_COPY_DIRECTORY = Path("dataset/random_review")
BROAD = "reviewed_record"
TOTALS = "printed_subject_totals_only"
# Fixed before model evaluation. Keep the grade-only sheet in training.
PARTITIONS = {
    "train": {"reviewed-01", "reviewed-02", "reviewed-05", "reviewed-06",
              "reviewed-09", "reviewed-10"},
    "validation": {"reviewed-04", "reviewed-08"},
    "development_test": {"reviewed-03", "reviewed-07"},
    "totals_regression": {"reviewed-11", "reviewed-12", "reviewed-13",
                          "reviewed-14", "reviewed-15"},
}


def write_private_jsonl(path, records):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     delete=False) as stream:
        temporary = Path(stream.name)
        try:
            for record in records:
                stream.write(json.dumps(record, ensure_ascii=False) + "\n")
            stream.flush()
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)


def inventory():
    by_digest = defaultdict(list)
    for directory in ROOTS:
        paths = sorted(Path(directory).rglob("*"))
        for path in paths:
            if path.is_file() and path.suffix.lower() in MEDIA:
                digest = sha256(path.read_bytes()).hexdigest()
                by_digest[digest].append(path)
    return dict(by_digest)


def thumbnails(path):
    image = ImageOps.grayscale(load_image(str(path)))
    image.thumbnail((640, 640), Image.Resampling.LANCZOS)
    # This whole-page comparison catches re-encoding and some margin crops.
    # It cannot establish student identity or exclude arbitrary crops.
    ink = ImageOps.invert(image).point(lambda value: 255 if value >= 72 else 0)
    bounds = ink.getbbox()
    if bounds:
        image = image.crop(bounds)
    return image.resize((72, 72), Image.Resampling.LANCZOS)


def suggest_links(by_digest):
    signatures = {}
    unreadable = []
    for digest, paths in by_digest.items():
        try:
            signatures[digest] = thumbnails(paths[0])
        except (OSError, RuntimeError, ValueError):
            unreadable.append(digest)
    links = []
    for first, second in combinations(signatures, 2):
        differences = ImageChops.difference(signatures[first], signatures[second])
        histogram = differences.histogram()
        mean_difference = sum(i * count for i, count in enumerate(histogram)) / (72 * 72)
        if mean_difference <= 8:
            links.append((first, second))
    return links, unreadable


def known_renders(by_digest):
    """Link files made by the local MainDataset first-page converter."""
    by_path = {path: digest for digest, paths in by_digest.items() for path in paths}
    links = set()
    for source, digest in by_path.items():
        if source.parent == Path("MainDataset") and source.suffix.lower() == ".pdf":
            rendered = source.parent / "first_page_jpg" / (source.stem + ".jpg")
            render_digest = by_path.get(rendered)
            if render_digest and render_digest != digest:
                links.add(tuple(sorted((digest, render_digest))))
    return links


def connected_groups(nodes, links):
    groups = {node: {node} for node in nodes}
    for left, right in links:
        combined = groups[left] | groups[right]
        for node in combined:
            groups[node] = combined
    return set(map(frozenset, groups.values()))


def normalize_identity(value):
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return "".join(character for character in normalized if character.isalnum())


def identity_keys(record):
    expected = record["expected"]
    student = expected["student_info"]
    # Names without supporting fields are treated conservatively as possible
    # matches. Board-scoped roll numbers and unique IDs also link records.
    board = normalize_identity(expected["board"])
    keys = {("name", normalize_identity(student["name"]))}
    for field in ("unique_id", "roll_no"):
        value = student.get(field)
        if value:
            identifier = " ".join(unicodedata.normalize("NFKC", value).split())
            keys.add((field, board, identifier))
    return keys


def assign_records(records, by_digest, links):
    id_to_split = {
        identifier: split for split, identifiers in PARTITIONS.items()
        for identifier in identifiers
    }
    if len(records) != len(id_to_split) or {r["id"] for r in records} != set(id_to_split):
        raise ValueError("The reviewed handoff IDs differ from the frozen split plan.")
    digest_for_path = {path: digest for digest, paths in by_digest.items() for path in paths}
    by_split = defaultdict(list)
    occupied = {}
    reviewed_digests = {}
    for record in sorted(records, key=lambda row: row["id"]):
        split = id_to_split[record["id"]]
        is_partial = split == "totals_regression"
        if record["label_scope"] != (TOTALS if is_partial else BROAD):
            raise ValueError("The reviewed scope differs from the split plan.")
        digest = digest_for_path.get(Path(record["image"]))
        if digest is None:
            raise ValueError("A reviewed source image is absent from the inventory.")
        if digest in reviewed_digests:
            raise ValueError("Duplicate bytes among reviewed examples require reconciliation.")
        reviewed_digests[digest] = split
        expected = record["expected"]
        subjects = expected["subjects"]
        if is_partial and (set(expected) != {"subjects"} or
                           any(set(subject) != {"name", "total"} for subject in subjects)):
            raise ValueError("A totals-only review includes unsupported fields.")
        for subject in subjects:
            if subject.get("code") is not None and not isinstance(subject["code"], str):
                raise ValueError("Reviewed subject codes must be strings.")
        keys = set() if is_partial else identity_keys(record)
        for key in keys:
            previous = occupied.setdefault(key, split)
            if previous != split:
                raise ValueError("A reviewed student crosses partition boundaries.")
        by_split[split].append(dict(record, split=split))

    # A possible collision through any chain of versions requires review.
    for group in connected_groups(by_digest, links):
        active = {reviewed_digests[digest] for digest in group if digest in reviewed_digests}
        if len(active - {"totals_regression"}) > 1:
            raise ValueError("A possible transformed reviewed scan crosses active splits.")
    for rows in by_split.values():
        keys_by_id = {row["id"]: identity_keys(row) for row in rows if row["label_scope"] == BROAD}
        links = [(left, right) for left, right in combinations(keys_by_id, 2)
                 if keys_by_id[left] & keys_by_id[right]]
        groups = connected_groups(keys_by_id, links)
        for group in groups:
            for row in rows:
                if row["id"] in group:
                    row["group"] = min(group)
        for row in rows:
            row.setdefault("group", None)
    return by_split, reviewed_digests


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Write ignored private manifests.")
    args = parser.parse_args()
    by_digest = inventory()
    records = [json.loads(line) for line in HANDOFF.read_text(encoding="utf-8").splitlines()]
    with redirect_stdout(sys.stderr):
        similar, unreadable = suggest_links(by_digest)
    renders = known_renders(by_digest)
    links = {tuple(sorted(link)) for link in similar} | renders
    splits, reviewed = assign_records(records, by_digest, links)
    if set(unreadable) & set(reviewed):
        raise ValueError("A reviewed source could not be decoded for the leakage audit.")
    all_paths = [path for paths in by_digest.values() for path in paths]
    canonical_paths = []
    for paths in by_digest.values():
        source_paths = [path for path in paths if not path.is_relative_to(EXTRA_COPY_DIRECTORY)]
        canonical_paths.extend(source_paths or paths)
    candidate_groups = connected_groups(by_digest, links)
    summary = {
        "media_files": len(canonical_paths),
        "media_by_root": dict(Counter(path.parts[0] for path in canonical_paths)),
        "physical_media_paths_including_extra_copies": len(all_paths),
        "distinct_bytes": len(by_digest),
        "exact_duplicate_groups": sum(len(paths) > 1 for paths in by_digest.values()),
        "distinct_unreviewed_candidates": len(by_digest.keys() - reviewed.keys()),
        "whole_page_similarity_links": len(similar),
        "known_pdf_render_links": len(renders),
        "transform_links": len(links),
        "transform_groups": sum(len(group) > 1 for group in candidate_groups),
        "candidate_only_scan_groups": sum(group.isdisjoint(reviewed) for group in candidate_groups),
        "unreviewed_hashes_linked_to_reviewed": sum(
            len(group - reviewed.keys()) for group in candidate_groups if not group.isdisjoint(reviewed)
        ),
        "transform_links_involving_reviewed": sum(
            first in reviewed or second in reviewed for first, second in links
        ),
        "unreadable_distinct_media": len(unreadable),
        "splits": {split: {"records": len(rows), "known_student_groups": len({
            row["group"] for row in rows if row["group"] is not None
        })} for split, rows in splits.items()},
        "reviewed_subject_rows": sum(len(row["expected"]["subjects"]) for row in records),
        "reviewed_printed_numeric_totals": sum(
            isinstance(subject.get("total"), (float, int))
            for row in records for subject in row["expected"]["subjects"]
        ),
    }
    if args.write:
        OUTPUT.mkdir(parents=True, exist_ok=True)
        for split, rows in splits.items():
            write_private_jsonl(OUTPUT / f"reviewed_{split}.jsonl", rows)
        linked = defaultdict(list)
        for first, second in links:
            linked[first].append(second)
            linked[second].append(first)
        group_by_digest = {digest: min(group) for group in candidate_groups for digest in group}
        write_private_jsonl(OUTPUT / "scan_inventory.private.jsonl", (
            {"sha256": digest, "paths": list(map(str, paths)),
             "possible_transforms": sorted(linked[digest]), "transform_group": group_by_digest[digest],
             "reviewed_split": reviewed.get(digest),
             "decodable": digest not in unreadable}
            for digest, paths in by_digest.items()
        ))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
