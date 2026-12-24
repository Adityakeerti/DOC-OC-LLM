import argparse
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from training.finetune_marksheets import BROAD_TRAINABLE, TRAINABLE
from training.optimize_marksheets import (
    accumulation_windows, configuration, epoch_order, merge_memory, restore_checkpoint, save_checkpoint
)


class OptimizationTest(unittest.TestCase):
    def test_short_final_accumulation_window(self):
        windows = list(accumulation_windows([1, 2, 3, 4, 5], 2))
        self.assertEqual(windows, [[1, 2], [3, 4], [5]])
        self.assertEqual([sum([1 / len(w)] * len(w)) for w in windows], [1, 1, 1])

    def test_epoch_sampling_is_resume_independent(self):
        records = list(range(10))
        first = epoch_order(records, 4050, 2)
        epoch_order(records, 4050, 1)
        self.assertEqual(first, epoch_order(records, 4050, 2))
        self.assertEqual(sorted(first), records)
        self.assertNotEqual(first, epoch_order(records, 4050, 3))

    def test_targets_are_language_only(self):
        prefix = "model.language_model.layers.2."
        self.assertIsNotNone(TRAINABLE.fullmatch(prefix + "self_attn.q_proj"))
        self.assertIsNone(TRAINABLE.fullmatch(prefix + "mlp.gate_proj"))
        for projection in ("self_attn.k_proj", "self_attn.o_proj", "mlp.down_proj"):
            self.assertIsNotNone(BROAD_TRAINABLE.fullmatch(prefix + projection))
        self.assertIsNone(BROAD_TRAINABLE.fullmatch("model.vision_tower.layers.2.mlp.down_proj"))

    def test_resume_configuration_fingerprints_labels_and_schedule(self):
        with TemporaryDirectory() as directory:
            train = Path(directory) / "train"
            validation = Path(directory) / "validation"
            train.write_text("train")
            validation.write_text("validation")
            args = argparse.Namespace(
                train=train, validation=validation, model="test", revision="hash",
                rank=16, target="broad", epochs=4, grad_accum=2, learning_rate=0.0002,
                warmup_ratio=0.1, max_grad_norm=1, seed=4050
            )
            initial = configuration(args)
            train.write_text("updated")
            self.assertNotEqual(initial, configuration(args))
            train.write_text("train")
            self.assertEqual(initial, configuration(args))
            args.epochs = 5
            self.assertNotEqual(initial, configuration(args))

    def test_peak_memory_tracks_max_and_free_min(self):
        summary = dict(peak_allocated_mib=100, peak_reserved_mib=200, min_device_free_mib=300)
        merge_memory(summary, dict(peak_allocated_mib=150, peak_reserved_mib=190, min_device_free_mib=250))
        self.assertEqual(summary, dict(peak_allocated_mib=150, peak_reserved_mib=200, min_device_free_mib=250))

    @unittest.skipUnless(importlib.util.find_spec("peft"), "requires fine-tuning environment")
    def test_checkpoint_resume_matches_uninterrupted_optimizer_step(self):
        import torch
        from peft import LoraConfig, get_peft_model

        def setup():
            torch.manual_seed(123)
            model = get_peft_model(torch.nn.Sequential(torch.nn.Linear(3, 3)), LoraConfig(target_modules=["0"], r=2))
            optimizer = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=.01)
            scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=4)
            return model, optimizer, scheduler

        def step(model, optimizer, scheduler):
            optimizer.zero_grad()
            model(torch.randn(2, 3)).square().mean().backward()
            optimizer.step()
            scheduler.step()

        model, optimizer, scheduler = setup()
        step(model, optimizer, scheduler)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            with patch("torch.cuda.get_rng_state_all", return_value=[]), patch("torch.cuda.set_rng_state_all"):
                save_checkpoint(root, 1, model, optimizer, scheduler, {"test": True}, 1)
                step(model, optimizer, scheduler)
                resumed, resumed_optimizer, resumed_scheduler = setup()
                epoch, steps = restore_checkpoint(
                    root / "epoch-1", resumed, resumed_optimizer, resumed_scheduler, {"test": True}
                )
                self.assertEqual((epoch, steps), (1, 1))
                step(resumed, resumed_optimizer, resumed_scheduler)
                self.assertEqual(scheduler.state_dict(), resumed_scheduler.state_dict())
                self.assertTrue(all(torch.equal(a, b) for a, b in zip(model.parameters(), resumed.parameters())))


if __name__ == "__main__":
    unittest.main()
