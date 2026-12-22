# DOC-OC v6 — Master Plan

This document records a historical proposal. Some paths, model choices and implementation details changed. See [the engineering log](process.md) and [the local dataset guide](../dataset/README.md) for evaluation limits and private data handling.

## 1. Why v6 Exists (Lessons from v1–v5)

The original DOC-OC project used a six-step pipeline.

```
Image → preprocess.py (Canny contour crop, CLAHE)
      → detectLogo.py (YOLO → board ID)
      → facedetector.py (Haar cascade)
      → predict_table.py (fine-tuned TableTransformer)
      → ocr.py (Unstract LLMWhisperer PAID API)
      → extractor.py (board-specific regex parsers)
```

### What failed during testing:
| Problem | Evidence |
|---------|----------|
| **Contour crop amputates content** | Pink UP Board bg → Canny fires everywhere → crops to wrong region |
| **Color desaturation hurts VLM input** | Flattens contrast on colored certificates (Haryana green, UP pink) |
| **OCR API = paid + fragile** | `ocr.py` depends on Unstract `$0.01–0.05/page`; API key is a blocker |
| **Regex extractors are board-locked** | 3 separate functions in `extractor.py` for CBSE/ICSE/UK; any new board = rewrite code |
| **TableTransformer possibly overfit** | Fine-tuned on only CBSE/ICSE/UK layouts (resnet18 backbone, `num_queries=15`); untested on Haryana/UP/college marksheets |
| **Model weights are Git LFS stubs** | `models/logo.pt` (132 bytes), `model.safetensors` (134 bytes) — pointer files, not real weights |

### Core Architectural Decision:
> **Replace the entire OCR + regex extraction chain with a single VLM call.**
> The VLM *sees* the marksheet image directly and outputs structured JSON — no intermediate text files, no board-specific parsers.

---

## 2. Local Hardware & Model Arsenal

### GPU
- **NVIDIA GeForce RTX 4050 Laptop** — 6141 MiB VRAM, CUDA available

### Model candidates

The early design considered UI-TARS-7B-DPO and Gemma-4-E2B with local llama-server and matching multimodal projectors. The larger text-only checkpoint lacked a compatible vision adapter. Compare hardware requirements and field errors on the same pages before choosing a model.

## 3. Dataset and testing

The initial local collection has 37 files and 34 distinct images. Board and class are read from the document headers. Filenames can be misleading. Review annotations independently, identify exact copies and group people before splitting. Keep all source scans, labels and generated responses private.

## 4. v6 Architecture — Direct VLM Pipeline

```mermaid
flowchart TD
    A["Raw Input Image / PDF<br>(Target board)"] --> B["Non-Destructive Preprocessor<br>- EXIF Auto-Orientation<br>- Max Dim Normalization (1600px)<br>- PDF → First Page JPG Render<br>- NO Canny / NO Contour Crop"]

    B --> C["Local Vision Server (llama-server)<br>UI-TARS-7B-DPO / Gemma-4-E2B<br>OpenAI-compatible :8080/v1"]

    C --> D["Targeted Extraction Prompt<br>Zero-Shot / Few-Shot Guided<br>Strict JSON Schema Enforcement"]

    D --> E["Pydantic Validation & Repair<br>- Type coercion & formatting<br>- Math: Theory + Practical = Total<br>- Board name normalization<br>- Grade scale standardization"]

    E --> F["FastAPI Backend (SSE Stream)<br>Real-time progress events"]

    F --> G["React Frontend Dashboard<br>Student Profile + Marks Table + Pass/Fail"]
```

### What's Eliminated vs. Old Pipeline

| Old Component | Status | Replacement |
|--------------|--------|-------------|
| `preprocess.py` (Canny contour crop + CLAHE) | ❌ **Removed** | Non-destructive resize + EXIF fix only |
| `detectLogo.py` (YOLO logo classifier) | ❌ **Removed** | VLM reads board name from image header |
| `facedetector.py` (Haar cascade) | ❌ **Removed** | VLM notes photo presence in JSON |
| `predict_table.py` (TableTransformer) | ❌ **Removed** | Ask the VLM for table rows |
| `ocr.py` (Unstract paid API) | ❌ **Removed** | VLM reads text directly from image |
| `extractor.py` (board-specific regex) | ❌ **Removed** | VLM outputs structured JSON directly |
| `college_extractor.py` | ❌ **Removed** | College formats need separate tests |

> **The entire old pipeline (6 models/APIs) is replaced by 1 VLM call.**

---

## 5. Component Specifications

### Component 1: Non-Destructive Preprocessor (`scripts/v2_preprocess.py`)

```python
# What it does:
# 1. Reads image or PDF (PyMuPDF first-page render at 2× resolution)
# 2. EXIF auto-orientation (ImageOps.exif_transpose)
# 3. Proportional resize so max dimension ≤ 1600px
# 4. Returns PIL.Image ready for base64 encoding

# What it does NOT do:
# ❌ No contour cropping
# ❌ No color desaturation / CLAHE
# ❌ No portrait rotation forcing
```

### Component 2 · Local vision server

Configure the binary, model, projector and context size in the local launcher. Verify the destination and access controls before processing student documents.

### Component 3: Universal Marksheet Schema & Prompt (`scripts/v2_extractor.py`)

The early schema sketch below predates the current contract in `pipeline/extract.py`.

```json
{
  "board": "string (e.g. CBSE, ICSE, Board of School Education Haryana, UP Board)",
  "examination": "string (e.g. Secondary School Examination 2022)",
  "student_info": {
    "name": "string",
    "roll_no": "string",
    "enrollment_no": "string or null",
    "father_name": "string or null",
    "mother_name": "string or null",
    "school_name": "string or null",
    "dob": "string or null"
  },
  "subjects": [
    {
      "code": "string or null",
      "name": "string",
      "theory_marks": "float or null",
      "practical_marks": "float or null",
      "total_marks": "float",
      "max_marks": "float or null",
      "grade": "string or null"
    }
  ],
  "result": {
    "total_obtained": "float or null",
    "maximum_marks": "float or null",
    "percentage_or_gpa": "string or null",
    "status": "PASS / FAIL / COMPARTMENT"
  }
}
```

**Extraction Prompt Design:**

```
SYSTEM:
You are a marksheet data extractor. You will receive an image of an Indian
education board marksheet and must return ONLY valid JSON matching the schema
below. Never add explanation outside the JSON.

USER:
Extract all data from this marksheet image into this exact JSON structure:
{schema}

Rules:
- Use null for any field not visible or unreadable
- Subject names should be clean English (no stray numbers or OCR artifacts)
- Do not invent data; only extract what is visible
- If this is a college/university marksheet, include semester/SGPA/CGPA fields
- Marks must be numeric (float), not strings
- Board name should match the official name printed on the document
```

### Component 4: Schema Validator (`scripts/v2_validator.py`)

- **Pydantic model** validation with strict types
- **Arithmetic checks**: `theory + practical == total` (within ±1 tolerance)
- **Subject name cleanup**: strip OCR noise, Hindi artifacts, stray numbers
- **Board name normalization**: "C.B.S.E." → "CBSE", "Board of School Education, Haryana" → "BSEH"
- **Grade validation**: verify grade matches mark range for known grading scales
- **Confidence flagging**: if JSON has many `null` fields → flag as low-confidence extraction

### Component 5: FastAPI Backend (`backend/main.py`)

- Single async endpoint replaces old 5-step SSE stream
- New SSE events:
  ```json
  {"type": "step", "step": "preprocess", "status": "running", "label": "Preparing image..."}
  {"type": "step", "step": "vlm_extract", "status": "running", "label": "Reading marksheet via Local VLM..."}
  {"type": "step", "step": "validate", "status": "running", "label": "Validating extracted data..."}
  {"type": "result", "data": {/* validated JSON */}}
  ```

### Component 6: React Frontend

- No structural changes needed — already accepts JSON and renders it
- Update schema display to handle new fields (semester, SGPA for college)
- Add confidence indicator if validator flags low-confidence extractions

---

## 6. Phased Implementation Roadmap

### Phase 1: Benchmark & Baseline (Day 1–2)
> Prove the VLMs can actually extract marksheet data zero-shot

1. **Verify llama-server** works with both UI-TARS and Gemma-4-E2B
2. **Build standalone benchmark tool** (`test_vlm_benchmark.py`):
   - Iterate over the private dataset manifest
   - Send each to VLM with extraction prompt
   - Store anonymized summaries
   - Measure: latency per image, VRAM usage, JSON validity rate
3. **Manual accuracy check** on 5–10 samples:
   - Compare VLM output against human-readable marksheet
   - Note failure patterns (missed subjects, wrong marks, null fields)
4. **Head-to-head**: UI-TARS vs Gemma-4-E2B on same images

**Success criteria**: ≥70% of fields correctly extracted zero-shot on ≥80% of images.

### Phase 2: Core Module Implementation (Day 3–5)
> Build the production-grade pipeline modules

1. **`scripts/v2_preprocess.py`** — clean EXIF + resize preprocessor
2. **`scripts/v2_extractor.py`** — OpenAI-compatible VLM client with:
   - Structured prompt with JSON schema
   - Retry logic (re-prompt with higher temperature on JSON parse failure)
   - Model fallback (UI-TARS → Gemma-4-E2B if primary fails)
   - Timeout handling
3. **`scripts/v2_validator.py`** — Pydantic models + arithmetic sanity
4. **`server/start_vlm.sh`** — launcher scripts for both models

### Phase 3: Backend Integration & API (Day 6–8)
> Wire everything into FastAPI

1. Refactor `backend/main.py`:
   - Remove all calls to old scripts (ocr.py, detectLogo, predict_table, extractor)
   - Wire up: preprocess → vlm_extract → validate → SSE stream
2. Clean `requirements.txt`:
   - Remove: `llmwhisperer-client`, `ultralytics`, `timm`
   - Add: `httpx`, `pydantic>=2.0`
   - Keep: `fastapi`, `uvicorn`, `pillow`, `python-multipart`, `pdf2image` or `PyMuPDF`
3. Test end-to-end via curl / Swagger UI

### Phase 4: Frontend Polish & Deploy (Day 9–10)
> Make it user-ready

1. Verify React frontend renders new JSON schema correctly
2. Add board-agnostic display (no hardcoded CBSE/ICSE/UK logic in frontend)
3. Add confidence/quality indicator
4. Update Dockerfile for v6 (remove heavy ML deps, add llama-server or HTTP client)
5. Update `README.md`

### Phase 5 · Fine-tuning

1. Build independent, reviewed train, validation and test sets.
2. Compare a LoRA adapter with the same base model on validation pages.
3. Use previously unseen test pages for the final evaluation, including non-passing and grade-only results.

### Phase 6 · Expansion

Use only authorized examples from additional layouts. Record the number of reviewed examples and coverage for each layout.

## 7. Cost considerations

Local inference avoids per-page vendor fees. Hardware, electricity, maintenance and human review still have costs.

## 8. Current structure

The project separates preprocessing, extraction and validation in `pipeline/`. The `dataset/`, `benchmarks/` and `training/` packages provide local indexing, field comparisons and experiment scripts.

## 9. Risk Matrix & Mitigations

| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|------------|
| VLM hallucinates marks/names | Medium | High | Validator catches arithmetic errors; confidence scoring; human review for low-confidence |
| VLM fails on very low-quality scans | Medium | Medium | Preprocessing sharpens; retry with different prompt; fallback to Gemma-4-E2B |
| 6 GB VRAM insufficient for UI-TARS | Low | High | Already tested: 5.7 GB fits. Gemma-4-E2B (4.1 GB) as fallback |
| JSON parsing failures from VLM | Medium | Low | Retry with `"format": "json"` flag; regex-extract JSON from mixed output |
| New board layout confuses VLM zero-shot | Medium | Medium | Collect reviewed examples and retest on unseen pages |
| llama-server crashes under load | Low | Medium | Watchdog script + auto-restart; queue requests |

---

## 10. Follow-up experiments

See the [overnight experiment plan](day2-night-auto.md) for the original inference, adapter and profiling goals. Only publish anonymized summaries supported by reproducible measurements.
