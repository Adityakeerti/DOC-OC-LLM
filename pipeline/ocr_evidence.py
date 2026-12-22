"""Recover subject codes and corroborate totals using local OCR evidence."""

from collections import Counter, defaultdict
from io import BytesIO
import os
import re
import shutil
import subprocess

from PIL import Image, ImageOps

from .grade_table import read_grade_grid
from .numeric_table import apply_numeric_table
from .validate import _clean_numeric, marks_in_words, parse_icse_grade_marks


# Require a subject label followed by a run of short numeric component cells
# and an awarded score written both as digits and English words on the same line.
NUMBER_WORD = (
    r"zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|"
    r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred"
)
WORDS = rf"(?:{NUMBER_WORD})(?:[ -]+(?:{NUMBER_WORD})){{0,2}}"
# Recognize common OCR glyph confusions only in the score next to independently
# readable number words. A component slot may also contain a printed blank marker.
DIGIT_GLYPHS = str.maketrans({"o": "0", "q": "0", "i": "1", "l": "1",
                             "z": "2", "s": "5"})
SCORE_TOKEN = r"[0-9oqilzs]{1,3}"
COMPONENT_TOKEN = r"(?:[0-9oqilzs]{1,4}|x{2,4}|x(?:k|x){2,3}|[-.]{1,3})"
NUMERIC_CELLS = re.compile(
    rf"^\s+(?:{COMPONENT_TOKEN}\s+){{0,5}}({SCORE_TOKEN})\s+({WORDS})(?=\s|$)"
)



def normal_label(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.casefold()).split())


def corroborated_values(label: str, lines: list[str], subject_names=()) -> set[int]:
    candidates = set()
    name_pattern = re.compile(r"(?<![a-z0-9])" + re.escape(label) + r"(?![a-z0-9])")
    enclosing = [name for name in subject_names if name.endswith(" " + label)]
    for line in lines:
        # Keep digit-like tokens intact until the words check succeeds.
        normalized = " " + " ".join(re.sub(r"[^a-z0-9.+-]+", " ", line.casefold()).split())
        for name in name_pattern.finditer(normalized):
            prefix = normalized[:name.end()]
            if any(prefix.endswith(" " + longer) for longer in enclosing):
                continue
            cells = NUMERIC_CELLS.match(normalized[name.end():])
            if not cells:
                continue
            digits, words = cells.groups()
            described = marks_in_words(words)
            if described is None:
                described = parse_icse_grade_marks(words)
            if not any(ch.isdigit() for ch in digits):
                continue
            number = int(digits.translate(DIGIT_GLYPHS))
            if described == number:
                candidates.add(number)
    return candidates


def printed_codes(label: str, lines: list[str]) -> set[str]:
    # OCR can join words across a thin rule. Match the full subject between
    # the code and a score/grade cell, never a substring of another subject.
    subject = " ?".join(map(re.escape, label.split()))
    pattern = re.compile(
        r"^(?:[a-z0-9]{1,2} ){0,2}([0-9]{2,4}) " + subject
        + r" (?=[0-9]|(?:xxx|ab|absent|[a-e][12])\b)"
    )
    return {match[1] for line in lines if (match := pattern.match(line))}


def unique_rows(data: dict) -> dict[str, dict]:
    rows = data.get("subjects")
    if not isinstance(rows, list):
        return {}
    labels = Counter(normal_label(row["name"]) for row in rows if isinstance(row, dict)
                     and isinstance(row.get("name"), str))
    return {normal_label(row["name"]): row for row in rows if isinstance(row, dict)
            and isinstance(row.get("name"), str) and labels[normal_label(row["name"])] == 1}


def recover_codes(data: dict, text: str, aligned: dict | None) -> dict:
    rows = data.get("subjects")
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        return data
    lines = [normal_label(line) for line in text.splitlines()]
    names = [normal_label(str(row.get("name") or "")) for row in rows]
    # Joined words must still identify exactly one subject.
    counts = Counter(name.replace(" ", "") for name in names)
    candidates = {name: printed_codes(name, lines) for name in set(names) if len(name) >= 3}
    # Model codes can veto an OCR reading, but cannot supply a missing code.
    known = defaultdict(set)
    for row in [*rows, *unique_rows(aligned or {}).values()]:
        code = row.get("code")
        if code is not None and str(code).strip():
            known[normal_label(str(row.get("name") or ""))].add(str(code).strip())
    owners = defaultdict(set)
    for source in (known, candidates):
        for name, codes in source.items():
            for code in codes:
                owners[code].add(name)

    warnings = list(data.get("_layout_warnings", []))
    result = [dict(row) for row in rows]
    for index, (name, row) in enumerate(zip(names, result), 1):
        codes = candidates.get(name)
        if not codes or counts[name.replace(" ", "")] != 1:
            continue
        if len(codes | known[name]) != 1 or any(len(owners[code]) > 1 for code in codes):
            warnings.append(f"Subject row {index}: conflicting subject codes. Review the source.")
        elif row.get("code") is None or not str(row["code"]).strip():
            row["code"] = next(iter(codes))
    corrected = {**data, "subjects": result}
    if warnings:
        corrected["_layout_warnings"] = warnings
    return corrected


def apply_ocr_totals(data: dict, text: str, aligned: dict | None = None) -> dict:
    return recover_codes(_apply_marks(data, text), text, aligned)


def _apply_marks(data: dict, text: str) -> dict:
    subjects = data.get("subjects")
    if not isinstance(subjects, list):
        return data
    lines = text.splitlines()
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
        totals = corroborated_values(name, lines, names)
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

    if isinstance(general.get("subjects"), list):
        result["subjects"] = [dict(row) if isinstance(row, dict) else row
                              for row in general["subjects"]]
    lhs, rhs = unique_rows(result), unique_rows(aligned)
    if lhs.keys() != rhs.keys():
        warnings.append("The two reads found different subject rows. Review for missing or extra subjects.")
    # A complete, unambiguous grade-only layout can recover missing names.
    # A marks column, even if its cells are blank, rules out this path.
    if aligned.get("_grade_only") and not layout_warnings:
        rows = aligned["subjects"]
        if (len(rhs) == len(rows) and compatible_grades(general, rows)
                and all(row.get("grade") and _clean_numeric(row.get("grade_point")) is not None
                        for row in rows)):
            result["subjects"] = [{**row, "total": None} for row in rows]
            warnings.append("Used the grade and grade point columns. Verify the academic rows.")
            return result
    for name in lhs.keys() & rhs.keys():
        point = rhs[name].get("grade_point")
        if _clean_numeric(point) is not None and lhs[name].get("grade_point") is None:
            # Copy only the separate point cell, including on mixed marks tables.
            lhs[name]["grade_point"] = point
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


def compatible_grades(data, grades):
    """Do not replace independent marks, additional rows or corroborated totals."""
    rows = data.get("subjects", [])
    if not isinstance(rows, list) or len(rows) > len(grades):
        return False
    by_name = unique_rows({"subjects": grades})
    for i, row in enumerate(rows):
        if not isinstance(row, dict) or row.get("total_evidence") or row.get("printed_total_words"):
            return False
        if any(_clean_numeric(row.get(k)) is not None
               for k in ("theory", "practical", "internal_assessment", "max_marks")):
            return False
        match = by_name.get(normal_label(str(row.get("name") or "")))
        if match is None and len(rows) == len(grades):
            match = grades[i]
        if row.get("total") is None:
            continue
        if not match or _clean_numeric(row["total"]) != _clean_numeric(match.get("grade_point")):
            # The full-page reader can also misread the point digits when it
            # has put FA and SA letter grades into both component slots.
            if not all(re.fullmatch(r"[A-E][12]", str(row.get(k))) for k in ("theory", "practical")):
                return False
    return True


def corroborate_totals(data: dict, image: Image.Image, aligned: dict | None = None) -> dict:
    if os.getenv("VLM_OCR_EVIDENCE", "1") == "0":
        return data
    binary = shutil.which("tesseract")
    if not binary:
        return data
    source = image.info.get("_ocr_image", image)
    original = read_ocr(binary, source, "6")
    original = read_ocr(binary, image, "6") + "\n" + original if source is not image else original
    scale = 2400 / max(source.size)
    contrast = ImageOps.autocontrast(source.convert("L"))
    shape = (max(1, round(scale * source.width)), max(1, round(scale * source.height)))
    enhanced = contrast.resize(shape, Image.Resampling.LANCZOS)
    alternate = read_ocr(binary, enhanced, "4")
    evidence = original + "\n" + alternate
    corrected = _apply_marks(data, evidence)
    if (re.search(r"subject code and name", evidence, re.I)
            and re.search(r"grade point average|\bCGPA\b", evidence, re.I)
            and not re.search(r"\b(total marks|marks obtained|theory|practical)\b", evidence, re.I)
            and min(source.size) >= 600
            and not any("total" in row for row in unique_rows(aligned or {}).values())):
        grades = read_grade_grid(source, lambda crop: read_ocr(binary, crop, "6"))
        if grades and compatible_grades(corrected, grades) and compatible_grades(aligned or {}, grades):
            warnings = list(corrected.get("_layout_warnings", []))
            warnings.append("Read Class X grades and grade points from the scholastic grid. Verify the rows.")
            return {**corrected, "subjects": grades, "_layout_warnings": warnings}
    rows = corrected.get("subjects")
    if isinstance(rows, list) and any(
        isinstance(row, dict) and (_clean_numeric(str(row.get("total")).partition("/")[0]) or 0) > 200
        and not row.get("total_evidence") for row in rows
    ):
        # Some state tables put the printed grand total to the right of every
        # subject. Re-read the score cells without the surrounding page clutter.
        width, height = source.size
        extra = []
        for top, bottom in ((.46, .73), (.52, .81)):
            crop = source.crop((round(width * .03), round(height * top),
                                round(width * .97), round(height * bottom)))
            size = (1200, max(1, round(1200 * crop.height / max(crop.width, 1))))
            extra.append(read_ocr(binary, crop.resize(size, Image.Resampling.LANCZOS), "6"))
        evidence += "\n" + "\n".join(extra)
        corrected = _apply_marks(data, evidence)
    board = str(data.get("board") or "").casefold()
    if not re.search(r"haryana|हरियाणा|bseh|uttar pradesh|upmsp|उत्तर प्रदेश|high school and intermediate", board):
        return recover_codes(corrected, evidence, aligned)

    # Isolate horizontal text rows from the certificate header and decorative footer.
    width, height = source.size
    views = [(original,), (alternate,)]
    for top, bottom in ((0.46, 0.73), (0.52, 0.81), (0.48, 0.81)):
        region = source.crop((round(width * .03), round(height * top),
                              round(width * .97), round(height * bottom)))
        if min(region.size) < 2:
            continue
        crop_width = 1200
        size = (crop_width, max(1, round(crop_width * region.height / region.width)))
        color = region.resize(size, Image.Resampling.LANCZOS)
        gray = ImageOps.autocontrast(region.convert("L")).resize(size, Image.Resampling.LANCZOS)
        versions = [read_ocr(binary, color, "6"), read_ocr(binary, gray, "6")]
        if re.search(r"uttar pradesh|upmsp|उत्तर प्रदेश|high school and intermediate", board):
            # A monochrome view can separate faint ink from a patterned background.
            wide = ImageOps.autocontrast(region.convert("L")).resize(
                (1900, max(1, round(1900 * region.height / region.width))), Image.Resampling.LANCZOS
            )
            versions.append(read_ocr(binary, wide.point(lambda px: 255 if px >= 180 else 0), "6"))
        views.append(tuple(versions))
    # Include the existing table crops before deciding whether a code is unique.
    evidence += "\n" + "\n".join(text for view in views[2:] for text in view)
    return recover_codes(apply_numeric_table(corrected, views), evidence, aligned)
