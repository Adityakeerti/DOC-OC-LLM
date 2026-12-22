# DOC-OC marksheet accuracy branch handoff

This document covers the work on `codex/marksheet-accuracy` from the original base `75cb978` through the CBSE grade-only fix in `7f2424c`. The changes are on [the GitHub fix branch](https://github.com/Adityakeerti/DOC-OC-LLM/tree/codex/marksheet-accuracy). They were tested locally without merging into `main` or deploying to a hosted service.

## Read this first

- The goal is dependable unattended marksheet ingestion, with a requested accuracy target of roughly 99%. **That target remains unmet for complete records.** The latest replay matched **84/84 subject-total fields (100%)** across 15 reviewed sheets, including **79/79 printed numeric totals** and five expected blanks. **0/10 complete records** matched all reviewed fields on the sheets with wider labels.
- The default pipeline reads the header first, transcribes fixed-position cells left to right, compares that reading with a separate full-page read, and uses local OCR to corroborate selected totals. It retains review warnings whenever the readings conflict.
- `verification.automation_ready` is deliberately false on every extraction. Consumers must route results to review before import. HTTP 200 means the extraction completed. The `/submit` receipt records persistence of a submitted draft and its validation against the request schema.
- Real student scans, labels, generated JSONL, and the evaluation manifest are local and Git-ignored. Only synthetic sample scans are served by this branch. Earlier Git history and the original branch still contain student files. Treat old checkouts and artifacts as private.
- At handoff, the working tree also had a pre-existing local `README.md` edit. The feature commits and this handoff are separate from that edit.

## Current extraction path

1. **Input and rendering** · [pipeline/preprocess.py](pipeline/preprocess.py). Identify PDFs by file signature, validate upload and pixel limits, and render the selected page. The PDF response warns when it covers only one page of a multipage document. Photos get EXIF correction, transparent pixels are composited on white, and low-resolution inputs get a warning. Available PDF text can flag discrepancies in a candidate name or subject scores.
2. **Read the table header** · [pipeline/table.py](pipeline/table.py). The first model call reads printed header labels in visual order, with an optional row count. Recognized English and Hindi headings map to roles such as subject code, subject name, theory, practical, internal assessment, maximum, passing minimum, total, words, and grade. Unknown headings are flagged. An unusable layout leads to a flagged review read.
3. **Read the table cells** · [pipeline/table.py](pipeline/table.py). The next call uses the detected columns and returns a fixed-width array per row. Every missing cell stays null. Pydantic and the parser enforce row shape, slot count, category, and recognized column roles. Passing minimums stay out of awarded scores. Count disagreements and unalignable or truncated replies trigger review.
4. **Compare a full-page read** · [pipeline/extract.py](pipeline/extract.py), [pipeline/ocr_evidence.py](pipeline/ocr_evidence.py). The full-page response supplies the base result, including labeled identity and summary fields. The comparison uses uniquely matched subject names and flags disagreement on marks and rows. Positional disagreement alone never authorizes a numeric overwrite. The same configured model performs both vision reads, so their agreement does not independently verify a record.
5. **Corroborate against local OCR** · [pipeline/ocr_evidence.py](pipeline/ocr_evidence.py). Tesseract reads the prepared image, a bounded higher-resolution copy when available, and enlarged or cropped views as needed. A uniquely matched subject row can yield a corrected total when the printed digits and English words agree. Competing totals remain unresolved and get a warning. [pipeline/numeric_table.py](pipeline/numeric_table.py) also checks supported numeric-only state-board tables using visible headers and row arithmetic. A missing subject code can be filled when the aligned code and the local OCR agree. The exported row can carry `total_evidence`. The Docker image includes Tesseract and English data.
6. **Validate and present** · [pipeline/validate.py](pipeline/validate.py), [api/app.py](api/app.py), [app.py](app.py). Strict numeric parsing and Pydantic validation run after extraction. The resulting record and its review state reach the API, Gradio, and both web interfaces. React clears calculation and OCR evidence that becomes stale after edits. Both interfaces preserve the review flag in exports.

## Earlier branch changes

| Area | Changes |
| --- | --- |
| Scores and totals | Removed rules that moved a discrepancy into an arbitrary subject, swapped marks between subjects or columns, filled blanks, erased zero or equal component scores, or invented maxima. Keep printed aggregates separate from `calculated`. Include zero where the printed data supports it, respect stated best-five rules, distinguish optional rows, and withhold calculations when subject rows are duplicate, unnamed, ambiguous, or inconsistent. Flag repeated grand totals or repeated maxima in subject rows. |
| Validation and document fields | Distinguish theory, practical, internal assessment, subject codes, credits, terms, categories, assessment status, CGPA, enrollment numbers, unique IDs, and index numbers. Check score ranges, arithmetic, percentages, dates, and identifier formats. Keep exact absence markers. Restrict ICSE grouping to supported Class X cases with a printed parent row. Flag issuing board conflicts without guessing from school location. |
| Inference and diagnostics | Choose the backend explicitly. The HTTP path uses greedy decoding and a fixed seed. Reject empty, malformed, incomplete, or duplicate-key model responses, and preserve valid quoted text. Keep prompt and schema hashes and optional private input fingerprints in benchmark reports. Redact error details and stop automatically logging extraction payloads. |
| API and deployment | Bind throughput to bounded inference workers. Probe upstream readiness and bound upload and rendering work. Record a batch receipt only after atomic persistence. Run FastAPI on the configured container port, serve React on the same origin, and wait for an actual ready model child. Pin relevant packages, model downloads, and llama.cpp revision. Match container compiler and runtime distributions. |
| Frontends | Show actual elapsed times and warnings. Handle null statuses, missing units, and PDF previews. Clear stale exports and stale requests. Preserve reviewed edits and calculated-versus-printed distinctions. Remote data routing is explicit and visible. Browser bundles carry no privileged backend token. |
| Privacy | Allowlist the synthetic demo assets in FastAPI, Vite, and Docker. Remove real data, private benchmark material, and broken LFS sample pointers from the branch tip. Keep reports and receipts private. The branch changes preserve previous Git history. |
| Evaluation and training | Report field matches, raw and validated outputs, missing or surplus rows, and full record matches separately from completion. Preserve gold files, migrate the reviewed labels by fingerprint, and keep unprinted subject maxima null. Group records by known person and deduplicate scans before split export. Quarantine unreviewed targets. Remove leaked examples and unsupported accuracy claims. Add synthetic result-status controls. The experimental layer profiler reads local hidden states and reports angular distances in radians. |

## Run locally

Use Python 3.11 or later for the lightweight dependencies. From the repository root:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-http.txt

# In one shell. Set LLAMA_SERVER and MODELS here if the defaults differ.
bash start_server.sh gemma

# In another activated shell. The default HTTP model server listens on 8080.
VLM_BACKEND=http VLM_EXTRACTION_MODE=table python -m api.app
```

- The local launch script expects GGUF weights and a matching multimodal projector under `MODELS/Gemma-4-E2B/`. See [start_server.sh](start_server.sh) for exact names. Set `GPU_LAYERS=0` when running CPU-only.
- The default app port is 8000. FastAPI serves `/docs`, `/health`, `/samples`, and the built frontend. Build the React frontend with `npm ci && npm run build` from `frontend/`. Use `npm run dev` there for a development server that proxies to port 8000.
- Run `docker build -t dococ:local .` and `docker run --rm -p 127.0.0.1:7860:7860 dococ:local` for the container. The entrypoint starts its CPU model by default or uses an explicitly configured `VLM_API_URL`. See [entrypoint.sh](entrypoint.sh) for the model download and existing-model options.
- For standalone Gradio or Transformers, install [requirements.txt](requirements.txt), then run `python app.py`. `VLM_BACKEND=transformers` requires compatible local or authorized weights and CUDA. Hosted ZeroGPU execution was not verified in the latest run.
- Set `VLM_EXTRACTION_MODE=single` to reproduce the former one-pass reader. `VLM_OCR_EVIDENCE=0` disables local OCR in table mode. Table mode can issue three vision calls, so allow more processing time per document.
- See [docs/table-extraction.md](docs/table-extraction.md) for the review contract and [frontend/src/backend.ts](frontend/src/backend.ts) for remote frontend configuration.

## Verification and benchmarks

```bash
# General tests. These run without private scans or a model server.
python -m unittest discover -v

# Local regression replay only. Requires the original private corpus and
# its 37 stored response fixtures beneath training/data/.
python benchmarks/replay_corpus.py

# Rebuild an index for a private working set and run real inference.
python dataset/build_manifest.py /private/marksheets
python benchmarks/benchmark.py /private/marksheets --output /private/layout-live.json

# Optional offline comparison using saved JSONL responses.
python benchmarks/benchmark.py /private/marksheets --replay /private/stored-jsonl \
  --output /private/layout-replay.json
```

Use a new output filename for every benchmark run. Replays bypass model inference. Browser coverage lives in `frontend/tests/workspace.cjs` and `frontend/tests/deployment.cjs`. After a frontend build, run them with Playwright available to Node and a Chrome or Chromium executable. The workspace suite can run synthetic checks without the private fixtures. See [dataset/README.md](dataset/README.md) for label rules and grouped test splits.

The layout-first verification before the subsequent OCR work passed **74 Python tests**, browser tests with all 37 stored responses, and the local Docker build and smoke test using a real Gemma extraction of a synthetic sheet. The live GPU run processed all 37 sheets, and the saved fresh responses also passed the final upload API and review checks. All 37 live records carried warnings. The original corpus has 34 byte-distinct images. Only ten scans carry reviewed labels. No additional real student scans were downloaded.

| Reviewed measure | Previous GPU run | Layout-first GPU run |
| --- | ---: | ---: |
| Completed scans including unlabeled | 37/37 | 37/37 |
| Exact reviewed documents | 0/10 | 0/10 |
| Printed numeric subject totals | 34/51 (66.7%) | 44/51 (86.3%) |
| All expected subject total fields including blanks | 34/56 (60.7%) | 44/56 (78.6%) |
| Theory marks | 41/56 | 41/56 |
| Practical marks | 39/56 | 39/56 |
| Internal assessment | 12/22 | 12/22 |
| Subject codes | 0/45 | 3/45 |
| Candidate names | 6/10 | 6/10 |
| Roll numbers | 8/10 | 8/10 |
| Printed result status | 10/10 | 10/10 |

Twenty-five of the 51 reviewed printed totals had OCR corroboration. All 25 matched the reviewed value. That is the observed accuracy of this subset on the development corpus. The two GPU results came from separate live runs with the same local Gemma 4 E2B GGUF model. The new run used one inference slot at first and three for the rest. The corpus was used during development and does not establish performance on unseen scans. There are no reviewed real FAIL or COMPARTMENT cases. Synthetic tests cover how the validator handles those statuses.

## Earlier OCR and ground-truth work

The follow-up found that downscaling obscured digits, `XXX` in an earlier blank cell blocked OCR matching, and a shorter subject name could match inside a longer one. Higher-resolution OCR preserves small text. Narrow glyph corrections require the adjoining printed words to agree. Full subject labels take precedence. The parser re-reads the table region when a subject contains a suspicious page total, including a copied fraction. Supported Indian state-board numeric-only layouts can corroborate a total from recognized printed headings, subject rows, and exact row arithmetic.

[benchmarks/capture_extractions.py](benchmarks/capture_extractions.py) captures one private snapshot per SHA-256 file hash. [benchmarks/groundtruth_report.py](benchmarks/groundtruth_report.py) uses these snapshots to build **`dataset/groundtruth.md`**, with links to original scans, extracted JSON, warnings, and reviewed references where available. The generated file has owner-only permissions and is Git-ignored. It contains **97 source paths and 53 byte-distinct scans** across `dataset/`, `MainDataset/`, and `TestSamples/`. The [tracked ground-truth guide](groundtruth.md) gives the commands to rebuild it. Avoid publishing the generated report or student data.

| Latest reviewed measure | Before this follow-up | After source checks |
| --- | ---: | ---: |
| Printed numeric totals on the ten established reference sheets | 44/51 | 51/51 |
| Printed numeric totals on five randomly selected Indian-board sheets | 16/28 | 28/28 |
| All expected subject-total fields, including blanks | 60/84 (71.4%) | 79/84 (94.0%) |
| Full records on the ten sheets with wider labels | 0/10 | 0/10 |

The five random scans represent five boards. They were previously unreviewed and manually labeled for printed subject totals. They helped guide the fixes, which makes these diagnostic results. Only two of the five matched the entire reviewed subject row set because of extra rows. The remaining five subject-total-field mistakes came from one grade-only sheet, where some grade points appeared as marks and some rows were missed. This round passed **77 Python tests**, the original 37-sheet regression replay, and API replay of all 97 source paths with final extracted data.

## CBSE grade-only extraction and current accuracy

The private comparison showed five mismatches on one sheet. Two language rows failed to match their reviewed names and three other subjects had a grade point in the total field. In a fresh trace, the header reader returned an unusable layout, so the positional transcription never ran. The full-page reader put letter grades in component fields and numbers in the total field. Reconciliation retained that fallback with a warning.

[Table parsing](pipeline/table.py) now recognizes a separate `grade_point` column. [Reconciliation](pipeline/ocr_evidence.py) can recover rows from a complete grade-only layout. When the layout read fails on a two-year CBSE sheet, [local OCR](pipeline/grade_table.py) straightens the scholastic grid and reads the subject labels and Class X overall grade and GP columns separately. Recovery requires the printed headings and matching row counts. Mixed marks tables retain numeric totals, even when a mark equals the grade point. Validation and both review interfaces keep `grade`, `grade_point` and `total` separate.

| Reviewed measure | Before | After |
| --- | ---: | ---: |
| Printed numeric subject totals | 79/79 | 79/79 |
| Subject totals expected to be blank | 0/5 | 5/5 |
| All subject-total fields | 79/84 (94.0%) | 84/84 (100%) |
| Exact records on sheets with wider labels | 0/10 | 0/10 |

The replay reapplied local OCR and validation to saved predictions on 15 distinct reviewed scans. Five sheets have only subject-total references. A separate fresh model run on the affected scan recovered all five academic names, codes, grades and grade points with `total: null`. The corpus guided development, so these results do not estimate accuracy on unseen sheets. Manual review remains required.

All 81 Python tests passed, including four [synthetic regression tests](tests/test_table_pipeline.py). The 37-image replay and frontend build also passed. The original scan, labels and generated report remain private.

## Priorities for the next agent

1. **Test additional grade layouts and surplus rows.** Check other formats and identify co-scholastic or section rows without dropping real electives.
2. **Ground names, IDs, and subject codes.** Use independently read label/value pairs and keep leading zeros. Names and roll numbers stayed at 6/10 and 8/10. Subject-code coverage is still the weakest score.
3. **Build a holdout set.** Use authorized, independently reviewed scans covering more boards, layouts, image quality levels, and genuine FAIL and COMPARTMENT cases. Keep each student and duplicate scan in a single split. Compare proposed changes on the same inputs and record coverage, errors, and exact record match separately.
4. **Keep unattended import gated.** Review the original scan before approving a draft. Any future change to `automation_ready` needs evidence for every field consumed downstream and a measured false-accept rate on a holdout set.

To undo a specific pushed change, use `git revert <commit>` on the fix branch. For dependent changes, start with the latest one. Confirm the diff before reverting privacy or data-handling commits because those commits removed real files from the branch tip. Run the relevant tests and document the outcome with the revert.

## Complete branch commit index

The following record is chronological through `7f2424c`.

| Commit | Change |
| --- | --- |
| [`c5fc896`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/c5fc8967be50cc6735a992efd9c87c42049d7768) | fix(P01): restrict samples to synthetic records and keep student files local |
| [`181e85c`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/181e85c12820ec76748ec6200150cc21244d4996) | fix(privacy): keep automatic extractions out of logs and redact errors (P03) |
| [`0977643`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/09776430c2f59e626aa5c455e5ff364ee780c0b6) | fix(A02): show extraction warnings and flag arithmetic conflicts without certification |
| [`afa03ed`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/afa03ed1a3345bf1d1eb9cf34ed6771f400e0bc3) | fix(E07): resolve the FastAPI application and pipeline in script entry points |
| [`2993f18`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/2993f184b7080471025a9c0c1d410f549905bc29) | fix(M01): use greedy decoding and a fixed local seed |
| [`dcec373`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/dcec373184f662bbc99fbdce7f035aad96c036e1) | fix(E02): remove identifying test answers and label examples from the production prompt |
| [`516d861`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/516d861ae94b7b59050c227e4a0921dcb8ab69ae) | fix(A29): represent separate IDs, IA, subject categories, credits, terms and CGPA |
| [`03d00e1`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/03d00e15454b45247752b7cfcef78822f886e89b) | fix(A30): follow printed column headings, optional rows and historical board layouts |
| [`cf6a3fa`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/cf6a3fa6a57aac5cf6b1c78b70992322f82d0ef0) | fix(api): validate batches and issue receipts only for complete saves (R03) |
| [`342ca1f`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/342ca1f9003339c313b0e9d180321f06ba06a4d7) | fix(api): offload inference to a bounded worker and probe backend readiness (R01) |
| [`3b1973b`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/3b1973bf495465f408f13ecaadc9bd27fb1e97bd) | fix(A04): export the reviewed draft, validate numeric edits and invalidate stale summaries |
| [`d6d3df4`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/d6d3df47ac096db751ea57143c91cfacaaf779b5) | fix(U02): leave unknown result status blank without rendering nested objects |
| [`555f84b`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/555f84b93bdaccc5a7fa6807ee8bbca13a5e9d13) | fix(E01): score raw and validated fields separately from benchmark completion |
| [`103a3af`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/103a3afc523f1df6ebdac34d491d6c338fd95b83) | fix(E08): preserve labels and publish complete, collision-safe evaluation artifacts |
| [`f183b50`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/f183b501afa1ef3d1c37f526a2e7e7330984f53a) | fix(A01): never assign a grand-total discrepancy to an arbitrary subject |
| [`05312e6`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/05312e6214b4ddb27698d544a5d9b60880508df3) | fix(A03): normalize only explicit result phrases and respect negative outcomes |
| [`6630127`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/66301272fc313b047404d1178e0921492be0209b) | fix(A05): include explicit zero scores in the denominator |
| [`ecad940`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/ecad94016900770b3ea1bec428c940d53c781556) | fix(A07): preserve printed overall values when the subject list is incomplete |
| [`cdd00a2`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/cdd00a2232dbb981d693b9a22833c11d067b0753) | fix(A08): report any disagreement with printed totals and maxima |
| [`56cd09b`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/56cd09bab78508e6e7a185784759662372b33821) | fix(A09): reject impossible percentages and flag discrepancies without rewriting printed scores |
| [`988d7e2`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/988d7e24a2eae61be47feb24847dddc14d4104da) | fix(A10): separate derived calculations from printed result fields |
| [`3561624`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/35616242b4d1c46de0cbe7de1730684eecaf2d06) | fix(api): bound uploads and rendering and classify malformed responses (R02) |
| [`4151d95`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/4151d95d7ec0790df5eeea9d1e099d1f38b2dbb7) | fix(U01): render source quantities and dates without invented units or maxima |
| [`d8fbc6f`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/d8fbc6f7d6c386676247ca9933ae5e65ff317f14) | fix(U03): preview original PDFs when raster output is unavailable and revoke blob URLs |
| [`6f61e6a`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/6f61e6a45190c21b7f7a2a9ac46f41317a221b41) | fix(E03): migrate fingerprinted legacy gold labels to printed-field semantics |
| [`3e3b393`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/3e3b393f20bff79ca745d4218fac9d3b1329c8af) | fix(E04): keep unreviewed documents out of training and evaluation targets |
| [`ffce98f`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/ffce98f8644a5dc636bf76cd4f328adc0b91a8e0) | fix(E05): isolate known student groups and deduplicate images before split export |
| [`fa68a18`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/fa68a188edae1a772f9fed7fd7df98a90bcc6418) | fix(E06): expose untested outcomes and add synthetic failure and compartment controls |
| [`b8aae3b`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/b8aae3bc471ed24241e69573123642e61fe9a5a9) | fix(input): detect PDF bytes, select and disclose pages, preserve transparency (A32) |
| [`3efe470`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/3efe470d5622288215321ac8905eb54a842a510d) | fix(input): flag low resolution and cross-check unambiguous PDF evidence locally (A31) |
| [`7ea5f78`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/7ea5f78cf8d9fe30a28e8cc7bb6bcb3114b93416) | fix(U04): show measured timings and real processing state without simulated verification |
| [`6a49370`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/6a493701d3f28d531653f6aad0c5ecdeb2cb4c22) | fix(U05): isolate legacy requests and clear old exports on new uploads |
| [`538e568`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/538e5684cbab1adf282a07cea3ba1ec4ae826288) | fix(deploy): run FastAPI on the configured port with a same-origin frontend (R04) |
| [`24a3e96`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/24a3e96a1e7ea378587099f0cf8f616e1659bf47) | fix(A06): respect printed best-five rules and separate optional scores |
| [`d4932b2`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/d4932b2c209b5aed8c40c1c23592499fe9c2461c) | fix(A11): keep both original components and the maximum on an overflow |
| [`5d4b781`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/5d4b7810e6b8c3e65ea63e216c698dd1eb765995) | fix(A12): reject calculations based on out-of-range marks |
| [`c00bc53`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/c00bc539f58cf1b43e865dd42bcd71e823ad8aec) | fix(A13): preserve equal and zero-valued components |
| [`4d5d796`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/4d5d7966c8e35c47ee6fd9c67fa946c049bbf52f) | fix(A15): remove score-based column and subject-code guesses |
| [`b472b77`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/b472b77f798d030c59561a6f80649d55bc89ccaf) | fix(A14): flag even one-mark conflicts and check separate internal assessment |
| [`81db467`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/81db467a99d23f84fd362f8a66aebcbbbf9d2664) | fix(A16): preserve full scores on split-component state board sheets |
| [`cf6300e`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/cf6300eecdf32e8662f909dd60e4500986100355) | fix(A17): keep marks and grades attached to their own subject and columns |
| [`483cfd9`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/483cfd93b38d2e3c3595ab258edae8654ca9f5a0) | fix(A18): leave missing and nonstandard printed marks as read |
| [`f155034`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/f1550348d6afb3cf0c58091d404551df42a96b48) | fix(A19): retain valid electives and withhold aggregates for duplicate or unnamed rows |
| [`1627dd1`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/1627dd1e224b3f82e3d1e3b084de51b7b3d54d7b) | fix(A20): remove Karnataka location override and fixed 625 denominator |
| [`9082370`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/908237037916ecd95079629a90a05f7ec661c3ac) | fix(A21): check state-board conflicts independently without assigning a board |
| [`88e2b45`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/88e2b45932589ec516a88d2908cada74c67c7e17) | fix(A22): scope ICSE grouping to identified Class X sheets |
| [`5c12f78`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/5c12f787ba7ce6d8247c63a7b5f5e1ce6ed1aa8b) | fix(A23): withhold guessed parent marks and require a printed parent before pruning |
| [`27ca4d0`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/27ca4d08b49f3e6b50c2c781ab77ec0d000b97bb) | fix(A24): preserve CISCE field distinctions and flag conflicting marks in words |
| [`c97e8b5`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/c97e8b50b6743ec12975735b305567fcff5e6fdb) | fix(deploy): bound model startup and require a live ready child (R05) |
| [`8c6e30f`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/8c6e30f48d93fc19eb6e3e481f51a6db593015c5) | fix(U06): align nested API examples and review fields with marksheet schema |
| [`1005e68`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/1005e68a28c72066680e33e636dc7a4155dbf462) | E09 Index board and class by verified scan content and report actual counts |
| [`46ed7d3`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/46ed7d3398441d2276adaffd5b5685d9b3750922) | E10 Measure local multimodal hidden states in radians without pruning claims |
| [`5f65548`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/5f65548d38c8563683e2e41b3b374236bf576b27) | fix(A25): parse scores strictly and preserve explicit denominators and absence |
| [`e152b56`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/e152b56e60c391a14e6bddc68b939d7240ab92b1) | fix(A26): validate dates, issuer-specific identifiers and contradictory grades |
| [`522b5b4`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/522b5b469f26a27d90033bc325ee70875f450608) | E02 Reject prompt leakage and pair synthetic examples with a held-out baseline |
| [`39816c3`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/39816c339a301d37bef90b524eba32c286a2a0d9) | fix(A27): parse one JSON object without rewriting quoted text |
| [`86a6289`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/86a62899e61d90b1b9aeb58aee59074b113040b3) | fix(A28): reject empty responses and flag missing identity and unknown fields |
| [`c3db031`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/c3db031055f60f6fe6d5fe5a0505074afdeb40d0) | fix(deploy): pin runtime versions and require explicit local model selection (R06) |
| [`a5ebd11`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/a5ebd11e2e2c5e74fe39dd3331b8932042c99641) | fix(samples): retire Git LFS placeholders and require readable PNG demos (R07) |
| [`bff1ca7`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/bff1ca7c44d0eabaf3a73fb267bdd72b82cc4e7e) | fix(M02): select one inference backend and keep the output budget consistent |
| [`33e63dd`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/33e63ddccd893a63de7d4a66d367aa72be235472) | fix(M03): reject incomplete model replies and stop masking model initialization errors |
| [`59a0241`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/59a0241926188460ec86c6a7f4bbc0d0f436c08d) | fix(P02): disclose upload destinations and require explicit public Space configuration |
| [`57c1957`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/57c1957c992406ee1dc1388888bf4334cfbf731e) | fix(M04): attach reproducible and private benchmark metadata |
| [`6b8454f`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/6b8454f06153e3314124ae28084ed1ea3bd4960b) | fix(E01): separate historical completion from field matches in both user interfaces |
| [`ca1d2bc`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/ca1d2bc998228cc2c7930312ee4a8197cc9c7cbc) | P01 Remove student examples and unsupported accuracy and pruning claims from project notes |
| [`6d9e951`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/6d9e951957b07a110fd5b5dd29c1fed1359f2844) | docs(E01): replace unsupported accuracy claims with evaluation instructions |
| [`2d4e813`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/2d4e81387882e3b809bf51c4f4cd32cc7483bb3b) | fix(accuracy): read complete English number words in the score column |
| [`0ddef97`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/0ddef979e1d4b4d0c00f137c05ba95860e403aed) | fix(accuracy): flag subject columns that repeat a grand total or maximum |
| [`789e085`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/789e0857bca39c383ff10829fe34077aee39afcc) | fix(E09): keep the regenerated local dataset manifest private |
| [`480197d`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/480197dfffc89cbb059f6198caa7e216fdd75fca) | E03 Keep only explicit per-subject maxima in migrated reference labels |
| [`1bec4bb`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/1bec4bb7b1b3a94e07991261255997830a52b97b) | fix(accuracy): detect repeated grand totals when the overall row is missing |
| [`23facc8`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/23facc8bf4837c3b44d43c320993eca051b8d1de) | fix(deploy): use HTTPS package mirrors and match compiler and runtime distributions |
| [`8af8797`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/8af8797eb1cac39c13528b49fc4b660380cbcb3c) | fix(P01): publish only allowlisted sample files in Vite and Docker builds |
| [`b1b4325`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/b1b432556cd057cd8325f0e66d7e5cfd19e60956) | docs(E01): describe current verification and deployment docs in their index |
| [`a0dd75f`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/a0dd75f1d8521e9fa080a1996aecb762d7cad477) | Read marksheet layouts before transcribing positional cells |
| [`b8ae7bf`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/b8ae7bf10dc29ec9356437b55261d6f33f45bd97) | Corroborate printed totals on an enlarged OCR view |
| [`54bb9d9`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/54bb9d9bd65b6e3554fa1eea42278070f9383574) | Keep a flagged review read when positional output is truncated |
| [`08389e0`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/08389e070c9b41f03f3db945b7f53822a29e379e) | Invalidate OCR evidence after a manual score edit |
| [`56fe505`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/56fe5058d585a8d6298ec1b0c7249af170b3e514) | Preserve review status in legacy JSON exports |
| [`80e43f3`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/80e43f3c1fe7fc09959119fa926395ae57ceddd8) | Document marksheet accuracy branch for agent handoff |
| [`e5373ab`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/e5373abd09fd49ec46d9974e2450a2065c500c77) | Corroborate Indian board score columns and add private ground-truth reports |
| [`5133c56`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/5133c561cb9f18bab46e31ca24f954643abe0a79) | Record corpus coverage and distinguish score accuracy from full records |
| [`50940da`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/50940daab0f66af0ff1445e8176699841be3efbe) | Update agent handoff with source evidence and ground-truth verification |
| [`7f2424c`](https://github.com/Adityakeerti/DOC-OC-LLM/commit/7f2424c6f6dadf10be0ab74c14ee796083b91df9) | Separate CBSE grade points from marks and recover grade-only academic rows |
