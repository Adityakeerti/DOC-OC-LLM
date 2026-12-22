"""Conservative OCR evidence for state-board tables that print numeric marks only."""

from collections import defaultdict
import re

_HARYANA_HEADER = re.compile(r"\b(?:h|th|theory)\s+(?:pr|practical)\s+total\s+(?:th|theory)\s+(?:pr|practical)\b")
_UP_HEADER = re.compile(r"\bsubject\b.{0,110}\bmax(?:imum)?\s+marks\b.{0,150}\btheory\b.{0,110}\btotal\b")
_DIGITS = str.maketrans({"o": "0", "q": "0", "i": "1", "l": "1", "z": "2", "s": "5"})
_TOKEN = r"[0-9oqilzs]"
_SCORE = rf"({_TOKEN}{{3}})"
_LABEL = r"([a-z][a-z -]{2,52}?)"
_UP = re.compile(rf"^\s*{_LABEL}\s+(\d{{2,3}})\s+{_SCORE}\s+{_SCORE}\s+{_SCORE}(?=\s|[a-z]|$)")
_HARYANA = re.compile(rf"^\s*(?:[0-9]{{1,2}}\s+)?{_LABEL}\s+{_SCORE}\s+{_SCORE}\s+{_SCORE}(?=\s|$)")
_HARYANA_BLANK = re.compile(rf"^\s*(?:[0-9]{{1,2}}\s+)?{_LABEL}\s+{_SCORE}\s+(?:[. -]*\s+)?{_SCORE}\s+100\b")


def clean_line(line):
    return " ".join(re.sub(r"[^a-z0-9.+-]+", " ", line.casefold()).split())


def score(token):
    return int(token.translate(_DIGITS)) if any(ch.isdigit() for ch in token) else None


def detect_layout(text: str) -> str | None:
    source = " ".join(clean_line(line).replace(".", " ") for line in text.splitlines())
    up = bool(_UP_HEADER.search(" ".join(source.split())))
    haryana = bool(_HARYANA_HEADER.search(" ".join(source.split())))
    return None if up == haryana else ("up" if up else "haryana")


def parse_numeric_table(text: str, layout: str | None = None) -> dict[str, tuple[int, int | None, int, int | None]]:
    layout = layout or detect_layout(text)
    if layout is None:
        return {}
    up = layout == "up"
    pattern = _UP if up else _HARYANA
    lines = [clean_line(line) for line in text.splitlines()]
    rows = defaultdict(set)
    for line in lines:
        match = pattern.match(line)
        maximum = None
        if match:
            name, *tokens = match.groups()
            if up:
                maximum = int(tokens.pop(0))
            theory, practical, total = map(score, tokens)
            if None in (theory, practical, total) or theory + practical != total:
                match = None
        if match is None:
            if up or not (blank := _HARYANA_BLANK.match(line)):
                continue
            name, printed_theory, printed_total = blank.groups()
            theory, total = score(printed_theory), score(printed_total)
            if theory is None or total != theory:
                continue
            practical = None
        if not 0 <= total <= (maximum if maximum is not None else 100):
            continue
        rows[name.strip()].add((theory, practical, total, maximum))
    return {name: next(iter(values)) for name, values in rows.items() if len(values) == 1}


def apply_numeric_table(data: dict, views: list[tuple[str, ...]]) -> dict:
    found = defaultdict(set)
    for versions in views:
        layouts = {layout for view in versions if (layout := detect_layout(view))}
        if len(layouts) != 1:
            continue
        layout = next(iter(layouts))
        for view in versions:
            for name, values in parse_numeric_table(view, layout).items():
                found[name].add(values)
    parsed = {name: next(iter(seen)) for name, seen in found.items() if len(seen) == 1}
    rows = data.get("subjects")
    if len(parsed) < 3 or not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        return data
    result = {**data, "subjects": [dict(row) for row in rows]}
    warnings = list(data.get("_layout_warnings", []))
    used = set()
    aliases = {}
    for index, row in enumerate(result["subjects"]):
        name = clean_line(str(row.get("name") or ""))
        possible = [candidate for candidate in parsed
                    if candidate == name or len(name) >= 4 and candidate.startswith(name + " ")]
        if len(possible) == 1:
            aliases[index] = possible[0]
    if len(set(aliases.values())) < 2:
        return data
    for index, row in enumerate(result["subjects"]):
        printed = aliases.get(index)
        if printed is None or printed in used or row.get("assessment_status"):
            continue
        if str(row.get("total") or "").strip().upper() in {"AB", "ABSENT", "EX", "EXEMPT", "EXEMPTED"}:
            # Avoid both changing the assessment and adding the row as a new subject.
            used.add(printed)
            continue
        used.add(printed)
        if row.get("total_evidence"):
            continue
        theory, practical, total, maximum = parsed[printed]
        row.update(name=printed.upper(), theory=theory, practical=practical, total=total,
                   total_evidence="local_ocr_numeric_columns")
        if maximum is not None:
            row["max_marks"] = maximum
    # A missing row can be added only for a layout with enough other matching labels.
    if len(used) >= 2:
        for name in parsed:
            if name in used:
                continue
            theory, practical, total, maximum = parsed[name]
            result["subjects"].append({"name":name.upper(), "theory":theory, "practical":practical,
                                       "total":total, "max_marks":maximum,
                                       "total_evidence":"local_ocr_numeric_columns"})
    if not used:
        return data
    result["_layout_warnings"] = warnings + ["Printed numeric columns and row arithmetic corroborated some marks. Review the table before import."]
    return result
