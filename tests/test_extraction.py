import importlib
import unittest
from unittest.mock import patch
from PIL import Image

engine = importlib.import_module("pipeline.extract")


class ExtractionTests(unittest.TestCase):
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
