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
