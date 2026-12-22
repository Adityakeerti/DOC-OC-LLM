"""
app.py — FastAPI server for DOC-OC v6.

Single endpoint: upload a marksheet image → get structured JSON back.
Ties together the three pipeline modules: preprocess → extract → validate.

Run with:  python -m api.app
"""

import os
from contextlib import asynccontextmanager
from urllib.parse import urljoin

import anyio
import httpx
import io
import base64
import time
import tempfile
import json
from uuid import uuid4
from pathlib import Path

from fastapi import FastAPI, UploadFile, File, HTTPException, Query
from fastapi.exceptions import RequestValidationError
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, field_validator
from fastapi.responses import JSONResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from pipeline import Marksheet, prepare, extract, validate
from pipeline.preprocess import MAX_FILE_BYTES, InputTooLarge, UnsupportedFile, page_warnings, evidence_warnings

# Keep explicitly submitted batches outside both the checkout and the web roots.
SUBMISSION_DIR = Path(os.getenv("DOC_OC_SUBMISSIONS", Path.home() / ".local/share/doc-oc/submissions"))


def store_batch(run_id: str, payload: dict):
    SUBMISSION_DIR.mkdir(parents=True, mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=SUBMISSION_DIR, mode="w", encoding="utf-8",
                                     delete=False) as output:
        try:
            json.dump(payload, output, ensure_ascii=False, allow_nan=False)
            output.flush()
            os.fsync(output.fileno())
            os.replace(output.name, SUBMISSION_DIR / f"{run_id}.json")
        finally:
            Path(output.name).unlink(missing_ok=True)


# ── App Setup ─────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(application):
    if os.getenv("VLM_BACKEND", "http") == "transformers":
        from pipeline.extract import init_inprocess_vlm
        model, processor = await anyio.to_thread.run_sync(init_inprocess_vlm)
        application.state.model_ready = model is not None and processor is not None
    yield


app = FastAPI(
    lifespan=lifespan,
    title="DOC-OC v6",
    description="Universal Marksheet Extractor — powered by local VLMs",
)

class LimitBody:
    """Cap incoming requests before FastAPI finishes spooling multipart files."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST":
            return await self.app(scope, receive, send)
        limit = MAX_FILE_BYTES + 65536  # allow multipart boundaries and headers
        length = dict(scope["headers"]).get(b"content-length", b"")
        if length.isdigit() and int(length) > limit:
            response = JSONResponse(status_code=413, content={"detail": "Request too large."})
            return await response(scope, receive, send)

        async def bounded_receive():
            nonlocal limit
            msg = await receive()
            limit -= len(msg.get("body", b""))
            if limit < 0:
                raise HTTPException(status_code=413, detail="Request too large.")
            return msg

        await self.app(scope, bounded_receive, send)


app.add_middleware(LimitBody)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Never mount the local dataset or its annotation directory.
SAMPLE_DIR = Path(__file__).resolve().parents[1] / "frontend" / "public" / "dataset"
SAMPLES = {
    "demo-cbse.png": ("Synthetic CBSE marksheet", "CBSE"),
    "demo-state.png": ("Synthetic state marksheet", "State"),
}


def installed_sample(path: Path) -> bool:
    """A checkout with Git LFS pointer text must not advertise broken demos."""
    if not path.is_file() or path.is_symlink():
        return False
    try:
        with Image.open(path, formats=["PNG"]) as image:
            image.verify()
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        return False
    return True


@app.get("/dataset/{filename}")
async def sample_document(filename: str):
    if filename not in SAMPLES:
        raise HTTPException(status_code=404)
    path = SAMPLE_DIR / filename
    if not installed_sample(path):
        raise HTTPException(status_code=404)
    return FileResponse(path, media_type="image/png")


frontend_assets = Path(__file__).resolve().parent.parent / "frontend" / "dist" / "assets"
if frontend_assets.exists():
    app.mount("/assets", StaticFiles(directory=str(frontend_assets)), name="frontend_assets")

# ── Endpoints ─────────────────────────────────────────────────────────────────

# llama-server is configured for one slot. Queue inference without tying up
# the event loop or consuming the entire worker thread pool.
inference_slots = anyio.CapacityLimiter(1)


@app.post("/process")
async def process_marksheet(
    file: UploadFile = File(...),
    page: int | None = Query(None, ge=1, description="1-based PDF page. By default, select the first nonblank page among the first three."),
):
    """
    Upload a marksheet (JPG, PNG, or PDF) and get extracted data.

    Returns JSON with: data, warnings, timing
    """
    return await anyio.to_thread.run_sync(_process, file, page, limiter=inference_slots)


def _process(file: UploadFile, page: int | None):
    if file.content_type not in (None, "application/octet-stream", "application/pdf",
                                 "image/png", "image/jpeg", "image/webp"):
        raise HTTPException(status_code=415, detail="Upload a JPEG, PNG, WebP or PDF.")
    if file.size is not None and file.size > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail="File too large.")
    t0 = time.monotonic()
    try:
        contents = file.file.read(MAX_FILE_BYTES + 1)
        if len(contents) > MAX_FILE_BYTES:
            raise InputTooLarge
        if not contents:
            raise ValueError("Empty document")
        with tempfile.NamedTemporaryFile() as tmp:
            tmp.write(contents)
            tmp.flush()
            image = prepare(tmp.name, page_number=page)
    except InputTooLarge:
        raise HTTPException(status_code=413, detail="File or dimensions too large.") from None
    except UnsupportedFile:
        raise HTTPException(status_code=415, detail="Unsupported document format.") from None
    except (ValueError, RuntimeError, OSError):
        raise HTTPException(status_code=422, detail="Cannot read the uploaded document.") from None
    t_preprocess = time.monotonic() - t0
    try:
        # Step 2: Extract — send image to VLM, get JSON
        t0 = time.monotonic()
        pdf_lines = image.info.pop("_pdf_lines", ())
        raw_data = extract(image)
        json.dumps(raw_data, allow_nan=False)
        t_extract = time.monotonic() - t0

        # Step 3: Validate — type-check and sanity-check the result
        t0 = time.monotonic()
        marksheet, warnings = validate(raw_data)
        warnings = page_warnings(image) + warnings + evidence_warnings(pdf_lines, marksheet)
        t_validate = time.monotonic() - t0

        result_data = marksheet.model_dump()
        timing_data = {
            "preprocess": round(t_preprocess, 2),
            "extract": round(t_extract, 2),
            "validate": round(t_validate, 2),
        }

        # Generate high-resolution web-ready preview data URL (works for PDFs and photos alike)
        preview_buffer = io.BytesIO()
        image.save(preview_buffer, format="JPEG", quality=85)
        encoded_preview = base64.b64encode(preview_buffer.getvalue()).decode("utf-8")
        preview_data_url = f"data:image/jpeg;base64,{encoded_preview}"

        return JSONResponse(content={
            "data": result_data,
            "warnings": warnings,
            "verification": {
                "status": "review_required" if warnings else "unverified",
                "automation_ready": False,
                "corroborated_subject_totals": sum(bool(row.total_evidence) for row in marksheet.subjects),
            },
            "timing": timing_data,
            "image_preview": preview_data_url,
        })

    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="Extraction timed out.") from None
    except (RuntimeError, ValueError, TypeError, KeyError, IndexError, httpx.HTTPError):
        raise HTTPException(status_code=502, detail="The extraction backend failed.") from None
    except Exception:
        raise HTTPException(status_code=500, detail="Could not process the document.") from None


@app.exception_handler(RequestValidationError)
async def invalid_request(request, exc):
    # FastAPI's default validation errors can echo names or entire submitted records.
    return JSONResponse(status_code=422, content={"detail": "Invalid request. Check required fields and types."})


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid")
    marksheets: list[dict] = Field(min_length=1, max_length=100)

    @field_validator("marksheets")
    @classmethod
    def check_records(cls, records):
        for record in records:
            # Validate the nested contract but preserve all submitted data verbatim.
            sheet = Marksheet.model_validate(record)
            if not (sheet.student_info.name or sheet.student_info.roll_no) or not sheet.subjects:
                raise ValueError("Each marksheet requires student identification and subject rows.")
            if not all(subject.name.strip() for subject in sheet.subjects):
                raise ValueError("A subject name is required.")
        json.dumps(records, allow_nan=False)
        return records


@app.post("/submit")
def submit_marksheets(payload: Submission):
    """Persist a reviewed batch atomically. Return a receipt only after the write succeeds."""
    run_id = uuid4().hex
    try:
        store_batch(run_id, payload.model_dump())
    except (OSError, ValueError):
        raise HTTPException(status_code=503, detail="Could not save the batch.") from None
    return {"status": "success", "count": len(payload.marksheets), "run": run_id}


@app.get("/samples")
async def list_samples():
    """List installed synthetic samples only."""
    return [
        {"name": label, "board": board, "file": name, "url": f"/dataset/{name}"}
        for name, (label, board) in SAMPLES.items()
        if installed_sample(SAMPLE_DIR / name)
    ]


@app.get("/")
@app.get("/ui")
@app.get("/app")
async def serve_ui():
    """Serve the compiled React frontend if built, otherwise split-screen test UI."""
    dist_index = Path(__file__).resolve().parent.parent / "frontend" / "dist" / "index.html"
    if dist_index.exists():
        return FileResponse(dist_index)
    ui_path = Path(__file__).resolve().parent.parent / "UI.html"
    if ui_path.exists():
        return FileResponse(ui_path)
    return JSONResponse({"message": "DOC-OC v6 API running"})



@app.get("/health")
async def health():
    """Check readiness of the selected backend without running inference."""
    backend = os.getenv("VLM_BACKEND", "http")
    ready = False
    if backend == "transformers":
        ready = getattr(app.state, "model_ready", False)
    elif backend == "http":
        url = os.getenv("VLM_API_URL", "http://localhost:8080/v1/chat/completions")
        health_url = os.getenv("VLM_HEALTH_URL") or urljoin(url, "/health")
        try:
            async with httpx.AsyncClient(timeout=2.0) as client:
                response = await client.get(health_url)
                ready = response.is_success
        except (httpx.HTTPError, httpx.InvalidURL):
            pass
    if not ready:
        return JSONResponse(status_code=503, content={"status": "unavailable"})
    return {"status": "ok"}


# ── Run directly ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(app, host="0.0.0.0", port=port)
