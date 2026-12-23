# Gemma 4 marksheet evaluation

No independent, human-labeled holdout was available. The final holdout contains zero eligible sheets and final accuracy is **unmeasured**. The local collection was used in development. See the [dataset audit](../dataset/finetuning_audit.md) for the approved splits and candidate inventory.

## Local baseline

Gemma 4 E2B Instruct ran directly on the images using its Q4_0 GGUF and multimodal projector with the existing first-page, EXIF, and 1600-pixel preprocessing. The shared prompt asks for printed values and preserves identifiers as strings. The local server constrained the response to the JSON schema. All 15 requests produced parseable JSON objects, and all 15 passed through the existing validator. An independent rerun using the committed CLI reproduced the raw responses byte for byte.

Exact-record scoring requires every reviewed field to match and every reviewed subject row to have a one-to-one match, with no extra rows. The scorer preserves identifier digits and distinguishes an explicit null from an omitted key. It compares numeric marks by value and ignores case and whitespace differences in ordinary text. Totals include reviewed subject and grand totals, including explicit blanks. Counts below show correct over reviewed.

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
