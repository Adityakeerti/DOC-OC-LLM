---
title: DOC-OC v2 Universal Marksheet Extractor
emoji: 📑
colorFrom: blue
colorTo: green
sdk: gradio
sdk_version: "6.34.0"
app_file: app.py
pinned: false
license: apache-2.0
short_description: Spatial VLM Marksheet Extractor powered by Gemma-4-E2B
---

# DOC-OC v2 — Universal Indian Marksheet & Certificate Extractor

**High-Performance Vision-Language Model Extraction Engine for Multi-Board Indian Academic Documents**  
*Offline VLM Edge Architecture • Deterministic GBNF Schema • Arithmetic Review • Apache-2.0 License*

---

## Evaluation

Benchmark output reports completion, exact field matches, missing and extra subject rows, and outcomes without reviewed examples. The model can misread marks and identities. Confirm extracted fields against the original document before using them.

---

## Extraction pipeline

1. PyMuPDF renders the selected PDF page. Image uploads are rotated using EXIF, composited on white when transparent, and resized within the configured limits.
2. Gemma reads the visible document. llama.cpp uses the JSON Schema as a decoding constraint. Transformers receives the schema as a prompt, and both backends reject malformed or incomplete output.
3. Validation checks fields, printed totals and component arithmetic. It flags conflicts for review and shows calculated totals separately from printed results.

## 📂 Repository Structure

```
DOC-OC-v6/
│
├── api/                           ← Backend API package
│   ├── __init__.py
│   └── app.py                     ← FastAPI server (/process, /health, UI mount)
│
├── pipeline/                      ← Core VLM extraction logic
│   ├── __init__.py                ← Re-exports: prepare, extract, validate
│   ├── preprocess.py              ← EXIF rotation, Lanczos 1200px resize
│   ├── extract.py                 ← VLM HTTP client with GBNF schema constraints
│   └── validate.py                ← Pydantic schemas and arithmetic review
│
├── dataset/                       ← Private local evaluation data
│   ├── manifest.json              ← Metadata catalog (splits, boards, dimensions)
│   ├── ground_truth/              ← Hand-audited gold JSON labels (10 completed)
│   └── [37 image files]           ← CBSE, ICSE, UP, Haryana, Uttarakhand boards
│
├── benchmarks/                    ← Benchmark & evaluation scripts
│   ├── benchmark.py               ← Batch runner
│   ├── run_test_and_save.py       ← Automated benchmark runner
│   └── run_uitars_benchmark.py    ← UI-TARS test suite
│
├── results/                       ← Empirical evaluation logs
│   ├── result_phase1_gemma.txt    ← Historical Gemma run log
│   ├── result_gemma.txt           ← Day 1 Baseline Gemma log (27.12s avg)
│   └── result_UITARS.txt          ← Day 1 UI-TARS log (36.55s avg)
│
├── training/                      ← Fine-tuning & layer profiling
│   ├── prepare_dataset.py         ← Exports reviewed, grouped training and evaluation records
│   ├── analyze_layers.py          ← Measures changes in multimodal hidden states
│   └── data/                      ← Local generated exports
│
├── docs/                          ← Technical documentation & interview logs
│   ├── README.md                  ← Master documentation index & reading guide
│   ├── process.md                 ← Chronological engineering decision log (12+ steps)
│   ├── plan.md                    ← Architectural blueprint & roadmap
│   ├── tasks.md                   ← Master engineering checklist
│   ├── prompt.md                  ← VLM prompt engineering & schema constraints
│   └── day2-night-auto.md         ← Overnight autonomous execution playbook
│
├── UI.html                        ← Split-screen interactive testing UI
├── start_server.sh                ← Launch script (100% GPU offload, Gemma/Qwen/UI-TARS)
├── app.py                         ← Root server entry point (python app.py)
└── requirements.txt               ← Lightweight dependencies (no heavy Torch in core app)
```

---

## 📖 Engineering Documentation

Comprehensive deep-dives, architectural trade-offs, and benchmarks are indexed in [`docs/`](docs/README.md):
- **[`docs/process.md`](docs/process.md)**: Detailed chronological log of every technical challenge and solution for system design interview prep.
- **[`docs/plan.md`](docs/plan.md)**: Master plan detailing hardware sizing, VRAM budgets, and optimization milestones.
- **[`docs/tasks.md`](docs/tasks.md)**: Granular task status checklist.
- **[`docs/prompt.md`](docs/prompt.md)**: Prompt evolution, layout grounding, and schema designs.
- **[`docs/day2-night-auto.md`](docs/day2-night-auto.md)**: Overnight autonomous workflow and benchmark orchestration.

---

## 🚀 Quickstart

### 1. Requirements
- **OS**: Linux (x86_64, tested on Arch Linux)
- **GPU**: NVIDIA GPU with ≥6 GB VRAM (RTX 4050 Laptop or higher)
- **Local Engine**: `llama.cpp` (`llama-server`) with CUDA support

### 2. Environment Setup
```bash
git clone https://github.com/Adityakeerti/DOC-OC-LLM.git
cd DOC-OC-LLM
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-http.txt
```

### 3. Launch Inference Server
```bash
./start_server.sh gemma
```

### 4. Run API Server & Benchmark
```bash
# Start FastAPI backend
python app.py             # Swagger docs available at http://localhost:8000/docs

# Benchmark against a private folder with reviewed labels
python benchmarks/benchmark.py /private/marksheets --split test
```

---

## Deployment modes

| Mode | Setup |
| --- | --- |
| Local API and web app | Configure the llama.cpp binary and model paths for `start_server.sh`. Run `npm ci && npm run build` from `frontend/` to serve the React interface from FastAPI. |
| Docker | The entrypoint starts FastAPI and runs CPU inference by default. Set the model repository and pinned revision as documented in `entrypoint.sh`. |
| Gradio and Transformers | Install `requirements.txt` for the full environment. Run `python app.py`; set `VLM_BACKEND=transformers` if a CUDA device and model are available. |
| Separate React deployment | Set `VITE_API_BASE` for an explicit API, or set `VITE_BACKEND=space` and `VITE_HF_SPACE` for a public Space. Same-origin upload is the default. |

## 📜 License
Apache-2.0 License. Designed and engineered for production-grade, local document intelligence.
