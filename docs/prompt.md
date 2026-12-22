# DOC-OC v6 prompt evaluation guide

The local pipeline prepares the page in `pipeline/preprocess.py`, assembles model instructions and the output schema in `pipeline/extract.py`, and validates fields in `pipeline/validate.py`. The model can confuse candidates with parents, omit identifiers, or misalign marks when neighboring cells are empty.

## Check for answer leakage

Real candidate or parent names, roll numbers, schools and other identifying values should stay out of examples, source code and public test fixtures. The original few-shot experiment included the answer it tested. Its success on one scan does not show that the model learned the layout.

Keep scans, labels and generated responses in private working directories. Follow the [dataset instructions](../dataset/README.md) to verify annotations and group duplicate scans and people before evaluation.

Run these checks from the project root with the project environment active.

```bash
python -m unittest discover -s tests
python training/test_few_shot.py /private/marksheets
```

The second command checks reviewed identities against the prompt and schema without contacting a model. It can miss aliases, partial names and identities on unreviewed scans. Inspect the examples manually too.

## Compare the prompts

First verify the configured backend and confirm that it may process these documents. The live command sends each reviewed test image twice, once with the baseline prompt and once with fictional examples.

```bash
python training/test_few_shot.py /private/marksheets --live
```

Use identical model weights, generation settings and image preprocessing. Report how many reviewed images were available and how many failed. Compare candidate, parent and identifier fields separately. Include raw and validated results so postprocessing effects are visible.

Do not tune against the final test set. For repeated prompt development, use a separate validation set and reserve fresh, independently reviewed examples for the final comparison.

## Broader evaluation

```bash
python benchmarks/benchmark.py /private/marksheets --split test
```

Inspect missing and extra rows, untested result statuses and exact-document counts. Missing reference annotations limit what can be measured. A replay of stored targets exercises validation without measuring extraction.

For future LoRA work, train only after collecting enough independently reviewed training examples. Keep checkpoints and drafts derived from real student records private.
