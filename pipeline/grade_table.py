"""Read the two-year CBSE scholastic grid separately from its adjacent legend."""

import re

from PIL import Image


def _projection(image, size):
    ink = image.point(lambda p: 255 if p < 120 else 0)
    return ink.resize(size, Image.Resampling.BOX).tobytes()


def _rules(profile):
    """Collapse adjacent dark pixels to the centre of each printed rule."""
    peaks = []
    for i, density in enumerate(profile):
        if density > 90:
            if not i or profile[i - 1] <= 90:
                peaks.append(i)
            elif density > profile[peaks[-1]]:
                peaks[-1] = i
    return peaks


def grade_rows(header, labels, cells):
    # The abbreviated GP must survive even when OCR damages the word Point.
    header = " ".join(header.upper().split())
    if not re.search(r"\bCL?ASS X\b.*\bFA SA GRADE GRADE \w+ \(GP\)", header):
        return []
    if re.search(r"\b(MARKS?|TOTAL|THEORY|PRACTICAL|OBTAINED)\b", header):
        return []
    names = [line.strip() for line in labels.splitlines() if line.strip()]
    values = [line.strip() for line in cells.splitlines() if line.strip()]
    if len(names) != len(values):
        return []
    rows = []
    for name, value in zip(names, values):
        label = re.fullmatch(r"(\d{3})\s+([A-Z][A-Z !.&()/\-]+)", name.upper())
        score = re.fullmatch(r"([A-D][12l]|E[12]?)[*+]*\s+(\d{1,2})", value)
        if not label or not score or int(score[2]) > 10:
            return []
        rows.append({"code": label[1], "name": label[2].replace("!", "I"),
                     "grade": score[1].replace("l", "1"), "grade_point": int(score[2]),
                     "total": None})
    if len({row["code"] for row in rows}) != len(rows):
        return []
    return rows


def read_grade_grid(source, read):
    # Search the upper-left scholastic area, excluding the conversion notes.
    w, h = source.size
    grid = source.crop((round(w * .03), round(h * .12), round(w * .68), round(h * .27))).convert("L")

    def strength(angle):
        profile = _projection(grid.rotate(angle / 10, fillcolor=255), (1, grid.height))
        return sum(v * v for v in profile if v > 80)

    # Deskew against horizontal rules before separating the stacked headings.
    angle = max(range(-20, 21), key=strength) / 10
    grid = grid.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=255)
    horizontal = _rules(_projection(grid, (1, grid.height)))
    vertical = _rules(_projection(grid, (grid.width, 1)))
    # Subject code/name, then FA, SA, Grade and GP for each of IX and X.
    if len(horizontal) < 5 or len(vertical) != 9:
        return []
    top, _, _, start, end = horizontal[:5]
    pad = max(2, round(grid.width / 240))
    if (vertical[0] <= 9 * pad or vertical[-1] - vertical[6] <= 2 * pad
            or end - start <= 2 * pad or start - top <= max(5, 2 * pad)):
        return []

    def region(left, upper, lower):
        crop = grid.crop((left + pad, upper, vertical[-1] - pad, lower))
        return read(crop.resize((crop.width * 2, crop.height * 2)))

    header = region(vertical[4], top + 3, start - 2)
    labels = grid.crop((8 * pad, start + 2, vertical[0] - pad, end - pad))
    names = read(labels.resize((labels.width * 2, labels.height * 2)))
    return grade_rows(header, names, region(vertical[6], start + 2, end - pad))
