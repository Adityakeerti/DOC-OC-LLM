import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from benchmarks.benchmark import Scores, evaluate


class Metrics(unittest.TestCase):
    def test_row_matching_and_id(self):
        scores = Scores()
        scores.add({"student_info": {"roll_no": "7"},
                    "subjects": [{"name": "Math", "total": "070"}, {"name": "Math", "total": 90}]},
                   {"student_info": {"roll_no": "007"},
                    "subjects": [{"name": "Science", "total": 90}, {"name": "MATH", "total": 70}]})
        out = scores.summary()
        self.assertEqual(out["extra_subjects"], 1)
        self.assertEqual(out["missing_subjects"], 1)
        self.assertEqual(out["fields"]["subjects.total"]["ratio"], 0.5)
        self.assertEqual(out["fields"]["student_info.roll_no"]["correct"], 0)
        self.assertEqual(out["exact_documents"], 0)

    def test_completion_is_separate_from_quality(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            gold = {"student_info": {"name": "Private person"}, "subjects": [{"name": "Math", "total": 51}]}
            for key in ["a", "b"]:
                (root / (key + ".json")).write_text(json.dumps(gold))
            files = [root / f"{k}.jpg" for k in "abc"]
            files[0].touch()
            files[2].touch()
            report = evaluate(files, root, {"a.jpg": gold, "c.jpg": gold})
            self.assertEqual(report["completed"], 2)
            self.assertEqual(report["unlabeled"], 1)
            self.assertEqual(report["raw"]["fields"]["subjects.total"]["ratio"], 0.5)
            self.assertNotIn("Private person", json.dumps(report))
            self.assertEqual(Scores().summary()["fields"], {})


class NegativeControls(unittest.TestCase):
    """Synthetic unit cases only. These do not contribute to model benchmark counts."""

    def test_fail_and_compartment_survive_validation(self):
        from pipeline import validate
        for status in ("FAIL", "COMPARTMENT", "QUALIFIED"):
            with self.subTest(status=status):
                data = {"board": "Example Board", "examination": "Class X",
                        "student_info": {"name": "Example", "roll_no": "00000123"},
                        "subjects": [{"name": "Algebra", "total": 0, "max_marks": 100}],
                        "result": {"status": status}}
                sheet, _ = validate(data)
                self.assertEqual(sheet.result.status, status)
                self.assertEqual(sheet.subjects[0].total, 0)

    def test_all_pass_predictions_cannot_claim_failure_accuracy(self):
        scores = Scores()
        row = {"subjects": [{"name": "Algebra", "total": 0}], "result": {"status": "PASS"}}
        for outcome in ("PASS", "FAIL", "COMPARTMENT"):
            scores.add(row, dict(row, result={"status": outcome}))
        report = scores.summary()
        self.assertEqual(report["status_coverage"]["FAIL"], {"expected": 1, "correct": 0})
        self.assertEqual(report["status_coverage"]["COMPARTMENT"], {"expected": 1, "correct": 0})
        self.assertEqual(report["untested_statuses"], ["QUALIFIED"])
