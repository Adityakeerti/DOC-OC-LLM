"""
preprocess.py — Prepare marksheet images for VLM extraction.

Handles three things:
  1. PDF → JPG conversion (renders first page at high resolution)
  2. EXIF auto-orientation (fixes rotated phone photos)
  3. Proportional resize (max 1600px, keeps text sharp)

No destructive operations — no cropping, no color changes, no filters.
The VLM works best with the original, clean image.
"""

import math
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


def pdf_to_image(pdf_path: str) -> Image.Image:
    """Render PDF page one within a fixed pixel budget."""
    import pymupdf

    with pymupdf.open(pdf_path) as doc:
        if not doc.is_pdf or doc.needs_pass or not doc.page_count:
            raise ValueError("Expected a readable PDF")
        page = doc.load_page(0)
        width, height = page.rect.width, page.rect.height
        longest = max(width, height)
        if min(width, height) <= 0 or not math.isfinite(longest) or longest > 14400:
            raise InputTooLarge
        scale = min(2.5, MAX_PDF_RENDER_SIDE / longest)
        pixmap = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale))
        return Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)


def _prepare_photo(image: Image.Image) -> Image.Image:
    if image.width * image.height > MAX_IMAGE_PIXELS:
        raise InputTooLarge
    return ImageOps.exif_transpose(image).convert("RGB")


def load_image(path: str) -> Image.Image:
    """Decode only supported formats and check dimensions before pixel allocation."""
    if Path(path).stat().st_size > MAX_FILE_BYTES:
        raise InputTooLarge
    if path.lower().endswith(".pdf"):
        return pdf_to_image(path)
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

def prepare(input_data) -> Image.Image:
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
        image = load_image(str(input_data))
    return resize(image)

