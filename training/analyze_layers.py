"""Measure adjacent hidden states for the final prompt token on local scans.

Requires a local Transformers vision-language checkpoint and PyTorch.
Distances describe prompt representations only. A pruning decision would
require controlled ablations and independent accuracy and latency measurements.
"""
import argparse
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from benchmarks.benchmark import cases
from pipeline import prepare


def distance(a, b):
    """Cosine similarity and angular distance in radians for nonzero vectors."""
    norm = math.hypot(*a) * math.hypot(*b)
    if not math.isfinite(norm) or norm == 0:
        raise ValueError("Undefined angle for a zero or non-finite hidden state")
    dot = math.fsum(x * y for x, y in zip(a, b, strict=True))
    cosine = min(1.0, max(-1.0, dot / norm))
    return cosine, math.acos(cosine)


def activations(checkpoint, device):
    import torch
    from transformers import AutoProcessor, AutoModelForImageTextToText
    from pipeline.extract import MARKSHEET_SCHEMA, SYSTEM_PROMPT, USER_PROMPT

    processor = AutoProcessor.from_pretrained(checkpoint, local_files_only=True)
    model = AutoModelForImageTextToText.from_pretrained(
        checkpoint, local_files_only=True, use_safetensors=True).to(device).eval()
    prompt = f"{SYSTEM_PROMPT}\n{json.dumps(MARKSHEET_SCHEMA)}\n{USER_PROMPT}"

    @torch.inference_mode()
    def forward(image):
        messages = [{"role": "user", "content": [
            {"type": "image", "image": image}, {"type": "text", "text": prompt},
        ]}]
        batch = processor.apply_chat_template(
            messages, tokenize=True, add_generation_prompt=True, enable_thinking=False,
            return_dict=True, return_tensors="pt",
        ).to(device)
        if "pixel_values" not in batch:
            raise ValueError("Processor omitted the image")
        output = model(**batch, output_hidden_states=True, return_dict=True, use_cache=False)
        states = getattr(output, "hidden_states", None)
        if not states:
            raise ValueError("Model did not return language hidden states")
        mask = batch["attention_mask"]
        last = mask[0].nonzero()[-1].item()
        vectors = []
        for state in states:
            if state.ndim != 3 or state.shape[:2] != mask.shape:
                raise ValueError("Unsupported model hidden-state layout")
            vectors.append(state[0, last].float().cpu().tolist())
        return vectors

    return forward


def profile(paths, forward=None):
    count = 0
    totals = None
    for path in paths:
        with prepare(path) as image:
            count += 1
            if forward is None:
                continue
            vectors = forward(image)
        if len(vectors) < 2:
            raise ValueError("Need at least two hidden states")
        if totals is None:
            totals = [[0.0, 0.0] for _ in vectors[1:]]
        if len(totals) != len(vectors) - 1:
            raise ValueError("Hidden state count changed between images")
        for i, (a, b) in enumerate(zip(vectors, vectors[1:])):
            cosine, angle = distance(a, b)
            totals[i][0] += cosine
            totals[i][1] += angle
    if not count:
        raise ValueError("No images found")
    if forward is None:
        return {"mode": "preprocessing only", "documents": count}
    return {"mode": "last prompt token", "documents": count, "pairs": [
        {"from_state": i, "to_state": i + 1, "mean_cosine": cosine / count,
         "mean_angle_radians": angle / count}
        for i, (cosine, angle) in enumerate(totals)
    ]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--device", default="cpu")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--model", type=Path, help="Local Transformers checkpoint directory")
    mode.add_argument("--check-inputs", action="store_true", help="Only run preprocessing")
    args = parser.parse_args()
    if args.model and not args.model.is_dir():
        parser.error("Supply a local Transformers checkpoint directory")
    forward = None if args.check_inputs else activations(args.model.resolve(), args.device)
    print(json.dumps(profile(cases(args.dataset), forward), indent=2))


if __name__ == "__main__":
    main()
