"""Compatibility command: python benchmarks/run_uitars_benchmark.py [report.json]."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from benchmarks.benchmark import main


if __name__ == "__main__":
    raise SystemExit(main(legacy=True))
