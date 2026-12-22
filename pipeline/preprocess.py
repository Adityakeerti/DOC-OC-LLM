"""Bounded single-page rendering and photo normalization for the marksheet pipeline."""

import math
import re
from pathlib import Path
from PIL import Image, ImageOps


# ── Config ────────────────────────────────────────────────────────────────────

MAX_DIMENSION = 1600
MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_IMAGE_PIXELS = 40_000_000
MAX_PDF_RENDER_SIDE = 3200


class InputTooLarge(ValueError):
    """The upload exceeds a byte or pixel budget."""


class UnsupportedFile(ValueError):
    """The uploaded data is not a supported document format."""


def pdf_to_image(pdf_path: str, page_number: int | None = None) -> Image.Image:
    """Render one selected page. Auto selection skips blank cover pages."""
    import pymupdf

    with pymupdf.open(pdf_path) as doc:
        if not doc.is_pdf or doc.needs_pass or not doc.page_count:
            raise ValueError("Expected a readable PDF")
        if page_number is not None and not 1 <= page_number <= len(doc):
            raise ValueError("Page number outside document")
        # Limit work on untrusted uploads. Additional pages can be selected explicitly.
        indices = [page_number - 1] if page_number else range(min(len(doc), 3))
        for index in indices:
            page = doc.load_page(index)
            width, height = page.rect.width, page.rect.height
            longest = max(width, height)
            if min(width, height) <= 0 or not math.isfinite(longest) or longest > 14400:
                raise InputTooLarge
            scale = min(2.5, MAX_PDF_RENDER_SIDE / longest)
            pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale))
            image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
            if all(low == high for low, high in image.getextrema()):
                continue
            # Keep optional text local. A damaged text layer must not prevent visual extraction.
            try:
                text = page.get_text("text", sort=True)
            except (ValueError, RuntimeError):
                text = ""
            if text.strip() and len(text) <= 100_000:
                image.info["_pdf_lines"] = tuple(" ".join(line.upper().split()) for line in text.splitlines())
            image.info["pdf_page"] = index + 1
            image.info["pdf_page_count"] = len(doc)
            return image
        raise ValueError("No visible content on the selected PDF pages")


def evidence_warnings(lines: tuple[str, ...], record) -> list[str]:
    """Compare untrusted PDF text with the result. Never replace scores or identity fields."""
    if not lines:
        return []
    warnings = []
    flat_text = " ".join(lines)
    student = record.student_info
    # An incomplete or decorative text layer may have no student details at all.
    # Anchor name checks to an independently matching, sufficiently specific identifier.
    roll = (student.roll_no or "").strip().upper()
    name = " ".join((student.name or "").upper().split())
    if len(roll) >= 6 and roll in flat_text and name and name not in flat_text:
        warnings.append("Candidate name not confirmed by the PDF text. Check the original spelling.")
    for index, subject in enumerate(record.subjects, start=1):
        label = " ".join(subject.name.upper().split())
        if not label or subject.total is None:
            continue
        # Only compare an unambiguous row with a matching subject label, optional code
        # and three numeric columns consistent with a theory/practical/total layout.
        pattern = re.compile(r"^(?:[0-9]{1,4} )?" + re.escape(label) +
                             r" ([0-9]{1,3}) ([0-9]{1,3}) ([0-9]{1,3})(?: |$)")
        matches = [match for line in lines if (match := pattern.match(line))]
        if len(matches) != 1:
            continue
        values = tuple(map(int, matches[0].groups()))
        if values[0] + values[1] != values[2]:
            continue
        actual = (subject.theory, subject.practical, subject.total)
        if any(a is not None and a != b for a, b in zip(actual, values)):
            warnings.append(f"Subject row {index} conflicts with the PDF text. Review its marks.")
    return warnings


def page_warnings(image: Image.Image) -> list[str]:
    count = image.info.get("pdf_page_count", 1)
    if count > 1:
        return [f"Only PDF page {image.info['pdf_page']} of {count} was read. "
                "Review other pages separately before using the result."]
    if not image.info.get("pdf_page") and max(image.size) < 900:
        return ["Low-resolution image. Check small print, identifiers and marks against the original."]
    return []


def _prepare_photo(image: Image.Image) -> Image.Image:
    if image.width * image.height > MAX_IMAGE_PIXELS:
        raise InputTooLarge
    image = ImageOps.exif_transpose(image)
    if "A" in image.getbands() or "transparency" in image.info:
        rgba = image.convert("RGBA")
        background = Image.new("RGB", image.size, "white")
        background.paste(rgba, mask=rgba.getchannel("A"))
        return background
    return image.convert("RGB")


def load_image(path: str, page_number: int | None = None) -> Image.Image:
    """Decode only supported formats and check dimensions before pixel allocation."""
    if Path(path).stat().st_size > MAX_FILE_BYTES:
        raise InputTooLarge
    with open(path, "rb") as source:
        if source.read(5) == b"%PDF-":
            return pdf_to_image(path, page_number)
    if page_number not in (None, 1):
        raise ValueError("Photographs have only one page")
    try:
        with Image.open(path) as image:
            if image.format not in {"JPEG", "PNG", "WEBP"}:
                raise UnsupportedFile
            return _prepare_photo(image)
    except Image.DecompressionBombError as exc:
        raise InputTooLarge from exc


# ── Resizing ──────────────────────────────────────────────────────────────────

def resize(image: Image.Image, max_dim: int = MAX_DIMENSION) -> Image.Image:
    """Shrink image proportionally so the largest side ≤ max_dim pixels."""
    width, height = image.size

    # Already small enough — return as-is
    if max(width, height) <= max_dim:
        return image

    scale = max_dim / max(width, height)
    new_size = (max(1, int(width * scale)), max(1, int(height * scale)))

    return image.resize(new_size, Image.LANCZOS)


# ── Main Pipeline ─────────────────────────────────────────────────────────────

def prepare(input_data, *, page_number: int | None = None) -> Image.Image:
    """
    Full preprocessing: load file/image → fix orientation → resize.

    Args:
        input_data: Path to image/PDF file (str/Path) or PIL Image object

    Returns:
        Clean PIL Image ready for VLM extraction
    """
    if isinstance(input_data, Image.Image):
        image = _prepare_photo(input_data)
    else:
        image = load_image(str(input_data), page_number)
    prepared = resize(image)
    if prepared is not image:
        # Keep extra resolution for local OCR without enlarging the model request.
        prepared.info["_ocr_image"] = resize(image, max_dim=2600)
    return prepared

