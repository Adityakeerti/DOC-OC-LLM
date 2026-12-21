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
