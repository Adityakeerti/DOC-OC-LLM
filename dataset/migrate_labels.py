"""Convert the ten original DOC-OC annotations to printed-field labels.

Only exact legacy files are migrated, so a later manual correction wins.
Never change an original in place. The explicit export directory must be new.
"""
import argparse
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

LEGACY = {
    "10_1": "5c025c261a35b10d59f08c896b380d7652059e6a8403714720fea6dd65d5aeff",
    "10_2": "a89c393a108ffc1b6452fac37a994c2c2c91b1d8bca2de72b5f9a311dc4d2e4b",
    "10_3": "73ffb30a5196100f810d59833dd1ec59fd3dd8073f1c9b93e13108af5009e68f",
    "10_4": "67b39cd640aacaadd4252eed46a2c67c8bb0f3ae3f7421b0e075bd9ae4430ddf",
    "12_1": "b3168dc32a93e11e8b15c5e27eb0d9d6155bfbcdca86ff6cf666806925194a04",
    "12_2": "a5231c83b59bbd7efc6d37f0146c4e42b2d0c2f56522e34e268b0d4a1ded5fa6",
    "12_3": "e62e260b49641613adfbc137b04047ad6bf8dc7086003345a4928ac1b1645558",
    "12_4": "f40c8e464c141710cd46bd78903b27d1e028fd7d436790f9937b07ee8adfd547",
    "cbse_cgpa": "c5c359882946839526dddd44da0ecc923b6d4635c2a7e209a4cb035e60ad9303",
    "state_sample_ms7": "c8c2568ed3c26c2464caa839580dc7733e072508fe56707cfd74e191ab3c30d5",
}
# Printed academic row order for each of the audited, fingerprinted layouts.
CODES = {
    "10_2": "001 021 031 033 034 028",
    "10_4": "001 021 031 033 034 028",
    "12_2": "101 128 129 130 103",
    "12_4": "101 128 129 130 103",
    "10_3": "184 002 041 086 087 402",
    "12_3": "301 041 042 043 049 083",
    "state_sample_ms7": "301 041 042 043 083 048",
    "cbse_cgpa": "101 002 041 086 087",
}
UBSE = {"10_2", "10_4", "12_2", "12_4"}


def migrate(stem, data):
    info = data["student_info"]
    if info.get("dob"):
        dob = info["dob"].replace(".", "-").replace("/", "-")
        info["dob"] = datetime.strptime(dob, "%d-%m-%Y").strftime("%d-%m-%Y")
    else:
        info["dob"] = None
    result = data["result"]
    if stem == "cbse_cgpa":
        result.update(cgpa=10.0, status="QUALIFIED")
    if stem not in UBSE:
        result.update(total_obtained=None, maximum_marks=None)
    result["percentage"] = None
    rows = data["subjects"]
    if stem != "cbse_cgpa":
        rows = data["subjects"] = [row for row in rows if row["total"] is not None]
    # Of these ten layouts, only the ICSE Class X table explicitly prints
    # a per-subject maximum. Page totals and percentage headings do not
    # establish a printed numeric maximum for each individual subject.
    if stem != "10_1":
        for row in rows:
            row["max_marks"] = None
    if stem in {"10_1", "12_1"}:
        info["unique_id"] = info["roll_no"] = info.pop("enrollment_no")
        for row in rows:
            row.update(theory=None, practical=None, grade=None)
    if stem in CODES:
        for row, code in zip(rows, CODES[stem].split(), strict=True):
            row["code"] = code
            if stem in UBSE:
                row["internal_assessment"] = None
                if code in {"031", "034", "101", "128", "103"}:
                    row["internal_assessment"], row["practical"] = row["practical"], None
            if code in {"028", "402"}:
                row["category"] = "additional"
    return data


def read_gold(path):
    payload = path.read_bytes()
    data = json.loads(payload)
    if not isinstance(data, dict) or data.get("source", "reviewed_annotation") not in {
        "reviewed_annotation", "GOLD_GROUND_TRUTH"
    }:
        raise ValueError("Expected a reviewed annotation in the private gold directory")
    digest = sha256(payload).hexdigest()
    for layout, known in LEGACY.items():
        if digest == known:
            return migrate(layout, data)
    return data


def export(source, destination):
    if destination.exists():
        raise FileExistsError("Choose a new output directory")
    labels = sorted(source.glob("*.json"))
    if not labels:
        raise ValueError("No labels found")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as staging:
        for label in labels:
            (Path(staging) / label.name).write_text(
                json.dumps(read_gold(label), ensure_ascii=False, indent=2), encoding="utf-8")
        Path(staging).rename(destination)
    return len(labels)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    print("Exported", export(args.source, args.destination), "local annotations")
