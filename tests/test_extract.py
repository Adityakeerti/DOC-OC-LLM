import importlib
import json
from unittest.mock import patch

from PIL import Image
import httpx
import unittest

extractor = importlib.import_module("pipeline.extract")


class ExtractTests(unittest.TestCase):
    def test_cleanup_never_modifies_quoted_text(self):
        payload = '{"roll_no":"Roll No: 001234","name":"Name, }"}'
        fence = chr(96) * 3
        self.assertEqual(extractor.clean_json_response(f"{fence}json\n{payload}\n{fence}"), payload)
        with self.assertRaises(ValueError):
            json.loads(extractor.clean_json_response(payload + payload))

    def test_http_timeout_does_not_switch_backend(self):
        with patch.dict("os.environ", {"VLM_BACKEND": "http"}), \
                patch.object(extractor.httpx, "post", side_effect=httpx.ReadTimeout("timed out")), \
                patch.object(extractor, "extract_inprocess") as fallback:
            with self.assertRaises(httpx.ReadTimeout):
                extractor.extract(Image.new("RGB", (2, 2)))
            fallback.assert_not_called()

    def test_incomplete_or_invalid_output_is_rejected(self):
        for content in ('{"a": 1, "a": 2}', '{"score": NaN}', '[]', '{"unclosed"', None):
            with self.assertRaises(ValueError):
                extractor.parse_response(content)
        with patch.dict("os.environ", {"VLM_BACKEND": "http"}), \
                patch.object(extractor.httpx, "post") as send:
            send.return_value.json.return_value = {"choices": [
                {"finish_reason": "length", "message": {"content": '{"score": 70}'}}]}
            with self.assertRaisesRegex(ValueError, "normal completion"):
                extractor.extract(Image.new("RGB", (2, 2)))

    def test_diagnostic_settings_omit_secrets(self):
        with patch.dict("os.environ", {"VLM_API_KEY": "sensitive-token", "VLM_API_URL": "private-url",
                                      "VLM_BACKEND": "http"}):
            settings = extractor.extraction_settings()
        self.assertEqual(len(settings["prompt_sha256"]), 64)
        self.assertEqual(len(settings["schema_sha256"]), 64)
        self.assertNotIn("sensitive-token", repr(settings))
        self.assertNotIn("private-url", repr(settings))
