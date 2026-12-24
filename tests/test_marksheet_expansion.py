import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from training.expand_marksheet_dataset import (
    candidate_representatives,
    expand,
    reproduce_pdf_render,
    verified_render_pairs,
)


class MarksheetExpansionTests(unittest.TestCase):
    def test_exact_render_proof_rejects_changed_jpeg(self):
        import pymupdf

        with tempfile.TemporaryDirectory() as directory:
            previous = Path.cwd()
            try:
                os.chdir(directory)
                pdf = Path("MainDataset/synthetic.pdf")
                jpg = pdf.parent / "first_page_jpg" / "synthetic.jpg"
                jpg.parent.mkdir(parents=True)
                with pymupdf.open() as document:
                    page = document.new_page()
                    page.insert_text((50, 50), "Synthetic sample")
                    document.save(pdf)
                rendered = reproduce_pdf_render(pdf)
                self.assertTrue(rendered.startswith(b"\xff\xd8"))
                jpg.write_bytes(rendered)
                inventory = {"pdf": [pdf], "jpg": [jpg]}
                self.assertEqual(len(verified_render_pairs(inventory)), 1)
                jpg.write_bytes(rendered + b"changed")
                self.assertEqual(verified_render_pairs(inventory), {})
            finally:
                os.chdir(previous)

    def test_only_train_variants_enter_training_and_group_is_retained(self):
        def row(digest, path, link):
            return {"sha256": digest, "paths": [path], "possible_transforms": [link]}
        inventory = [
            row("a", "train.jpg", "b"),
            row("b", "train.pdf", "a"),
            row("c", "val.jpg", "d"),
            row("d", "val.pdf", "c"),
        ]
        train = {"id": "train", "image": "train.jpg", "group": "student-a",
                 "split": "train", "label_scope": "reviewed_record", "expected": {"subjects": []}}
        validation = dict(train, id="val", image="val.jpg", group="student-b", split="validation")
        verified = {
            ("a", "b"): ("b", "a", Path("train.pdf")),
            ("c", "d"): ("d", "c", Path("val.pdf")),
        }
        with patch("training.expand_marksheet_dataset.pdf_text_metadata", return_value={}):
            expanded, queue = expand([train], [train, validation], inventory, verified)
        self.assertEqual(len(expanded), 2)
        self.assertEqual(expanded[-1]["group"], train["group"])
        self.assertEqual(expanded[-1]["expected"], train["expected"])
        self.assertEqual(expanded[-1]["image"], "train.pdf")
        self.assertEqual(candidate_representatives(queue), [])

    def test_candidate_representatives_have_no_expected_labels(self):
        queue = [{
            "transform_group": "unreviewed",
            "anchors": [],
            "candidates": {
                "a": {"paths": ["source.pdf"]},
                "b": {"paths": ["dataset/first_page_jpg/source.jpg"]},
            },
        }]
        [candidate] = candidate_representatives(queue)
        self.assertEqual(candidate["image"], "source.pdf")
        self.assertEqual(candidate["label_scope"], "unreviewed_candidate")
        self.assertNotIn("expected", candidate)
        self.assertEqual(len(candidate["members"]), 2)


if __name__ == "__main__":
    unittest.main()
