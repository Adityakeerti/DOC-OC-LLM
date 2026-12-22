from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from dataset.migrate_labels import migrate, read_gold


class Labels(unittest.TestCase):
    def test_unique_id_and_printed_marks(self):
        data = migrate("10_1", {
            "student_info": {"roll_no": "serial", "enrollment_no": "0000001", "dob": "09.04.2005"},
            "result": {"percentage": "88%"},
            "subjects": [{"total": 78, "theory": 78}, {"total": None, "grade": "A"}],
        })
        self.assertEqual(data["student_info"]["roll_no"], "0000001")
        self.assertEqual(data["student_info"]["dob"], "09-04-2005")
        self.assertIsNone(data["result"]["percentage"])
        self.assertEqual(len(data["subjects"]), 1)
        self.assertIsNone(data["subjects"][0]["theory"])

    def test_maximum_requires_a_printed_value(self):
        for stem, expected in [("10_1", 100), ("12_1", None)]:
            data = migrate(stem, {
                "student_info": {"enrollment_no": "0000001"}, "result": {},
                "subjects": [{"total": 72, "max_marks": 100}],
            })
            self.assertEqual(data["subjects"][0]["max_marks"], expected)

    def test_preserve_manual_edits(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "10_1.json"
            path.write_text('{"reviewed":true}')
            self.assertEqual(read_gold(path), {"reviewed": True})
