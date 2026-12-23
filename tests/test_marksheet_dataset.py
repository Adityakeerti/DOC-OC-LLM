"""Regression tests for private marksheet corpus splitting."""
import unittest
from pathlib import Path

from training.audit_marksheet_dataset import (
    BROAD, TOTALS, PARTITIONS, assign_records, identity_keys, known_renders,
)


def sample_records():
    rows = []
    inventory = {}
    for split, identifiers in PARTITIONS.items():
        for identifier in sorted(identifiers):
            image = Path("dataset", f"{identifier}.png")
            partial = split == "totals_regression"
            subject = {"name": "Physics", "total": None}
            expected = {"subjects": [subject]}
            if not partial:
                expected.update({"board": "Example Board", "student_info": {"name": identifier}})
                subject.update({"code": "001", "internal_assessment": None})
            rows.append({
                "id": identifier,
                "image": str(image),
                "expected": expected,
                "label_scope": TOTALS if partial else BROAD,
            })
            inventory[identifier] = [image]
    return rows, inventory


class CorpusAuditTests(unittest.TestCase):
    def test_partition_fields_and_partial_quarantine(self):
        rows, inventory = sample_records()
        splits, _ = assign_records(rows, inventory, [])
        self.assertEqual({split: len(items) for split, items in splits.items()},
                         {split: len(ids) for split, ids in PARTITIONS.items()})
        broad = splits["train"][0]["expected"]["subjects"][0]
        self.assertEqual(broad["code"], "001")
        self.assertIsNone(broad["internal_assessment"])
        for row in splits["totals_regression"]:
            self.assertIsNone(row["group"])
            self.assertEqual(set(row["expected"]["subjects"][0]), {"name", "total"})

    def test_same_student_crossing_exam_years_is_rejected(self):
        rows, inventory = sample_records()
        rows_by_id = {row["id"]: row for row in rows}
        rows_by_id["reviewed-01"]["expected"]["student_info"]["name"] = "First Last"
        rows_by_id["reviewed-04"]["expected"]["student_info"]["name"] = "FIRST  LAST"
        with self.assertRaisesRegex(ValueError, "student crosses partition"):
            assign_records(rows, inventory, [])

    def test_identity_identifiers_preserve_leading_zeros(self):
        rows, _ = sample_records()
        rows[0]["expected"]["student_info"]["roll_no"] = "AB 001"
        self.assertIn(("roll_no", "exampleboard", "AB 001"), identity_keys(rows[0]))

    def test_transform_chain_across_active_splits_is_rejected(self):
        rows, inventory = sample_records()
        inventory["candidate"] = [Path("TestSamples/example.png")]
        links = [("reviewed-01", "candidate"), ("candidate", "reviewed-03")]
        with self.assertRaisesRegex(ValueError, "transformed reviewed scan"):
            assign_records(rows, inventory, links)

    def test_duplicate_bytes_across_active_splits_are_rejected(self):
        rows, inventory = sample_records()
        inventory["reviewed-01"].extend(inventory.pop("reviewed-03"))
        with self.assertRaisesRegex(ValueError, "Duplicate bytes"):
            assign_records(rows, inventory, [])

    def test_render_pair_link(self):
        inventory = {
            "a": [Path("MainDataset/example.pdf")],
            "b": [Path("MainDataset/first_page_jpg/example.jpg")],
            "c": [Path("TestSamples/example.png")],
        }
        self.assertEqual(known_renders(inventory), {("a", "b")})


if __name__ == "__main__":
    unittest.main()
