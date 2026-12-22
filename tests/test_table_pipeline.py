import json
import unittest
from unittest.mock import patch

from PIL import Image

import importlib

from pipeline.ocr_evidence import apply_ocr_totals, reconcile_readings
from pipeline.table import extract_aligned, map_transcription, parse_header
from pipeline.validate import validate

engine = importlib.import_module("pipeline.extract")


class TablePipelineTests(unittest.TestCase):
    def test_physical_positions_preserve_blank_and_exclude_maximum_from_score(self):
        layout, warnings = parse_header({
            "header": "MAX MARKS | SUBJECT CODE | SUBJECT | THEORY | PR | IA | TOTAL | TOTAL IN WORDS | GRADE",
            "row_count": 2,
        })
        self.assertEqual(warnings, [])
        result = map_transcription(layout, {"rows": [{
            "cells": ["100", "001", "English", "65", None, "12", "77", "seventy seven", "A"],
            "category": None,
        }]})
        row = result["subjects"][0]
        self.assertEqual((row["max_marks"], row["code"], row["theory"], row["practical"],
                          row["internal_assessment"], row["total"]), ("100", "001", "65", None, "12", "77"))
        self.assertTrue(result["_layout_warnings"])
        with self.assertRaisesRegex(ValueError, "wrong number"):
            map_transcription(layout, {"rows": [{"cells": ["100", "001", "English", "65", "12", "77"], "category": None}]})

    def test_bilingual_header(self):
        layout, _ = parse_header({"header": "विषय कोड | विषय | लिखित | प्रायोगिक | योग", "row_count": 5})
        self.assertEqual([c.role for c in layout.columns], ["code", "name", "theory", "practical", "total"])

    def test_text_evidence_requires_agreement_and_unique_subject(self):
        raw = {"subjects": [{"name": "English", "total": "100"}]}
        positioned = {"subjects": [{"name": "English", "code": "001", "total": "77"}]}
        corrected = apply_ocr_totals(raw, "001 English | 65 | 12 | 077 | SEVENTY SEVEN | A1", positioned)
        self.assertEqual(corrected["subjects"][0]["total"], "77")
        self.assertEqual(corrected["subjects"][0]["code"], "001")
        for text in ["001 English 065 012 077 SEVENTY EIGHT", "002 English Literature 065 012 077 SEVENTY SEVEN"]:
            self.assertEqual(apply_ocr_totals(raw, text)["subjects"][0]["total"], "100")
        conflict = apply_ocr_totals(raw, "English 77 SEVENTY SEVEN\nEnglish 78 SEVENTY EIGHT")
        self.assertEqual(conflict["subjects"][0]["total"], "100")
        self.assertTrue(any("competing totals" in warning for warning in conflict["_layout_warnings"]))
        sheet, warnings = validate(corrected)
        self.assertEqual(sheet.subjects[0].total, 77)
        self.assertTrue(warnings)
        self.assertIsNone(sheet.calculated)

    def test_reads_disagree_without_changing_original_marks(self):
        base = {"subjects": [{"name": "English", "theory": "67", "total": "67"}]}
        aligned = {"subjects": [{"name": "English", "theory": "76", "total": "76"}]}
        extracted = reconcile_readings(base, aligned, [])
        self.assertEqual(extracted["subjects"][0]["total"], "67")
        self.assertTrue(extracted["_layout_warnings"])

    @patch.dict("os.environ", {"VLM_BACKEND": "http", "VLM_EXTRACTION_MODE": "table", "VLM_OCR_EVIDENCE": "0"})
    @patch.object(engine.httpx, "post")
    def test_default_reads_layout_then_transcribes_then_cross_checks(self, post):
        responses = [
            {"header": "SUBJECT | THEORY | TOTAL", "row_count": 1},
            {"board": "Board A", "examination": "Year X", "student_info": {}, "result": {},
             "rows": [{"cells": ["Math", "80", "80"], "category": None}]},
            {"board": "Board A", "examination": "Year X", "student_info": {}, "result": {},
             "subjects": [{"name": "Math", "theory": "80", "total": "80"}]},
        ]
        post.return_value.json.side_effect = [
            {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(response)}}]}
            for response in responses
        ]
        result = engine.extract(Image.new("RGB", (12, 12)))
        self.assertEqual(result["subjects"][0]["total"], "80")
        self.assertEqual(post.call_count, 3)
        prompts = [call.kwargs["json"]["messages"][0]["content"] for call in post.call_args_list]
        self.assertIn("table header", prompts[0])
        self.assertIn("LEFT TO RIGHT", prompts[1])


    def test_partial_model_read_disables_positional_update(self):
        calls = []
        def read(system, user, schema):
            calls.append(user)
            if len(calls) == 1:
                return {"header": "SUBJECT | TOTAL", "row_count": 2}
            raise ValueError("output limit")
        result, warnings = extract_aligned(read, engine.MARKSHEET_SCHEMA, "identity")
        self.assertIsNone(result)
        self.assertEqual(len(calls), 2)
        self.assertTrue(any("could not be aligned" in message for message in warnings))
