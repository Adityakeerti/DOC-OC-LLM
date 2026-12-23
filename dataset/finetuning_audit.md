# Gemma marksheet development dataset audit

Run from the checkout root using the Pillow and PyMuPDF dependencies in `requirements.txt`.

```sh
.venv/bin/python -m training.audit_marksheet_dataset --write
.venv/bin/python -m unittest discover -s tests -p 'test_marksheet_dataset.py' -v
```

The audit reports aggregate counts. The flag writes the per-file hashes, paths, and possible transform links to the ignored `training/data/scan_inventory.private.jsonl`. It also writes ignored reference manifests named `reviewed_train.jsonl`, `reviewed_validation.jsonl`, `reviewed_development_test.jsonl`, and `reviewed_totals_regression.jsonl` in the same directory. The command copies approved reference fields verbatim. An explicit JSON null is a reviewed blank. A missing field has no reference value.

## Inventory

| Local source | Collection media paths |
| --- | ---: |
| `dataset/` | 41 |
| `MainDataset/` | 52 |
| `TestSamples/` | 4 |
| Total | 97 |

The recursive scan also includes five exact copies in the local `dataset/random_review/` folder. Across all 102 physical paths there are 53 byte-distinct scans and 28 SHA-256 groups with multiple paths. All 53 representatives decoded. Fifteen hashes have reviewed references and 38 hashes are unreviewed labeling candidates. Additional scan versions can share a candidate group.

The audit links 18 PDF and JPEG pairs using the local first-page converter's input and output names. A grayscale whole-page comparison, after orientation correction and modest margin trimming, yields 21 possible links including those 18 render pairs. Those links form 19 connected groups with more than one byte-distinct scan. Nine unreviewed hashes link to reviewed scans. The remaining 29 unreviewed hashes form 18 candidate-only scan groups. Each connected group contains at most one reviewed scan. This check can flag re-encoded or similarly framed scans. Arbitrary crops, changed backgrounds, and additional records of the same student require local human review before another example can enter an active split.

## Labels and partitions

| Partition | Scans | Known student groups |
| --- | ---: | ---: |
| Train | 6 | 4 |
| Validation | 2 | 1 |
| Development test | 2 | 1 |
| Totals-only regression | 5 | Identity outside reviewed scope |

The supplied handoff contains 84 reviewed subject rows, including 79 printed numeric totals. The six known student groups come from normalized names and board-scoped identifiers in the human-reviewed labels. Four groups contain paired examination records. Every group was assigned as a unit before training or model selection. The training partition includes the grade-only sheet with blank numeric totals. It also includes string subject codes with leading zeros and records with separate practical and internal assessment columns.

The five partial records contribute subject identities for matching and printed totals for field scoring. Their other fields have no review coverage. The totals-only regression manifest is outside optimization and model selection. The remaining scans stay in the candidate inventory. Candidates need direct scan review for scope, transcription, student identity, and cropped or rerendered copies before promotion. No candidate labels were added during this audit.

All collection media were previously available during development. An independent Indian-board holdout was unavailable. Final holdout size is zero and final accuracy is unmeasured.
