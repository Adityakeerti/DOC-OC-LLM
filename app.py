# ZeroGPU decorator support — MUST BE THE VERY FIRST IMPORT
try:
    import spaces
except ImportError:
    class spaces:
        @staticmethod
        def GPU(fn=None, duration=60):
            if fn is None:
                return lambda f: f
            return fn

import os
import gradio as gr

if os.environ.get("SPACE_ID") or os.environ.get("SPACES_ZERO_GPU"):
    os.environ.setdefault("VLM_BACKEND", "transformers")

from pipeline import extract, validate, prepare
from pipeline.extract import init_inprocess_vlm
from pipeline.preprocess import page_warnings, evidence_warnings

# Preload in-process VLM at module level for ZeroGPU CUDA context registration
if os.environ.get("VLM_BACKEND") == "transformers":
    init_inprocess_vlm()


@spaces.GPU(duration=120)
def process_marksheet_ui(file_input):
    if file_input is None:
        return {"status": "error", "error": "Please select or upload a marksheet file."}
    try:
        prepared_img = prepare(file_input)
        pdf_lines = prepared_img.info.pop("_pdf_lines", ())
        raw = extract(prepared_img)
        validated, warnings = validate(raw)
        warnings = page_warnings(prepared_img) + warnings + evidence_warnings(pdf_lines, validated)
        return {
            "status": "success",
            "data": validated.model_dump(),
            "warnings": warnings,
            "verification": {
                "status": "review_required" if warnings else "unverified",
                "automation_ready": False,
                "corroborated_subject_totals": sum(bool(row.total_evidence) for row in validated.subjects),
            },
        }
    except Exception:
        return {"status": "error", "error": "Could not process this marksheet. Check the file and try again."}


with gr.Blocks(title="DOC-OC v2 Universal Marksheet Engine") as demo:
    gr.Markdown("# 📑 DOC-OC v2 — Universal Marksheet Extraction Engine")
    gr.Markdown("Upload a marksheet to extract its fields. Compare the results and warnings with the original document.")

    with gr.Tabs():
        with gr.TabItem("🚀 Marksheet Extraction & Audit"):
            with gr.Row():
                with gr.Column(scale=1):
                    file_in = gr.File(
                        label="Upload Marksheet (CBSE / ICSE / UPMSP / BSEH / UBSE)",
                        file_types=["image", ".pdf"],
                    )
                    btn = gr.Button("⚡ Run Spatial VLM Extraction", variant="primary", size="lg")
                with gr.Column(scale=1):
                    json_out = gr.JSON(label="Extracted fields and review warnings")

    btn.click(fn=process_marksheet_ui, inputs=file_in, outputs=json_out, api_name="process")

if __name__ == "__main__":
    demo.queue().launch()
