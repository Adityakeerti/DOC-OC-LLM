"""Make reviewed splits disjoint by exact image and known person identifiers."""
from collections import Counter, defaultdict
from hashlib import file_digest
import json
from pathlib import Path
import re

from dataset.migrate_labels import read_gold

PRIORITY = {"train": 0, "validation": 1, "test": 2}


def gold_path(labels, filename, stem_counts):
    specific = labels / (filename + ".json")
    stem = Path(filename).stem
    if specific.is_file() or stem_counts[stem] > 1:
        return specific
    return labels / (stem + ".json")


def identity_keys(data):
    """Use local joins only. No identity values are written to the manifest."""
    info = data.get("student_info", {})
    def normalize(field):
        value = info.get(field)
        return re.sub(r"[^\w]", "", str(value).casefold()) if value else ""
    if normalize("unique_id"):
        yield ("unique_id", normalize("unique_id"))
    name = normalize("name")
    if name:
        for field in ("father_name", "mother_name", "dob"):
            if normalize(field):
                yield (field, name, normalize(field))


def group_records(dataset, records, labels=None):
    """Keep a person's entire group in its most restrictive existing split.

    Deduplication is separate from grouping. Keep every manifest record for
    diagnostics, but tag redundant copies for exclusion from split exports.
    """
    labels = labels or dataset / "ground_truth"
    stems = Counter(Path(r["filename"]).stem for r in records)
    result = [dict(rec) for rec in records]
    parents = list(range(len(records)))
    seen = {}
    hashes = defaultdict(list)
    reviewed = {}

    def root(i):
        while i != parents[i]:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i

    for i, rec in enumerate(result):
        rec.pop("duplicate_of", None)
        name = rec["filename"]
        path = dataset / name
        label = gold_path(labels, name, stems)
        keys = []
        if path.is_file():
            with path.open("rb") as stream:
                digest = file_digest(stream, "sha256").digest()
            hashes[digest].append(i)
            keys.append(("file", digest))
        if label.is_file():
            reviewed[i] = read_gold(label)
            keys.extend(identity_keys(reviewed[i]))
        if rec.get("person_group"):
            keys.append(("manual", rec["person_group"]))
        for key in keys:
            other = seen.setdefault(key, i)
            parents[root(i)] = root(other)

    split = {}
    for i, rec in enumerate(result):
        group = root(i)
        split[group] = max(split.get(group, "train"), rec["split"], key=PRIORITY.__getitem__)
    for i, rec in enumerate(result):
        rec["split"] = split[root(i)]
    for copies in hashes.values():
        if len(copies) < 2:
            continue
        candidates = [i for i in copies if i in reviewed]
        if len({json.dumps(reviewed[i], sort_keys=True) for i in candidates}) > 1:
            raise ValueError("Conflicting reviewed targets for identical images")
        keep = min(candidates or copies, key=lambda i: result[i]["filename"])
        for i in copies:
            if i != keep:
                result[i]["duplicate_of"] = result[keep]["filename"]
    return result
