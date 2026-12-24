"""Expand reviewed training data with byte-verified PDF render variants."""
import argparse
from collections import Counter
import io
import json
from pathlib import Path

from PIL import Image

from training.audit_marksheet_dataset import (
    OUTPUT,
    connected_groups,
    inventory as scan_inventory,
    known_renders,
    write_private_jsonl,
)


REVIEW_STEPS = [
    "Inspect original scan locally and transcribe only visible printed fields.",
    "Verify candidate identity and all alternative files against existing student groups.",
    "Review subject row order, printed codes, component columns, totals and meaningful blanks.",
    "Assign the entire student and transform group to one partition before promotion.",
    "Require human approval of the reference transcription and its reviewed field scope.",
]


def reproduce_pdf_render(pdf_path):
    import pymupdf

    with pymupdf.open(pdf_path) as document:
        page = document.load_page(0)
        ppm = page.get_pixmap(matrix=pymupdf.Matrix(2, 2)).tobytes("ppm")
    buffer = io.BytesIO()
    with Image.open(io.BytesIO(ppm)) as image:
        image.convert("RGB").save(buffer, "JPEG", quality=95)
    return buffer.getvalue()


def verified_render_pairs(by_digest):
    """Require exact reproduction of the known converter output."""
    links = known_renders(by_digest)
    digest_for_path = {
        path: digest for digest, paths in by_digest.items() for path in paths
    }
    verified = {}
    for path, source_digest in digest_for_path.items():
        if path.parent != Path("MainDataset") or path.suffix.lower() != ".pdf":
            continue
        rendered = path.parent / "first_page_jpg" / (path.stem + ".jpg")
        render_digest = digest_for_path.get(rendered)
        if render_digest is None:
            continue
        pair = tuple(sorted((source_digest, render_digest)))
        if pair in links and reproduce_pdf_render(path) == rendered.read_bytes():
            verified[pair] = (source_digest, render_digest, path)
    return verified


def pdf_text_metadata(path):
    """Describe embedded text visibility without disclosing or trusting text."""
    import pymupdf

    with pymupdf.open(path) as document:
        page = document.load_page(0)
        traces = page.get_texttrace()
    visible = sum(trace["type"] != 3 and trace.get("opacity", 1) > 0 for trace in traces)
    return {"text_traces": len(traces), "visible_text_traces": visible}


def expand(train_rows, reviewed_rows, inventory, verified):
    by_digest = {row["sha256"]: row for row in inventory}
    digest_for_path = {
        path: digest for digest, row in by_digest.items() for path in row["paths"]
    }
    review_by_digest = {digest_for_path[row["image"]]: row for row in reviewed_rows}
    groups = connected_groups(by_digest, {
        tuple(sorted((row["sha256"], other)))
        for row in inventory for other in row["possible_transforms"]
    })
    group_for_digest = {digest: group for group in groups for digest in group}
    expanded = list(train_rows)
    promoted = set()
    for _, (pdf_digest, jpg_digest, path) in sorted(verified.items()):
        anchor = review_by_digest.get(jpg_digest)
        if not anchor or anchor["split"] != "train" or pdf_digest in review_by_digest:
            continue
        linked = group_for_digest[pdf_digest]
        if any(
            other in review_by_digest and review_by_digest[other]["split"] != "train"
            for other in linked
        ):
            continue
        if pdf_digest in promoted:
            continue
        expanded.append(dict(
            anchor,
            id=anchor["id"] + "-verified-pdf",
            image=str(path),
            source_record_id=anchor["id"],
            label_provenance="byte_verified_same_document_render",
        ))
        promoted.add(pdf_digest)
    queue = []
    for group in sorted(groups, key=min):
        anchors = [review_by_digest[digest] for digest in group if digest in review_by_digest]
        candidates = group - review_by_digest.keys()
        if not candidates:
            continue
        statuses = {}
        for digest in sorted(candidates):
            row = by_digest[digest]
            paths = row["paths"]
            pdf = next((Path(path) for path in paths if path.lower().endswith(".pdf")), None)
            metadata = pdf_text_metadata(pdf) if pdf else None
            statuses[digest] = {
                "paths": paths,
                "disposition": (
                    "verified_training_render" if digest in promoted
                    else "existing_reviewed_group_excluded" if anchors
                    else "requires_human_review"
                ),
                "pdf_text_metadata": metadata,
            }
        queue.append({
            "transform_group": min(group),
            "anchors": [{"id": row["id"], "split": row["split"]} for row in anchors],
            "candidates": statuses,
            "approval_criteria": REVIEW_STEPS,
        })
    return expanded, queue


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def candidate_representatives(queue):
    """Emit one private inference-only draft input per unreviewed group."""
    rows = []
    for index, group in enumerate((item for item in queue if not item["anchors"]), 1):
        paths = [
            path for candidate in group["candidates"].values()
            for path in candidate["paths"]
        ]
        representative = min(paths, key=lambda path: (
            not path.lower().endswith(".pdf"),
            "first_page_jpg" in Path(path).parts,
            "random_review" in Path(path).parts,
            path,
        ))
        rows.append({
            "id": f"candidate-{index:03d}",
            "image": representative,
            "transform_group": group["transform_group"],
            "members": sorted(paths),
            "label_scope": "unreviewed_candidate",
        })
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Write ignored expanded manifests and review queue.")
    args = parser.parse_args()
    manifests = {
        split: read_jsonl(OUTPUT / f"reviewed_{split}.jsonl")
        for split in ("train", "validation", "development_test", "totals_regression")
    }
    inventory = read_jsonl(OUTPUT / "scan_inventory.private.jsonl")
    by_digest = {row["sha256"]: list(map(Path, row["paths"])) for row in inventory}
    current = scan_inventory()
    if {key: set(value) for key, value in current.items()} != {
        key: set(value) for key, value in by_digest.items()
    }:
        raise ValueError("Inventory changed; run training.audit_marksheet_dataset --write first")
    verified = verified_render_pairs(by_digest)
    reviewed = [row for rows in manifests.values() for row in rows]
    expanded, queue = expand(manifests["train"], reviewed, inventory, verified)
    status_counts = Counter(
        candidate["disposition"] for group in queue for candidate in group["candidates"].values()
    )
    candidate_only = [group for group in queue if not group["anchors"]]
    summary = {
        "inventory_distinct": len(inventory),
        "verified_pdf_render_pairs": len(verified),
        "train_image_count": len(expanded),
        "train_unique_reviewed_records": len(manifests["train"]),
        "train_student_groups": len({row["group"] for row in expanded}),
        "validation": len(manifests["validation"]),
        "development_test": len(manifests["development_test"]),
        "totals_regression": len(manifests["totals_regression"]),
        "candidate_dispositions": dict(status_counts),
        "candidate_only_groups": len(candidate_only),
        "candidate_only_pdf_text_metadata": [
            candidate["pdf_text_metadata"]
            for group in candidate_only for candidate in group["candidates"].values()
            if candidate["pdf_text_metadata"] and candidate["pdf_text_metadata"]["text_traces"]
        ],
    }
    if args.write:
        write_private_jsonl(OUTPUT / "expanded_train.jsonl", expanded)
        for split in ("validation", "development_test", "totals_regression"):
            write_private_jsonl(OUTPUT / f"expanded_{split}.jsonl", manifests[split])
        write_private_jsonl(OUTPUT / "expanded_candidate_review.private.jsonl", queue)
        write_private_jsonl(
            OUTPUT / "expanded_candidate_inputs.private.jsonl",
            candidate_representatives(queue),
        )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
