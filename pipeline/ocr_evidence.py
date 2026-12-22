"""Corroborate numeric subject totals against locally read digits and printed words."""

from collections import Counter
from io import BytesIO
import os
import re
import shutil
import subprocess

from PIL import Image, ImageOps

from .validate import _clean_numeric, marks_in_words, parse_icse_grade_marks


# Require a subject label followed by a run of short numeric component cells
# and an awarded score written both as digits and English words on the same line.
NUMBER_WORD = (
    r"zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|"
    r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred"
)
WORDS = rf"(?:{NUMBER_WORD})(?:[ -]+(?:{NUMBER_WORD})){{0,2}}"
NUMERIC_CELLS = re.compile(rf"^\s+(?:[0-9]{{1,3}}\s+){{0,5}}([0-9]{{1,3}})\s+({WORDS})(?=\s|$)")


def normal_label(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.casefold()).split())


def corroborated_values(label: str, lines: list[str]) -> set[int]:
    candidates = set()
    name_pattern = re.compile(r"(?<![a-z0-9])" + re.escape(label) + r"(?![a-z0-9])")
    for line in lines:
        # Normalise borders without translating OCR-confused digits such as O or I.
        normalized = " " + " ".join(re.sub(r"[^a-z0-9.+-]+", " ", line.casefold()).split())
        for name in name_pattern.finditer(normalized):
            cells = NUMERIC_CELLS.match(normalized[name.end():])
            if not cells:
                continue
            digits, words = cells.groups()
            described = marks_in_words(words)
            if described is None:
                described = parse_icse_grade_marks(words)
            if described == int(digits):
                candidates.add(int(digits))
    return candidates


def printed_code(label: str, lines: list[str]) -> str | None:
    pattern = re.compile(r"(?<![a-z0-9])([0-9]{2,4}) " + re.escape(label) + r" (?=[0-9])")
    matches = {match[1] for line in lines if (match := pattern.search(normal_label(line)))}
    return next(iter(matches)) if len(matches) == 1 else None


def unique_rows(data: dict) -> dict[str, dict]:
    rows = data.get("subjects")
    if not isinstance(rows, list):
        return {}
    labels = Counter(normal_label(row["name"]) for row in rows if isinstance(row, dict)
                     and isinstance(row.get("name"), str))
    return {normal_label(row["name"]): row for row in rows if isinstance(row, dict)
            and isinstance(row.get("name"), str) and labels[normal_label(row["name"])] == 1}


def apply_ocr_totals(data: dict, text: str, aligned: dict | None = None) -> dict:
    subjects = data.get("subjects")
    if not isinstance(subjects, list):
        return data
    lines = text.splitlines()
    aligned_rows = unique_rows(aligned or {})
    if any(not isinstance(row, dict) or not isinstance(row.get("name"), (str, type(None)))
           for row in subjects):
        return data
    names = Counter(normal_label(row.get("name") or "") for row in subjects)
    result = dict(data)
    result["subjects"] = []
    warnings = list(data.get("_layout_warnings", []))
    for index, raw in enumerate(subjects, 1):
        row = dict(raw)
        result["subjects"].append(row)
        name = normal_label(row.get("name") or "")
        if len(name) < 3 or names[name] != 1 or row.get("assessment_status"):
            continue
        alternate = aligned_rows.get(name, {})
        code = printed_code(name, lines)
        if code is not None and code == alternate.get("code") and not row.get("code"):
            row["code"] = code
        totals = corroborated_values(name, lines)
        if len(totals) > 1:
            warnings.append(f"Subject row {index}: local OCR found competing totals. Review the source.")
        if len(totals) != 1:
            continue
        total = next(iter(totals))
        previous = row.get("total")
        if previous is not None and str(previous).strip().upper() in {"AB", "ABSENT", "EX", "EXEMPT"}:
            continue
        printed_words = row.get("printed_total_words")
        word_total = marks_in_words(printed_words)
        if word_total is None and isinstance(printed_words, str):
            word_total = parse_icse_grade_marks(printed_words)
        if word_total is not None and word_total != total:
            warnings.append(f"Subject row {index}: the table read and local OCR disagree on marks in words.")
            continue
        row["total_evidence"] = "local_ocr_digits_and_words"
        if _clean_numeric(previous) == total:
            continue
        row["total"] = str(total)
        warnings.append(f"Subject row {index}: the local OCR read matching digits and words for the displayed total. Review the source.")
    if warnings:
        result["_layout_warnings"] = warnings
    return result


def reconcile_readings(general: dict, aligned: dict | None, layout_warnings: list[str]) -> dict:
    """Keep unresolved discrepancies visible while retaining the base reading."""
    result = dict(general)
    warnings = list(layout_warnings)
    result["_layout_warnings"] = warnings
    if aligned is None:
        return result

    lhs, rhs = unique_rows(general), unique_rows(aligned)
    if lhs.keys() != rhs.keys():
        warnings.append("The two reads found different subject rows. Review for missing or extra subjects.")
    fields = ("theory", "practical", "internal_assessment", "total", "max_marks")
    for name in lhs.keys() & rhs.keys():
        original, position = lhs[name], rhs[name]
        if any(_clean_numeric(original.get(field)) != _clean_numeric(position.get(field))
               for field in fields if original.get(field) is not None and position.get(field) is not None):
            warnings.append("The two reads disagree on one or more marks cells. Review the source.")
            break
    # No numeric value is accepted from disagreement alone.
    return result


def read_ocr(binary: str, image: Image.Image, segmentation: str) -> str:
    buf = BytesIO()
    image.save(buf, format="PNG")
    try:
        scan = subprocess.run(
            [binary, "stdin", "stdout", "--psm", segmentation, "-l", "eng"],
            input=buf.getvalue(), capture_output=True, timeout=15, check=False,
            env={**os.environ, "OMP_THREAD_LIMIT": "1"},
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    if scan.returncode or len(scan.stdout) > 128_000:
        return ""
    return scan.stdout.decode("utf-8", errors="replace")


def corroborate_totals(data: dict, image: Image.Image, aligned: dict | None = None) -> dict:
    if os.getenv("VLM_OCR_EVIDENCE", "1") == "0":
        return data
    binary = shutil.which("tesseract")
    if not binary:
        return data
    original = read_ocr(binary, image, "6")
    scale = 2400 / max(image.size)
    contrast = ImageOps.autocontrast(image.convert("L"))
    shape = (max(1, round(scale * image.width)), max(1, round(scale * image.height)))
    enhanced = contrast.resize(shape, Image.Resampling.LANCZOS)
    alternate = read_ocr(binary, enhanced, "4")
    return apply_ocr_totals(data, original + "\n" + alternate, aligned)
