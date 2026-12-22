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

    @patch.dict("os.environ", {"VLM_OCR_EVIDENCE": "1"})
    @patch("pipeline.ocr_evidence.shutil.which", return_value="tesseract")
    @patch("pipeline.ocr_evidence.read_ocr")
    def test_class_x_grade_grid_after_failed_layout(self, read, _binary):
        from PIL import ImageDraw
        from pipeline.ocr_evidence import corroborate_totals

        # Synthetic ruled table with two sets of FA, SA, grade and point cells.
        image = Image.new("L", (1000, 1400), 255)
        draw = ImageDraw.Draw(image)
        for y in (190, 210, 230, 250, 350):
            draw.line((50, y, 660, y), fill=0, width=2)
        for x in range(260, 661, 50):
            draw.line((x, 190, x, 350), fill=0, width=2)
        names = ["Language B", "Art", "History", "Music", "Geography"]
        read.side_effect = [
            "Subject Code and Name   Cumulative Grade Point Average (CGPA)", "",
            "Class X\nGrade Overall (FA+SA)\nFA SA Grade Grade Point (GP)",
            "\n".join(f"{i:03} {name.upper()}" for i, name in enumerate(names, 1)),
            "B1 08\nA2 09\nAl* 10\nB2 07\nC1 06",
        ]
        raw = {"subjects": [{"name": name, "total": point} for name, point in
                            zip(["Language", "Other", *names[2:]], [8, 9, 10, 7, 6])]}
        result = corroborate_totals(reconcile_readings(raw, None, ["Check layout"]), image)
        sheet, warnings = validate(result)
        self.assertIn("Check layout", warnings)
        self.assertEqual([s.name for s in sheet.subjects], [n.upper() for n in names])
        self.assertEqual([s.grade for s in sheet.subjects], ["B1", "A2", "A1", "B2", "C1"])
        self.assertEqual([s.grade_point for s in sheet.subjects], [8, 9, 10, 7, 6])
        self.assertTrue(all(s.total is None for s in sheet.subjects))
        self.assertIsNone(sheet.calculated)

    def test_mixed_marks_and_points_keep_even_equal_values(self):
        layout, warnings = parse_header({
            "header": "Subject | Total | Grade | Grade Point (GP)", "row_count": 1,
        })
        aligned = map_transcription(layout, {"rows": [{
            "cells": ["Art", "10", "A1", "10"], "category": None,
        }]})
        general = {"subjects": [{"name": "Art", "total": "10", "grade": "A1"}]}
        sheet, _ = validate(reconcile_readings(general, aligned, warnings))
        row = sheet.subjects[0]
        self.assertEqual((row.total, row.grade, row.grade_point), (10, "A1", 10))
        self.assertNotIn("grade_point", general["subjects"][0])

    def test_grade_grid_requires_headings_and_complete_alignment(self):
        from pipeline.grade_table import grade_rows

        header = "Class X FA SA Grade Grade Point (GP)"
        self.assertFalse(grade_rows(header + " Total", "001 ART", "A1 10"))
        self.assertFalse(grade_rows("Class X Grade", "001 ART", "A1 10"))
        self.assertFalse(grade_rows(header, "001 ART\n002 MUSIC", "A1 10"))

    def test_aligned_grade_columns_restore_missing_row(self):
        layout, warnings = parse_header({"header": "Subject | Grade | GP", "row_count": 2})
        aligned = map_transcription(layout, {"rows": [
            {"cells": ["Art", "A2", "09"], "category": None},
            {"cells": ["Music", "A1", "10"], "category": None},
        ]})
        general = {"subjects": [{"name": "Music", "total": "10"}]}
        sheet, _ = validate(reconcile_readings(general, aligned, warnings))
        self.assertEqual([(s.name, s.grade, s.grade_point, s.total) for s in sheet.subjects],
                         [("Art", "A2", 9, None), ("Music", "A1", 10, None)])
