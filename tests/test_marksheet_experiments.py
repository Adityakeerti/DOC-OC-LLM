import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from training.run_marksheet_experiments import adapter_key, log_stats, validation_key


def metric(exact, fields, totals):
    return {"raw": {"exact_record": {"correct": exact, "reviewed": 2}, "fields": {
        "board": {"correct": fields, "reviewed": 2},
        "subjects.total": {"correct": totals, "reviewed": 10},
        "subjects.total.printed_numeric": {"correct": totals, "reviewed": 10},
        "totals": {"correct": totals, "reviewed": 10},
    }}}


class ExperimentSelectionTests(unittest.TestCase):
    def test_leaf_counts_once_and_exact_has_priority(self):
        self.assertEqual(validation_key(metric(1, 2, 5)), (1, 7, 5))
        self.assertGreater(validation_key(metric(2, 0, 0)), validation_key(metric(1, 2, 5)))

    def test_parameter_and_epoch_tiebreakers(self):
        earlier = {"metrics": metric(0, 2, 5), "trainable_parameters": 100, "epoch": 1}
        self.assertGreater(adapter_key(earlier), adapter_key({**earlier, "epoch": 2}))
        self.assertGreater(adapter_key(earlier), adapter_key({**earlier, "trainable_parameters": 200}))

    def test_memory_summary_preserves_worst_observed_step(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "probe.log"
            data = [{"trainable_parameters": 100},
                    {"phase": "completed_step", "peak_allocated_mib": 3000, "peak_reserved_mib": 3500, "device_free_mib": 800},
                    {"phase": "completed_step", "peak_allocated_mib": 3100, "peak_reserved_mib": 3600, "device_free_mib": 600}]
            path.write_text("log\n" + "\n".join(map(json.dumps, data)))
            stats = log_stats(path)
            self.assertEqual(stats["steps"], 2)
            self.assertEqual(stats["peak_reserved_mib"], 3600)
            self.assertEqual(stats["min_free_mib"], 600)
            self.assertEqual(stats["trainable_parameters"], 100)


if __name__ == "__main__":
    unittest.main()
