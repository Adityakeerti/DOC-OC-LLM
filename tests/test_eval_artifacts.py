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

    def test_metadata_follows_content(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            first = root / "10_1.jpg"
            second = root / "state_sample_ms7.jpg"
            Image.new("RGB", (8, 8)).save(first)
            second.write_bytes(first.read_bytes())
            result = build(root)
            self.assertEqual(result["board_counts"], {"Unknown": 2})
            self.assertEqual(result["unique_images"], 1)
            result["records"][0].update(board="CISCE", **{"class": 10})
            (root / "manifest.json").write_text(json.dumps(result))
            self.assertEqual(build(root)["board_counts"], {"CISCE": 1, "Unknown": 1})
            Image.new("RGB", (8, 8), "red").save(first)
            self.assertEqual(build(root)["board_counts"], {"Unknown": 2})
