# Gemma 4 marksheet evaluation

No independent, human-labeled holdout was available. The final holdout contains zero eligible sheets and final accuracy is **unmeasured**. The local collection was used in development. See the [dataset audit](../dataset/finetuning_audit.md) for the approved splits and candidate inventory.

## Local baseline

Gemma 4 E2B Instruct ran directly on the images using its Q4_0 GGUF and multimodal projector with the existing first-page, EXIF, and 1600-pixel preprocessing. The shared prompt asks for printed values and preserves identifiers as strings. The local server constrained the response to the JSON schema. All 15 requests produced parseable JSON objects, and all 15 passed through the existing validator. An independent rerun using the committed CLI reproduced the raw responses byte for byte.

Exact-record scoring requires every reviewed field to match and every reviewed subject row to have a one-to-one match, with no extra rows. The scorer preserves identifier digits and distinguishes an explicit null from an omitted key. It compares numeric marks by value and ignores case and whitespace differences in ordinary text. A single enclosing Markdown JSON fence is counted separately and stripped before parsing. Totals include reviewed subject and grand totals, including explicit blanks. Counts below show correct over reviewed.

| Split | Output | Exact records | Identity | Subject codes | Component marks | Totals |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Train (6) | Raw | 0/6 | 15/38 | 16/22 | 38/77 | 11/39 |
| | Validated | 0/6 | 15/38 | 0/22 | 34/77 | 22/39 |
| Validation (2) | Raw | 0/2 | 7/12 | 10/11 | 22/33 | 11/13 |
| | Validated | 0/2 | 7/12 | 0/11 | 16/33 | 13/13 |
| Development test (2) | Raw | 0/2 | 6/12 | 6/12 | 12/24 | 8/14 |
| | Validated | 0/2 | 6/12 | 0/12 | 10/24 | 6/14 |
| Totals-only regression (5) | Raw and validated | — | — | — | — | 21/28 |

Across the ten broader sheets, raw output matched 26/51 printed numeric subject totals. The validator matched 37/51 and dropped all 45 eligible subject codes. Raw output had 1 missing and 18 extra subject rows on broader sheets, versus 3 missing and 5 extra after validation. The five partial sheets contributed four unmatched reviewed rows in each view. Across all 15 sheets, printed numeric subject totals were 47/79 raw and 58/79 validated. Both views scored 0/5 on the grade-only sheet's blank subject totals.

Raw errors included misassigned parent names, fabricated marks on grade-only rows, extra subjects, and theory/practical/internal marks shifted between columns or omitted. The validator recalculates totals and can remove rows and fields. Its output also filled all six reviewed blank grand totals.

## Reproduce the baseline locally

Set `GEMMA_GGUF_DIR` to the local model directory and `LLAMA_SERVER` to the local server executable. The run used llama.cpp build 11190 at commit `a6225cdcef14e49e7b49f43f0556470b0cc5e74d`. Its Q4_0 weights derive from `google/gemma-4-E2B-it-qat-q4_0-unquantized`. The model SHA-256 is `fa401b55b07ee70a54c6dae3903c783a6e65064312529ea57175cb5f8dec6634` and the projector SHA-256 is `021059cce659fe7f9170d5599761d7bbaf644b798dab9503aca30dc43e6beb14`.

```bash
"$LLAMA_SERVER" --host 127.0.0.1 --port 18081 \
  --model "$GEMMA_GGUF_DIR/gemma-4-E2B_q4_0-it.gguf" \
  --mmproj "$GEMMA_GGUF_DIR/gemma-4-E2B-it-mmproj.gguf" \
  --n-gpu-layers 35 --ctx-size 8192 --parallel 1 --threads 4 \
  --flash-attn on --reasoning off --reasoning-budget 0
```

```bash
umask 077
.venv/bin/python -m training.audit_marksheet_dataset --write
.venv/bin/python -m training.score_marksheets infer --backend gguf \
  --port 18081 --labels dataset/finetuning_reviewed.private.jsonl \
  --predictions results/finetuning/gguf-repro.raw.private.jsonl
.venv/bin/python -m training.score_marksheets score \
  --labels dataset/finetuning_reviewed.private.jsonl \
  --predictions results/finetuning/gguf-repro.raw.private.jsonl
for split in train validation development_test totals_regression; do
  .venv/bin/python -m training.score_marksheets score \
    --labels "training/data/reviewed_${split}.jsonl" \
    --predictions results/finetuning/gguf-repro.raw.private.jsonl --filter-predictions
done
.venv/bin/python -m unittest discover -s tests -p 'test_marksheet_*.py' -v
```

## Local LoRA setup

The training entry point uses the same Gemma prompt, schema, and image preprocessing as the evaluation runner. The native runtime uses NF4 weights with BF16 compute, keeps Gemma's frozen per-layer token embedding on CPU, and sends only the selected embeddings to CUDA. It freezes the vision encoder and updates rank-4 LoRA weights on language attention query and value projections. Loss covers the reviewed JSON completion. Prompt tokens and values outside a record's reviewed scope are masked. The five totals-only sheets are outside training and checkpoint selection.

The checksum-verified pretrained checkpoint completed one optimizer step on the longest training example (1,534 tokens). The RTX 4050 reported 6,141 MiB total and CUDA exposed 5,821.8 MiB to PyTorch. With 669,696 trainable parameters, PyTorch peaked at 2,527.7 MiB allocated and 2,734 MiB reserved, with 2,915.7 MiB free after the step. The completion loss was 0.8076. An earlier shape-only test with zero-filled weights verified the same memory path and adapter save and reload.

The subsequent training run completed 18 optimizer steps over three epochs on the six approved sheets with rank 4, learning rate 0.0002, and seed 4050. Mean per-example completion losses by epoch were 0.7671, 0.6441, and 0.4812. Peak training memory was 2,531.8 MiB allocated and 3,028 MiB reserved. Each epoch saved a local adapter under `training/data/gemma-adapters/`.

From the repo root on Linux with a CUDA 13.2-capable driver, install the pinned Python 3.12 environment and fetch the public checkpoint. Only the model download uses the network.

```bash
umask 077
DOC_OC_FT_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/dococ-gemma-ft"
GEMMA_REV=4adf15748de9e1a0097b6274cee9c15836c41c37
GEMMA_MODEL="$DOC_OC_FT_DIR/gemma-4-E2B-it-$GEMMA_REV"
FT_PY="$DOC_OC_FT_DIR/venv/bin/python"
[ -x "$FT_PY" ] || uv venv --python 3.12 "$DOC_OC_FT_DIR/venv"
uv pip install --python "$FT_PY" -r training/requirements-finetuning.txt
"$DOC_OC_FT_DIR/venv/bin/hf" download google/gemma-4-E2B-it \
  --revision "$GEMMA_REV" --local-dir "$GEMMA_MODEL"
printf '%s  %s\n' \
  2db5482b20d746879bb3ef79b5203e9075a2e2b98f54ec7c2f281c1477ddc550 \
  "$GEMMA_MODEL/model.safetensors" | sha256sum --check
"$FT_PY" -m training.audit_marksheet_dataset --write
"$FT_PY" -m training.finetune_marksheets --model "$GEMMA_MODEL" \
  --train training/data/reviewed_train.jsonl \
  --validation training/data/reviewed_validation.jsonl --probe
```

The probe measures one optimizer step on the longest training example. For a full run after a passing probe, replace `--probe` with `--epochs 3 --output training/data/gemma-adapters`. Evaluate the saved epoch adapters on `reviewed_validation.jsonl` using `training.score_marksheets infer --backend transformers --model "$GEMMA_MODEL" --adapter <local adapter directory>` and the same `score` subcommand as the baseline. Run the matched native base through the same command with the adapter argument omitted. Choose the epoch with the highest raw exact-record count on validation, breaking ties by the number of correct reviewed fields and then by the earlier epoch. Freeze the selected adapter, model revision, preprocessing, prompt, and scoring code before scoring the development-test split. The GGUF baseline uses a different checkpoint and decoding runtime.

## Adapter selection on validation

All four runs generated and parsed 2/2 responses. Each response enclosed the JSON in a Markdown fence. Scores use raw JSON field values.

| Native checkpoint | Exact records | All reviewed fields | Identity | Subject codes | Component marks | Totals |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Base | 0/2 | 65/113 | 6/12 | 4/11 | 20/33 | 3/13 |
| Epoch 1 | 0/2 | 63/113 | 4/12 | 4/11 | 20/33 | 3/13 |
| Epoch 2 | 0/2 | 64/113 | 6/12 | 4/11 | 16/33 | 6/13 |
| Epoch 3 | 0/2 | 73/113 | 6/12 | 10/11 | 23/33 | 3/13 |

Epoch 3 won the reviewed-field tiebreaker and was frozen before the native development-test run. The local freeze record in `results/finetuning/native-frozen.private.json` pins the adapter and code hashes, model revision, and generation settings. The selected local adapter is `training/data/gemma-adapters/epoch-3/`.

## Matched native evaluation

The base and selected adapter used the same checkpoint, NF4 runtime, preprocessing, prompt, schema, greedy decoding, and scorer. The native decoder generated freely with a 2,048-token cap. Both models completed generation on 2/2 development-test sheets. All four responses closed the `subjects` array with a `}` where JSON requires a `]`. Both models therefore produced 0/2 parseable records and missed all 12 reviewed subject rows. The existing validator received no parseable development-test records.

| Split | Native model | Output | Parsed | Exact records | Identity | Subject codes | Component marks | Totals | Rows missing / extra |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Train | Base | Raw | 3/6 | 0/6 | 6/38 | 2/22 | 12/77 | 7/39 | 21 / 2 |
| Train | Base | Validated | 3/6 | 0/6 | 5/38 | 0/22 | 8/77 | 6/39 | 23 / 3 |
| Train | Epoch 3 | Raw | 4/6 | 0/6 | 10/38 | 0/22 | 25/77 | 9/39 | 17 / 10 |
| Train | Epoch 3 | Validated | 4/6 | 0/6 | 11/38 | 0/22 | 15/77 | 10/39 | 16 / 4 |
| Validation | Base | Raw | 2/2 | 0/2 | 6/12 | 4/11 | 20/33 | 3/13 | 0 / 0 |
| Validation | Base | Validated | 2/2 | 0/2 | 6/12 | 0/11 | 16/33 | 3/13 | 0 / 0 |
| Validation | Epoch 3 | Raw | 2/2 | 0/2 | 6/12 | 10/11 | 23/33 | 3/13 | 0 / 0 |
| Validation | Epoch 3 | Validated | 2/2 | 0/2 | 6/12 | 0/11 | 17/33 | 3/13 | 0 / 0 |
| Development test | Base | Raw and validated | 0/2 | 0/2 | 0/12 | 0/12 | 0/24 | 0/14 | 12 / 0 |
| Development test | Epoch 3 | Raw and validated | 0/2 | 0/2 | 0/12 | 0/12 | 0/24 | 0/14 | 12 / 0 |

The adapter improved subject codes and component marks on validation. Both models missed 6/12 identity fields and 10/13 totals there. The validator removed all validation subject codes. Neither model matched a full reviewed record in any native split.

## Reproduce the matched native comparison

With the checkpoint and Python environment from the setup above, start by running validation for the base and each saved epoch. After selection, run the base and selected adapter on the development-test and training manifests. These commands reproduce the original free-decoding experiment and use fresh output filenames.

```bash
umask 077
export HF_HUB_OFFLINE=1
eval_native() {
  local split=$1 run=$2
  shift 2
  local labels="training/data/reviewed_${split}.jsonl"
  local output="results/finetuning/native-rerun-${run}-${split}.raw.private.jsonl"
  "$FT_PY" -m training.score_marksheets infer --backend transformers --unconstrained-json \
    --model "$GEMMA_MODEL" --labels "$labels" --predictions "$output" "$@"
  "$FT_PY" -m training.score_marksheets score \
    --labels "$labels" --predictions "$output"
}
eval_native validation base
for epoch in 1 2 3; do
  eval_native validation "epoch-$epoch" \
    --adapter "training/data/gemma-adapters/epoch-$epoch"
done
for split in development_test train; do
  eval_native "$split" base
  eval_native "$split" selected --adapter training/data/gemma-adapters/epoch-3
done
```

## Schema-constrained native evaluation

The native Transformers decoder now uses XGrammar 0.2.9 to constrain sampled tokens to the existing marksheet JSON schema. Base and epoch 3 share the same constraint. The checkpoint, adapter, image preprocessing, prompt, token budget, greedy decoding parameters and scoring logic are unchanged from the original native comparison. Each image starts a fresh grammar matcher. The previous free-decoding results remain reproducible with `--unconstrained-json`. See the [XGrammar Transformers integration guide](https://xgrammar.mlc.ai/docs/latest/start/quick_start.html).

This is a new development evaluation with the previously selected epoch 3. The two development-test scans had already been used, so final independent holdout accuracy is still unmeasured.

Both models generated and parsed all ten broader reviewed records. Every constrained response on these records matched the JSON schema. Field accuracy sums correct individual reviewed fields across the split, counting each field once. Aggregate groups and diagnostic breakdowns are excluded from this denominator.

| Split | Model | Output | All reviewed fields | Exact records | Identity | Subject codes | Component marks | Totals | Rows missing / extra |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Train | Base | Raw | 163/307 (53.1%) | 0/6 | 15/38 | 6/22 | 42/77 | 13/39 | 6 / 17 |
| Train | Base | Validated | 150/307 (48.9%) | 0/6 | 14/38 | 0/22 | 33/77 | 15/39 | 5 / 8 |
| Train | Epoch 3 | Raw | 185/307 (60.3%) | 0/6 | 16/38 | 6/22 | 51/77 | 18/39 | 4 / 10 |
| Train | Epoch 3 | Validated | 154/307 (50.2%) | 0/6 | 16/38 | 0/22 | 34/77 | 18/39 | 4 / 6 |
| Validation | Base | Raw | 66/113 (58.4%) | 0/2 | 6/12 | 4/11 | 20/33 | 3/13 | 0 / 0 |
| Validation | Base | Validated | 58/113 (51.3%) | 0/2 | 6/12 | 0/11 | 16/33 | 3/13 | 0 / 0 |
| Validation | Epoch 3 | Raw | 68/113 (60.2%) | 0/2 | 7/12 | 10/11 | 22/33 | 0/13 | 0 / 0 |
| Validation | Epoch 3 | Validated | 48/113 (42.5%) | 0/2 | 7/12 | 0/11 | 13/33 | 3/13 | 2 / 2 |
| Development test | Base | Raw | 70/109 (64.2%) | 0/2 | 6/12 | 6/12 | 10/24 | 5/14 | 0 / 4 |
| Development test | Base | Validated | 58/109 (53.2%) | 0/2 | 6/12 | 0/12 | 10/24 | 5/14 | 0 / 0 |
| Development test | Epoch 3 | Raw | 64/109 (58.7%) | 0/2 | 6/12 | 7/12 | 8/24 | 4/14 | 0 / 3 |
| Development test | Epoch 3 | Validated | 51/109 (46.8%) | 0/2 | 6/12 | 0/12 | 8/24 | 2/14 | 0 / 0 |

Raw development-test field accuracy declined by 5.5 percentage points after fine-tuning. The selected adapter read one additional subject code correctly and made more errors in component marks and totals. Printed numeric subject totals were 3/12 for the base and 2/12 for the adapter. Extra rows and incorrect identity fields also prevented exact-record matches. The legacy validator removed subject codes, altered marks and decreased overall field accuracy for both models on this split.

The five totals-only regression sheets also produced schema-valid JSON for both models. Only the 28 reviewed printed totals are scored in this partition.

| Model | Output | Printed subject totals | Missing reviewed rows | Unmatched predicted rows |
| --- | --- | ---: | ---: | ---: |
| Base | Raw | 8/28 (28.6%) | 0 | 2 |
| Base | Validated | 9/28 (32.1%) | 2 | 1 |
| Epoch 3 | Raw | 12/28 (42.9%) | 0 | 4 |
| Epoch 3 | Validated | 10/28 (35.7%) | 2 | 5 |

All 30 predictions were verified against the shared schema and all eight aggregate score reports were recomputed from the private raw outputs. All 18 marksheet tests passed using the pinned fine-tuning environment.

To reproduce, install the updated `training/requirements-finetuning.txt`, then execute the native setup above and use fresh output files. The default native inference command enables the JSON constraint.

```bash
umask 077
export HF_HUB_OFFLINE=1
for split in development_test validation train totals_regression; do
  for run in base selected; do
    adapter=()
    if [[ "$run" == selected ]]; then
      adapter=(--adapter training/data/gemma-adapters/epoch-3)
    fi
    labels="training/data/reviewed_${split}.jsonl"
    output="results/finetuning/constrained-rerun-${run}-${split}.raw.private.jsonl"
    "$FT_PY" -m training.score_marksheets infer --backend transformers \
      --model "$GEMMA_MODEL" --labels "$labels" --predictions "$output" "${adapter[@]}"
    "$FT_PY" -m training.score_marksheets score \
      --labels "$labels" --predictions "$output"
  done
done
```
