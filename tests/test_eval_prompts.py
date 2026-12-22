from importlib import import_module
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from training.test_few_shot import compare, EXAMPLES


class PromptExperiment(unittest.TestCase):
    def test_pairing_and_overlap(self):
        engine = import_module("pipeline.extract")
        with TemporaryDirectory() as folder, patch.object(engine, "SYSTEM_PROMPT", "baseline"):
            root = Path(folder)
            gold = {"student_info": {"name": "Example 123 Person"}, "subjects": []}
            (root / "a.json").write_text(json.dumps(gold))
            paths = [root / "a.jpg", root / "b.jpg"]
            calls = []

            def run(items, directory):
                calls.append((engine.SYSTEM_PROMPT, items))
                return {"completed": len(items)}

            with patch("training.test_few_shot.evaluate", side_effect=run):
                self.assertEqual(compare(paths, root)["reviewed"], 1)
                self.assertEqual(calls, [])
                report = compare(paths, root, live=True)
                self.assertEqual(calls, [("baseline", paths[:1]), ("baseline" + EXAMPLES, paths[:1])])
                self.assertEqual(engine.SYSTEM_PROMPT, "baseline")
                self.assertNotIn("Example 123 Person", json.dumps(report))
                engine.SYSTEM_PROMPT = "Example-123 Person"
                with self.assertRaises(ValueError):
                    compare(paths, root, live=True)
                self.assertEqual(len(calls), 2)
