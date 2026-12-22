import math
import unittest
from PIL import Image

from training.analyze_layers import distance, profile


class Layers(unittest.TestCase):
    def test_distance(self):
        self.assertEqual(distance([1, 0], [-1, 0]), (-1.0, math.pi))
        self.assertEqual(distance([1, 0], [0, 1]), (0.0, math.pi / 2))
        for invalid in [[0, 0], [1], [1, math.nan]]:
            with self.assertRaises(ValueError):
                distance([1, 0], invalid)

    def test_measure_every_scan(self):
        images = [Image.new("RGB", (10, 10), c) for c in ["red", "blue"]]

        def forward(image):
            red, _, blue = image.getpixel((0, 0))
            return [[1, 0], [red, blue]]

        self.assertEqual(profile(images), {"mode": "preprocessing only", "documents": 2})
        report = profile(images, forward)
        self.assertEqual(report["pairs"][0]["mean_angle_radians"], math.pi / 4)
        self.assertEqual(report["pairs"][0]["mean_cosine"], 0.5)
        with self.assertRaises(ValueError):
            profile([], forward)
