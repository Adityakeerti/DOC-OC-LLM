import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from PIL import Image

from dataset.build_manifest import build
from training.prepare_dataset import publish


class SafeBuild(unittest.TestCase):
    def test_preserve_annotations_and_manifest(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            labels = root / "ground_truth"
            labels.mkdir()
            label = labels / "10_1.json"
            label.write_text('{"board":"CBSE"}')
            image = root / "10_1.png"
            Image.new("RGB", (32, 32)).save(image)
            manifest = build(root)
            self.assertEqual(json.loads(label.read_text()), {"board": "CBSE"})
            image.unlink()
            with self.assertRaises(ValueError):
                build(root)
            self.assertEqual(json.loads((root / "manifest.json").read_text()), manifest)

    def test_split_publish_is_atomic(self):
        with TemporaryDirectory() as folder:
            out = Path(folder) / "split"
            with self.assertRaises(TypeError):
                publish({"a.jsonl": [{}], "b.jsonl": [set()]}, out)
            self.assertFalse(out.exists())
            publish({"a.jsonl": [{}]}, out)
            with self.assertRaises(FileExistsError):
                publish({}, out)
