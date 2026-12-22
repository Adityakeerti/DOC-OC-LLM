# Indian-board marksheet comparison

The local [per-sheet comparison](dataset/groundtruth.md) links to each original scan, displays the extracted JSON and warnings, and shows the reviewed reference beside it when one is available. It covers the existing `dataset/`, `MainDataset/`, and `TestSamples/` structure. Exact file copies reuse the same extraction. References cover reviewed fields only. A prediction for an unreviewed scan stays separate from ground truth.

The local comparison, source scans, reference JSON and model payloads contain student information. The comparison is Git-ignored, built with owner-only file permissions, and is available in the workspace that has the original scans. This tracked document describes how to reproduce it without publishing student records.

## Rebuild locally

Run from the repository root with the local model server already running. [Branch setup and verification](new_changes.md).

```bash
python benchmarks/capture_extractions.py \
  --collection dataset --collection MainDataset --collection TestSamples \
  --output /private/marksheet-captures --workers 3
python benchmarks/groundtruth_report.py \
  --collection dataset --collection MainDataset --collection TestSamples \
  --cache /private/marksheet-captures --output dataset/groundtruth.md
```

Photographs are embedded using links to the existing files. PDFs remain clickable source links. A missing or failed prediction is displayed explicitly. The capture command skips an existing SHA-256 snapshot. Use a new cache directory for a fresh run. Use `--reuse /private/previous-captures` to reapply local OCR and validation to saved model readings.

The additional random review used seed `75269` and selected one previously unreviewed sheet from each represented board in the dataset manifest, excluding recorded exact duplicates. Only printed subject totals were manually labeled for these five sheets. These five examples helped diagnose OCR failures, so the final accuracy on them is a diagnostic result. A new holdout is needed for an independent production estimate.

## Failure causes fixed in this round

| Failure | What changed |
| --- | --- |
| Small text disappeared in the model-sized image | Keep a bounded higher-resolution copy for local OCR. Vision model inputs keep their existing size limit. |
| An OCR glyph error or an explicit blank component prevented a matching score | Allow narrowly defined digit-like glyphs in the score token only when exact printed number words agree. Accept blank markers in preceding score cells. |
| A subject inherited another row's OCR total | Match the most specific subject label. For example, a match for “Science” cannot consume “Social Science” if both subjects are on the sheet. |
| A copied grand total appeared in every subject | Re-read the marks table region when a subject has an implausibly high uncorroborated total, including a copied overall fraction. A replacement still requires matching digits and printed words on the same row. |
| A state-board marksheet had no number-word column | Require an observed numeric header layout, recognized subject rows, and exact arithmetic across printed cells. Crop and normalize the table without moving values between columns. |
| Extracted records were hard to audit | Build a private file-by-file Markdown report and keep predictions beside reviewed labels. |

The pipeline still requires review before unattended import. Findings on subject totals do not certify names, identity numbers, grades, or complete records.

## Measured results

| Reviewed target | Previous layout-first readings | Updated source checks |
| --- | ---: | ---: |
| Printed numeric totals on the ten established reference sheets | 44/51 (86.3%) | 51/51 (100%) |
| Printed numeric totals on five randomly selected Indian-board sheets | 16/28 (57.1%) | 28/28 (100%) |
| All compared subject total fields, including expected blanks | 60/84 (71.4%) | 79/84 (94.0%) |

The updated measurements used local Gemma readings and re-applied the final OCR and validation checks to saved readings. The numeric result covers 79 printed values across 15 sheets. It does not establish 100% overall marksheet accuracy. The five remaining subject-total-field errors are on a grade-only record, where grade points were read as marks or the subject row was missed. Candidate names, student identifiers, and other columns still require their own checks.

The local report includes successful predictions for all 97 existing file paths, representing 53 byte-distinct scans. Full-record accuracy was **0/10** on the ten sheets with established wider labels. On the five random sheets, every reviewed printed total matched, but only two sheets matched the reviewed subject row set exactly. The random references did not score identity fields. Production review remains required.
