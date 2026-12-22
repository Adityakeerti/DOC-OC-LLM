# Layout-first marksheet extraction

The default extraction mode reads the printed academic header before transcribing scores.

1. A vision request reads only the table headings in their physical left-to-right order. The pipeline maps recognised labels to fields, including Hindi headings, and rejects an ambiguous subject or score layout.
2. A second vision request reads each row left to right under that layout. Every row must have exactly one slot per column. Blank cells are null. The parser discards columns such as minimum passing marks and checks row counts when the layout read produced a count.
3. A full-page read provides an independent candidate for comparison. If the two reads disagree, the record requires review. When the layout is ambiguous, the full-page reading remains available for review.
4. Tesseract runs locally when installed and enabled. It reads the prepared image, retains extra image resolution for OCR when available, and can also re-read an enlarged or cropped table region. Conflicting readings between the two views require review. A score can be corrected only when the OCR finds a unique subject row with matching digits and English number words. Supported state-board numeric tables can also corroborate scores using observed headers and row arithmetic. A more specific subject label takes precedence when names overlap. An aligned subject code can be filled when the OCR corroborates the exact code next to that subject. Pydantic validates the final record and checks arithmetic and conflicting evidence.

## Configuration

- `VLM_EXTRACTION_MODE=table` uses the layout-first pipeline. `single` selects the former one-pass reader when comparing benchmarks or rolling back.
- Tesseract with the English language data is installed by the Docker image. For a local installation, add the Tesseract executable to `PATH`. Set `VLM_OCR_EVIDENCE=0` to disable it.
- Each vision request uses the configured backend and timeout. The layout-first mode can issue three vision requests and increases per-document latency.

## Automation

The API and Gradio return a `verification` object. A record with conflicts or other warnings has status `review_required`. A record with no detected warning remains `unverified`. `automation_ready` is false because the pipeline does not independently verify every field in a marksheet. `corroborated_subject_totals` counts rows corroborated by either matching OCR digits and words or the supported numeric-column check.

Use the original document to resolve warnings before approving an import. The benchmark distinguishes completed documents, field matches, missing or surplus subjects, and fully correct records. Use reviewed labels when reporting accuracy.
