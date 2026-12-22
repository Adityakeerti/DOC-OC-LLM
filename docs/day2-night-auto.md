# DOC-OC v6 overnight experiment plan

This is a historical experiment plan for a laptop with an RTX 4050 and 6 GB VRAM. Check available hardware, model files and storage before running it. No timing or accuracy target is a measured result.

## 1. Prepare a baseline

Record the Git revision, model and projector versions, GPU memory, context window, decoding settings and page resolution. Verify model access and run the unit suite. Keep original weights, annotations and earlier reports untouched. Use a new directory for each run.

## 2. Compare inference settings

Change one setting at a time while holding the test inputs fixed.

- Try different GPU offload settings and check the actual allocation.
- Compare FlashAttention and reasoning controls where the backend supports them.
- Test schema-constrained generation. Check incomplete and invalid responses separately.
- Evaluate 1200 and 1600 pixel long edges on small text, leading zeros and marks columns.

Use fictional examples for candidate and parent roles. Follow [the prompt guide](prompt.md) for leakage checks and paired evaluation.

## 3. Compare model families

Evaluate Gemma-4-E2B and Qwen2.5-VL-3B on the same authorized scans. Separate cold starts and warm runs. Measure per-page latency, peak memory, completion, warnings and field scores. Include skipped, missing and extra rows. Avoid declaring a winner from parser success.

## 4. Prepare an adapter experiment

Build private JSONL splits with `training/prepare_dataset.py` following the [dataset guide](../dataset/README.md). Verify that reviewed train, validation and test sets are nonempty and share no people or duplicate pages before fitting a model.

Candidate QLoRA settings include rank 16, alpha 32 and learning rate 0.0002. Check which attention projections and multimodal modules the chosen model exposes. Limit supervised loss to response tokens. Select settings on validation data and compare the final model against the baseline once on a held-out test set.

## 5. Inspect model representations

```bash
python training/analyze_layers.py /private/marksheets --check-inputs
python training/analyze_layers.py /private/marksheets --model /private/transformers-checkpoint --device cuda
```

The second command needs compatible local model weights and PyTorch. It measures adjacent hidden states at the last prompt token. High similarity alone does not establish that any layer can be removed. Preserve the baseline and evaluate any proposed architecture change separately.

## 6. Review outputs

Keep student records, model responses, logs, manifests and trained adapters private. Publish only reviewed code, synthetic tests and anonymized summaries. Report which measurements were actually taken, with sample counts and limitations.
