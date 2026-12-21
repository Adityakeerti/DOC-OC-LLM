"""Exercise real input files and saved structured responses without sending any data.

Run from the project root with a local dataset and training/data snapshots.
This is a regression smoke test, not a measurement of model accuracy.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
import api.app as api


def run():
    records = json.loads(Path("dataset/manifest.json").read_text())["records"]
    fixtures = {}
    for path in Path("training/data").glob("*.jsonl"):
        for line in path.read_text().splitlines():
            entry = json.loads(line)
            fixtures[entry["id"]] = json.loads(entry["conversations"][1]["value"])
    if len(records) != 37 or len(fixtures) != 37:
        raise ValueError("Expected the original 37 local documents and saved responses")
    with TestClient(api.app) as client, patch.object(api, "log_run", create=True), \
            patch.object(api, "extract") as model:
        for i, record in enumerate(records, 1):
            path = Path("dataset") / record["filename"]
            model.return_value = fixtures[path.stem]
            response = client.post("/process", files={"file": ("private" + path.suffix, path.read_bytes())})
            if response.status_code != 200:
                raise AssertionError(f"Case {i} returned HTTP {response.status_code}")
            payload = response.json()
            assert isinstance(payload["data"]["subjects"], list)
            assert isinstance(payload["warnings"], list)
            assert client.get("/dataset/" + path.name).status_code == 404
            assert model.call_count == i
    print(f"{len(records)}/37 images processed with replayed responses, private files inaccessible")


if __name__ == "__main__":
    run()
