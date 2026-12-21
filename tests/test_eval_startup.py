import subprocess
import sys
import unittest
from pathlib import Path


class EntryPoints(unittest.TestCase):
    def test_import_without_repo_on_search_path(self):
        root = Path(__file__).resolve().parents[1]
        for name in ["benchmarks/run_test_and_save.py", "benchmarks/run_uitars_benchmark.py",
                     "training/prepare_dataset.py", "training/test_few_shot.py"]:
            with self.subTest(script=name):
                subprocess.run(
                    [sys.executable, "-I", "-B", "-c", "import runpy, sys; runpy.run_path(sys.argv[1])",
                     str(root / name)],
                    check=True,
                )
