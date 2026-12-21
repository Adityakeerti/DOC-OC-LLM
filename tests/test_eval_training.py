import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from training.prepare_dataset import build_splits


class ReviewedOnly(unittest.TestCase):
    def test_no_pseudo_labels(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            labels = root / "ground_truth"
            labels.mkdir()
            records = []
            for i, split in enumerate(["train", "validation", "test"]):
                image = root / f"{i}.jpg"
                image.write_bytes(bytes([i]))
                records.append({"filename": image.name, "split": split})
            (root / "manifest.json").write_text(json.dumps({"records": records, "total_images": 3}))
            built = build_splits(root)
            self.assertEqual(len(built["needs_review.jsonl"]), 3)
            self.assertTrue(all(not built[f + ".jsonl"] for f in ("train", "test", "val")))
            label = labels / "1.json"
            label.write_text('{"source": "VLM_PSEUDO_LABEL"}')
            with self.assertRaises(ValueError):
                build_splits(root)
            label.write_text(json.dumps({"student_info": {"name": "Test"}, "subjects": [{"name": "Math"}],
                                         "result": {"status": "FAIL"}}))
            self.assertEqual(build_splits(root)["val.jsonl"][0]["source"], "reviewed_annotation")


class Grouping(unittest.TestCase):
    def test_disjoint_and_deduplicated(self):
        from dataset.groups import group_records
        with TemporaryDirectory() as temp:
            root = Path(temp)
            labels = root / "ground_truth"
            labels.mkdir()
            records = []
            for i, split in enumerate(["train", "validation", "test"]):
                image = root / f"{i}.jpg"
                image.write_bytes(bytes([i // 2]))
                records.append({"filename": image.name, "split": split})
                if i:
                    (labels / f"{i}.json").write_text(json.dumps({
                        "student_info": {"name": "Example", "father_name": "Parent"},
                    }))
            output = group_records(root, records)
            self.assertEqual([r["split"] for r in output], ["test"] * 3)
            self.assertEqual(output[0]["duplicate_of"], "1.jpg")
            self.assertNotIn("duplicate_of", output[1])
            (labels / "0.json").write_text('{"student_info":{"name":"Conflicting"}}')
            with self.assertRaises(ValueError):
                group_records(root, records)
