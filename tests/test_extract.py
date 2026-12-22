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
