# Local marksheet dataset

Keep scans, annotations, manifests and generated JSONL files private. Use only documents you have permission to process. Store images in one directory, with independently reviewed JSON files in its `ground_truth/` subdirectory. A scan called `example.jpg` can use `example.json` or `example.jpg.json`. Use the latter when multiple images share a stem.

## Index and split

Run from the project root with a working copy of your local dataset.

```bash
python dataset/build_manifest.py /private/marksheets
python training/prepare_dataset.py --dataset /private/marksheets --output /private/run1
```

The indexer verifies images and atomically replaces the local manifest on success. It leaves labels untouched. Original scans have board and class metadata keyed by content. New scans default to an unknown board and class. After indexing, review the manifest's `board`, `class` and `split` fields. Add an opaque `person_group` shared across scans of the same person when labels lack enough identifiers. Keep the generated fingerprints intact.

The original local collection has 37 files. Reading the headers gives 18 CBSE, 10 CISCE, 6 UBSE, 2 BSEH and 1 UPMSP. Three repeat copies leave 34 byte-distinct images. Check the generated `board_counts`, `unique_images` and `split_counts` for your own data. Split and board counts include duplicate files.

Grouping uses identical bytes, reviewed unique IDs, name with a matching parent or date of birth, and manual person groups. Test takes precedence over validation and then training. Verify groups manually before training. Crops, aliases and missing identifiers can evade these checks. The export excludes duplicates and unlabeled examples from supervised splits, listing them in `needs_review.jsonl`. An empty training split requires more independent annotations.

## Labels and evaluation

Use the pipeline schema. Preserve leading zeros in identifiers and subject codes. Use null for missing printed values, including unprinted grand totals, percentages and theory components. Keep CISCE unique IDs and index numbers distinct. Mark explicit additional subjects with `category` set to `additional`. Keep separate internal assessment and practical columns distinct. Store grade-only results and CGPA as printed.

The loader migrates ten fingerprinted legacy annotations in memory. Review these against the original scans before using them as a reference. To inspect a copy, choose a new directory.

```bash
python dataset/migrate_labels.py /private/marksheets/ground_truth /private/migrated
python benchmarks/benchmark.py /private/marksheets --replay /private/stored-jsonl
```

Replay exercises validation on stored responses. It cannot establish model accuracy. For live extraction, omit `--replay` only after checking that the configured endpoint is authorized for the data. Use `--split test` for grouped, deduplicated evaluation. Check reviewed counts, untested statuses, errors and warnings alongside field scores.
