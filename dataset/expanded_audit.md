# Expanded local training inventory

The existing reviewed corpus was audited again for the capacity experiments. All 102 physical paths, including five auxiliary copies, correspond to 97 collection files and 53 byte-distinct scans. Fifteen scans have reviewed reference fields. The other 38 distinct scans were assessed for a verifiable relation to those references and for visible embedded PDF text.

## Verified expansion

The original conversion recipe for the 18 distinct MainDataset PDF/JPEG pairs renders the first page at 2× scaling and saves RGB JPEG at quality 95. Re-executing that recipe reproduced all 18 JPEG files byte for byte. Four of those PDF originals correspond to reviewed training JPEGs. Their labels can be reused for the alternate render of the same printed page, with their existing student group and training partition retained. The original validation and development-test files remain fixed, and the five totals-only references remain outside training.

| Partition | Original reviewed records | Additional verified render inputs | Total inputs |
| --- | ---: | ---: | ---: |
| Train | 6 | 4 | 10 |
| Validation | 2 | 0 | 2 |
| Development test | 2 | 0 | 2 |
| Totals-only regression | 5 | 0 | 5 |

The training expansion still has six distinct reviewed documents from four students. This adds input variation, with no additional independently verified student records.

## Remaining candidates

Five unreviewed hashes are linked to existing evaluation groups and remain excluded from optimization. The remaining 29 hashes form 18 candidate-only possible transform groups, each with a private representative input and review checklist. Nineteen distinct files are PDFs; four contain embedded text and three of those four already belong to reviewed groups. The candidate-only text-bearing PDF has 168 invisible text traces (PDF text rendering mode 3) and no visible text traces. Its embedded layer alone cannot verify printed values. There is no separate human-reviewed evidence for the candidate-only groups.

The review queue requests local manual comparison of the representative image against the draft transcription, verification of student identity and other versions, a reviewed-field scope, and assignment to a single student-level split before promotion. Candidate inference input is separate and contains no expected labels; any generated drafts require human review. Review is still required to expand the number of unique labeled students and documents.

The local GGUF VLM generated parseable draft JSON for all 18 representatives. The private drafts are stored in `results/finetuning/expanded-candidate-drafts.raw.private.jsonl`, linked to the queue by candidate ID. They remain unverified, with no supervised labels added from those predictions.

## Reproduction

Run from the checkout root with the existing Pillow and PyMuPDF environment.

```bash
.venv/bin/python -m training.audit_marksheet_dataset --write
.venv/bin/python -m training.expand_marksheet_dataset --write
.venv/bin/python -m unittest discover -s tests -p 'test_marksheet_expansion.py' -v
```

The expansion script verifies the inventory hashes against the current scan collection before writing private files. The ignored `training/data/expanded_train.jsonl` and `expanded_{validation,development_test,totals_regression}.jsonl` manifests share the existing trainer and scorer input contract. The ignored `training/data/expanded_candidate_review.private.jsonl` contains the detailed candidate inventory and approval checklist. The ignored `training/data/expanded_candidate_inputs.private.jsonl` contains the 18 inference-only representatives, identifiers and group membership links.

All files and annotations remain in the development corpus. Independent holdout accuracy remains unmeasured.
