import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from training.finetune_marksheets import load_split, reviewed_completion


class TrainingTargetsTest(unittest.TestCase):
    def test_masks_only_unreviewed_values_and_preserves_printed_format(self):
        scalar = {"type": ["string", "null"]}
        schema = {
            "type": "object",
            "properties": {
                "subjects": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": dict.fromkeys(
                            ("code", "practical", "internal_assessment", "total"), scalar
                        ),
                    },
                }
            },
        }
        expected = {"subjects": [{"code": "001", "practical": None, "total": 95}]}
        target, spans = reviewed_completion(expected, schema)
        self.assertEqual(
            json.loads(target),
            {"subjects": [{"code": "001", "practical": None, "internal_assessment": None, "total": "95"}]},
        )
        self.assertEqual(len(spans), 1)
        start, end = spans[0]
        self.assertTrue(target[:start].endswith('"internal_assessment":'))
        self.assertEqual(target[start:end], "null")

    def test_totals_only_rows_cannot_enter_full_completion_loss(self):
        with TemporaryDirectory() as directory:
            manifest = Path(directory) / "train.jsonl"
            manifest.write_text(
                json.dumps({"split": "train", "group": "test", "label_scope": "printed_subject_totals_only"}),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "Unreviewed completion excluded"):
                load_split(manifest, "train")


if __name__ == "__main__":
    unittest.main()
