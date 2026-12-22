import importlib
import json
import unittest

extractor = importlib.import_module("pipeline.extract")


class ExtractTests(unittest.TestCase):
    def test_cleanup_never_modifies_quoted_text(self):
        payload = '{"roll_no":"Roll No: 001234","name":"Name, }"}'
        fence = chr(96) * 3
        self.assertEqual(extractor.clean_json_response(f"{fence}json\n{payload}\n{fence}"), payload)
        with self.assertRaises(ValueError):
            json.loads(extractor.clean_json_response(payload + payload))
