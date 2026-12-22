import importlib
import unittest
from unittest.mock import patch
from PIL import Image

engine = importlib.import_module("pipeline.extract")


class ExtractionTests(unittest.TestCase):
    @patch.dict("os.environ", {"VLM_EXTRACTION_MODE": "single"})
    @patch.object(engine.httpx, "post")
    def test_greedy_protocol(self, send):
        send.return_value.json.return_value = {"choices": [
            {"finish_reason": "stop", "message": {"content": '{"board":"X"}'}}]}
        engine.extract(Image.new("RGB", (16, 16)))
        payload = send.call_args.kwargs["json"]
        self.assertEqual(payload["temperature"], 0)
        self.assertIsInstance(payload["seed"], int)

    def test_no_real_ids_or_marksheet_examples(self):
        self.assertNotRegex(engine.SYSTEM_PROMPT, r"\d{6,}")

    def test_separate_columns(self):
        from pipeline.validate import Marksheet
        record = Marksheet.model_validate({
            "student_info": {"unique_id": "0000001", "index_no": "001/04"},
            "subjects": [{"name": "X", "code": "001", "internal_assessment": "09",
                          "practical": "11", "category": "additional"}],
            "result": {"cgpa": "8.5", "counting_rule": "best five"}})
        self.assertEqual(record.student_info.index_no, "001/04")
        self.assertEqual(record.subjects[0].internal_assessment, 9)
        self.assertEqual(record.subjects[0].practical, 11)
        self.assertIsNone(record.result.percentage)
