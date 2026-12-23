# Reviewed marksheets for fine-tuning and evaluation

This package updates the dataset for the original image-to-VLM pipeline. It contains an anonymous coverage index in `finetuning_coverage.jsonl`. The real image paths, names, IDs, scores, and reference values are held in the local `finetuning_reviewed.private.jsonl` and the existing private scan folders. The coverage index is public metadata. It has no student values or mapping back to a source file.

The local index contains ten scans with broader human-reviewed labels and five additional scans reviewed only for printed subject totals. The latter cover five Indian boards. Together the records have 79 reviewed printed numeric totals. The ten older labels use the updated convention for printed fields, including null totals on the grade-only sheet. The five partial labels belong in field-level evaluation unless a trainer explicitly masks unannotated fields.

## Use in the original pipeline

Read the private index from the repository root. Each row has a source image path, a label scope, and an `expected` object. Use these verified targets instead of the old generated targets in `training/data/`. The original preparation script can create model-generated labels for unreviewed scans. Avoid using that behavior to populate a supervised split. Preserve the distinction between a reviewed null field and an unreviewed field.

These 15 sheets were used in development. They can establish the baseline and serve as regression checks. They are ineligible for the final independent holdout. Keep any future final holdout out of training, validation, development testing, prompt examples, and tuning decisions. Group by student and duplicate or transformed copies before assigning splits.

Raw scans, labels, generated JSONL, and student-information reports stay local. Commit only dataset documentation, non-identifying coverage, and aggregate test results.
