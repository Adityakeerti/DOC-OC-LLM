# Gemma 4 E2B local QLoRA capacity experiment

The expanded training set contains ten image inputs from six reviewed marksheets and four student groups. Four additional inputs are byte-verified PDF originals of the reviewed training images. Validation and development-test remain two reviewed marksheets each, with their original group isolation. The five totals-only sheets remain a field-level regression set. See the [expanded dataset audit](../dataset/expanded_audit.md).

## Fixed experiment

| Setting | Value |
| --- | --- |
| Base checkpoint | google/gemma-4-E2B-it at revision `4adf15748de9e1a0097b6274cee9c15836c41c37` |
| Quantization | NF4 with double quantization |
| Compute | BF16 |
| Frozen weights | Vision and audio encoders, original language weights |
| CPU offload | Frozen per-layer input embedding table, transferring only selected rows |
| Activation checkpointing | Enabled, non-reentrant |
| Micro-batch | 1 image |
| Effective batch | 2 images by gradient accumulation |
| Adapter targets | Attention q/v; broad language attention q/k/v/o and MLP gate/up/down where available |
| Ranks | 8, 16, 32, 64 |
| Maximum epochs | 4 per configuration |
| AdamW learning rate | 0.0002 |
| Schedule | Cosine decay, 10% warmup |
| Gradient norm clipping | 1.0 |
| Early stopping | 2 consecutive validation epochs without improvement |
| Seed | 4050 |
| Minimum measured device headroom | 512 MiB |

Every configuration starts with a one-optimizer-step memory probe, accumulating gradients from the longest available training input. A passing probe permits sequential training and validation. Epoch checkpoints include the adapter, optimizer, scheduler, random-number states, and manifest hashes. The checkpoint selection order is exact-record count, raw correct reviewed fields, correct printed numeric subject totals, fewer trainable parameters, and earlier epoch. The scorer, image preprocessing, JSON schema, constrained decoding, and prompt match the previous native experiment.

The validation set has one known student group and two sheets. Selection metrics on this set are development evidence, and the independent holdout remains unavailable.

## Reproduction

Use the pinned Python environment and public cached checkpoint described in the [original experiment report](gemma-marksheet-finetuning.md). Run from the repository root.

```bash
umask 077
export HF_HUB_OFFLINE=1
DOC_OC_FT_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/dococ-gemma-ft"
FT_PY="$DOC_OC_FT_DIR/venv/bin/python"
GEMMA_MODEL="$HOME/.cache/huggingface/hub/models--google--gemma-4-E2B-it/snapshots/4adf15748de9e1a0097b6274cee9c15836c41c37"
"$FT_PY" -m training.audit_marksheet_dataset --write
"$FT_PY" -m training.expand_marksheet_dataset --write
"$FT_PY" -m training.run_marksheet_experiments \
  --train training/data/expanded_train.jsonl \
  --validation training/data/expanded_validation.jsonl \
  --model "$GEMMA_MODEL" --output training/data/marksheet-sweep \
  --results results/finetuning/marksheet-sweep \
  --ranks 8 16 32 64 --targets attention broad --epochs 4 \
  --grad-accum 2 --patience 2 --learning-rate 0.0002 \
  --warmup-ratio 0.1 --max-grad-norm 1.0 --seed 4050 --min-free-mib 512
```

To resume an interrupted sweep, rerun the identical command with `--resume`. A fresh sweep requires a fresh ignored output directory. The controller writes separate private probe and training logs, validation predictions and score reports, and sweep state. Adapter weights and the approved reference manifests stay within the ignored local directories.

## Measured attention-only configurations

The fresh constrained base validation generated two parseable records, with 0/2 exact records, 66/113 reviewed fields (58.4%), and 3/11 printed numeric subject totals. All four attention-only ranks completed their memory probes and four training epochs without an out-of-memory error. Training duration is the sum of training subprocess wall times, including base loading and checkpoint writing. It excludes probes and validation generation.

| Rank | Parameters | Probe reserved (MiB) | Training peak allocated / reserved (MiB) | Minimum free (MiB) | Training seconds | Best epoch | Exact | Fields | Printed numeric subject totals |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 | 1,339,392 | 2,740 | 2,546.1 / 3,252 | 2,395.7 | 119.7 | 4 | 0/2 | 76/113 | 6/11 |
| 16 | 2,678,784 | 2,762 | 2,566.6 / 3,272 | 2,375.7 | 119.8 | 2 | 0/2 | 76/113 | 6/11 |
| 32 | 5,357,568 | 2,806 | 2,607.6 / 3,314 | 2,333.7 | 119.5 | 2 | 0/2 | 72/113 | 6/11 |
| 64 | 10,715,136 | 2,902 | 2,689.5 / 3,408 | 2,239.7 | 120.2 | 2 | 0/2 | 72/113 | 5/11 |

Rank 8 leads this family under the fixed tie-breaking rule. The rank-16, rank-32 and rank-64 configurations triggered the patience rule at epoch four, which was also their planned final epoch.
