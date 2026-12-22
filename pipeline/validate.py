"""
validate.py — Validate and clean marksheet data from the VLM.

Uses Pydantic for type-safe schemas and adds arithmetic sanity checks
(theory + practical should equal total marks).

This catches VLM mistakes before the data reaches the user.
"""

from datetime import date
import math
import re
from typing import Optional
from pydantic import BaseModel, field_validator


# ── Coercion Helper ───────────────────────────────────────────────────────────

_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)")
_MISSING = {"", "-", "–", "—", "NULL", "NONE", "N/A", "NA", "XXX"}
_ABSENCE = {"AB", "ABSENT", "EX", "EXEMPT", "EXEMPTED"}


def _clean_numeric(value) -> Optional[float]:
    """Parse a single decimal without guessing which characters were digits."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, str) and not _NUMBER.fullmatch(value.strip()):
        return None
    if not isinstance(value, (str, float, int)):
        return None
    try:
        number = float(value)
    except (ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def normalize_marks(raw_data: dict) -> tuple[dict, list[str]]:
    data = dict(raw_data)
    notices = []
    original_rows = data.get("subjects")
    if isinstance(original_rows, list):
        data["subjects"] = []
        for i, raw_row in enumerate(original_rows, 1):
            if not isinstance(raw_row, dict):
                data["subjects"].append(raw_row)
                continue
            row = dict(raw_row)
            clean_fields(row, ("total", "max_marks", "theory", "practical", "internal_assessment", "credits"),
                         "total", "max_marks", f"Subject row {i}", notices)
            words = row.get("printed_total_words")
            word_total = marks_in_words(words)
            if word_total is None:
                word_total = parse_icse_grade_marks(words) if isinstance(words, str) else None
            if word_total is not None:
                original_total = raw_row.get("total")
                absent = str(original_total).strip().upper() in _ABSENCE
                if row["total"] is None and not absent:
                    row["total"] = word_total
                elif row["total"] != word_total:
                    notices.append(f"Subject row {i}: printed marks in words disagree with the score cell.")
            data["subjects"].append(row)
    if isinstance(data.get("result"), dict):
        result = data["result"] = dict(data["result"])
        clean_fields(result, ("total_obtained", "maximum_marks"), "total_obtained", "maximum_marks",
                     "Overall result", notices)
    return data, notices


_SMALL_MARKS = dict(zip(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(),
    range(20),
))
_TENS = dict(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), range(20, 100, 10)))


def marks_in_words(value):
    if not isinstance(value, str):
        return None
    words = re.split(r"[ -]+", value.strip().lower())
    if words == ["one", "hundred"]:
        return 100.0
    if len(words) == 1:
        return _SMALL_MARKS.get(words[0], _TENS.get(words[0]))
    if len(words) == 2 and words[0] in _TENS and words[1] in _SMALL_MARKS:
        unit = _SMALL_MARKS[words[1]]
        if 1 <= unit <= 9:
            return _TENS[words[0]] + unit
    return None


def clean_fields(row, fields, total, maximum, label, notices):
    value = row.get(total)
    if isinstance(value, str) and value.count("/") == 1:
        numerator, denominator = map(_clean_numeric, value.split("/"))
        if numerator is not None and denominator is not None and denominator > 0:
            row[total] = numerator
            if row.get(maximum) is None or str(row.get(maximum)).strip().upper() in _MISSING:
                row[maximum] = denominator
            elif _clean_numeric(row[maximum]) != denominator:
                notices.append(f"{label}: conflicting maxima in score fraction and maximum column.")
    for field in fields:
        original = row.get(field)
        token = original.strip().upper() if isinstance(original, str) else None
        if token in _ABSENCE and "assessment_status" not in row and total == "total":
            row["assessment_status"] = token
        elif token in _ABSENCE and total == "total" and not row.get("assessment_status"):
            row["assessment_status"] = token
        row[field] = _clean_numeric(original)
        if row[field] is None and field == "total":
            row[field] = marks_in_words(original)
        if original is not None and token not in _MISSING | _ABSENCE and row[field] is None:
            notices.append(f"{label}: unreadable or invalid {field.replace('_', ' ')}. Verify the source.")


# ── Schema Models ─────────────────────────────────────────────────────────────

class Subject(BaseModel):
    """One subject row from the marksheet."""
    name: str = ""
    theory: Optional[float] = None
    practical: Optional[float] = None
    total: Optional[float] = None
    max_marks: Optional[float] = None
    grade: Optional[str] = None
    grade_point: Optional[float] = None
    code: Optional[str] = None
    printed_total_words: Optional[str] = None
    total_evidence: Optional[str] = None
    internal_assessment: Optional[float] = None
    assessment_status: Optional[str] = None
    category: Optional[str] = None
    credits: Optional[float] = None
    term: Optional[str] = None

    @field_validator("theory", "practical", "internal_assessment", "credits", "grade_point", "total", "max_marks", mode="before")
    @classmethod
    def coerce_marks(cls, v):
        return _clean_numeric(v)


class StudentInfo(BaseModel):
    """Student details from the top section of the marksheet."""
    name: Optional[str] = None
    roll_no: Optional[str] = None
    father_name: Optional[str] = None
    mother_name: Optional[str] = None
    school_name: Optional[str] = None
    dob: Optional[str] = None
    enrollment_no: Optional[str] = None
    unique_id: Optional[str] = None
    index_no: Optional[str] = None

    @field_validator("name", "father_name", "mother_name", mode="before")
    @classmethod
    def clean_name_prefixes(cls, v):
        if not v or not isinstance(v, str):
            return v
        s = v.strip()
        s = re.sub(r"^(Mr\.?|Mrs\.?|Smt\.?|Shri\.?|Master\.?|Km\.?|Miss\.?)\s+", "", s, flags=re.IGNORECASE).strip()
        return s

    @field_validator("roll_no", mode="before")
    @classmethod
    def clean_roll_no(cls, v):
        if not v or not isinstance(v, str):
            return v
        s = v.strip()
        s = re.sub(r"^(?:Unique\s*ID\s*:?|Roll\s*No\.?\s*:?|Reg\.?\s*No\.?\s*:?|Index\s*No\.?\s*:?)\s*", "", s, flags=re.IGNORECASE).strip()
        return s


class Result(BaseModel):
    """Overall result summary from the bottom of the marksheet."""
    total_obtained: Optional[float] = None
    maximum_marks: Optional[float] = None
    percentage: Optional[str] = None
    status: Optional[str] = None
    cgpa: Optional[str] = None
    counting_rule: Optional[str] = None

    @field_validator("total_obtained", "maximum_marks", mode="before")
    @classmethod
    def coerce_result_marks(cls, v):
        return _clean_numeric(v)

    @field_validator("percentage", mode="before")
    @classmethod
    def coerce_percentage(cls, v):
        if v is None:
            return None
        return str(v).strip() or None

    @field_validator("status")
    @classmethod
    def normalize_status(cls, v):
        """Standardize status to PASS / FAIL / COMPARTMENT."""
        if not v:
            return v
        v = v.strip().upper()
        return {
            "PASSED": "PASS", "PASS CERTIFICATE AWARDED": "PASS",
            "FAILED": "FAIL", "NOT PASSED": "FAIL", "DID NOT PASS": "FAIL",
            "COMP": "COMPARTMENT", "COMPT": "COMPARTMENT",
            "QUALIFIED FOR ADMISSION TO HIGHER CLASSES": "QUALIFIED",
        }.get(v, v or None)


class Calculation(BaseModel):
    """A separate arithmetic check, never a claim about the official score."""
    basis: str
    total_obtained: float
    maximum_marks: Optional[float] = None
    percentage: Optional[str] = None


class Marksheet(BaseModel):
    """Complete marksheet extraction — the final output schema."""
    board: Optional[str] = None
    examination: Optional[str] = None
    student_info: StudentInfo = StudentInfo()
    subjects: list[Subject] = []
    result: Result = Result()
    calculated: Optional[Calculation] = None


# ── ICSE Sub-Paper & Grade Reconciliation ──────────────────────────────────

ICSE_DIGIT_WORDS = {
    "ZERO": 0, "ONE": 1, "TWO": 2, "THREE": 3, "FOUR": 4,
    "FIVE": 5, "SIX": 6, "SEVEN": 7, "EIGHT": 8, "NINE": 9
}

def parse_icse_grade_marks(grade_str: Optional[str]) -> Optional[float]:
    """Parse ICSE percentage words from grade column (e.g. 'EIGHT SIX' -> 86.0, 'NINE ONE' -> 91.0)."""
    if not grade_str:
        return None
    tokens = grade_str.upper().split()
    if len(tokens) == 2 and all(word in ICSE_DIGIT_WORDS for word in tokens):
        return float(ICSE_DIGIT_WORDS[tokens[0]] * 10 + ICSE_DIGIT_WORDS[tokens[1]])
    return None

def reconcile_board_identity(marksheet: Marksheet) -> list[str]:
    """Flag explicit conflicts between issuing board and examination title."""
    state_aliases = {
        "Uttar Pradesh": r"\b(?:uttar pradesh|u\.?p\.? board|upmsp)\b",
        "Uttarakhand": r"\b(?:uttarakhand|ubse)\b",
        "Haryana": r"\b(?:haryana|bseh)\b",
        "Karnataka": r"\b(?:karnataka|kseeb|kseab)\b",
    }
    def identify(text):
        return {state for state, pattern in state_aliases.items() if re.search(pattern, text or "", re.I)}
    board = identify(marksheet.board)
    exam = identify(marksheet.examination)
    if board and exam and board.isdisjoint(exam):
        return ["Issuing board and examination title name different states. Check the document header."]
    if not marksheet.board and exam:
        return ["Issuing board is missing. Confirm the authority in the document header."]
    return []


def is_icse_class_x(marksheet: Marksheet) -> bool:
    text = f"{marksheet.board or ''} {marksheet.examination or ''}"
    if re.search(r"\b(?:XII|12(?:TH)?|ISC|INDIAN SCHOOL CERTIFICATE|SENIOR SECONDARY)\b", text, re.I):
        return False
    if re.search(r"\b(?:ICSE|INDIAN CERTIFICATE OF SECONDARY EDUCATION)\b", text, re.I):
        return True
    return bool(re.search(r"\b(?:CISCE|COUNCIL FOR THE INDIAN SCHOOL)\b", text, re.I)
                and re.search(r"\b(?:CLASS\s+(?:X|10)|10TH)\b", text, re.I))


def reconcile_icse_subjects(marksheet: Marksheet) -> list[str]:
    """Keep printed Class X subject totals and flag ambiguous component papers."""
    warnings = []
    if not is_icse_class_x(marksheet):
        return warnings
    ICSE_SUB_PAPERS = {
        "ENGLISH LANGUAGE": "ENGLISH",
        "LITERATURE IN ENGLISH": "ENGLISH",
        "HISTORY & CIVICS": "HISTORY, CIVICS & GEOGRAPHY",
        "GEOGRAPHY": "HISTORY, CIVICS & GEOGRAPHY",
        "PHYSICS": "SCIENCE",
        "CHEMISTRY": "SCIENCE",
        "BIOLOGY": "SCIENCE",
    }
    def key(name: str) -> str:
        return " ".join(name.strip().upper().replace(",", "").replace(" AND ", " & ").split())

    parent_keys = {key(s.name) for s in marksheet.subjects if s.total is not None}
    cleaned_subjects = []
    for s in marksheet.subjects:
        name_upper = key(s.name)
        parent = ICSE_SUB_PAPERS.get(name_upper)
        if parent and key(parent) in parent_keys:
            warnings.append(f"{s.name}: component paper listed under the printed {parent} row.")
            continue
        if parent:
            s.category = s.category or "component"
            warnings.append(f"{s.name}: missing confirmed parent subject {parent}. Check the layout.")

        if s.theory is not None or s.practical is not None:
            warnings.append(f"{s.name}: unexpected component values on ICSE. Check the printed columns.")
        cleaned_subjects.append(s)

    marksheet.subjects = cleaned_subjects
    return warnings


# ── Arithmetic Checks ─────────────────────────────────────────────────────────

def component_conflict(subject: Subject) -> bool:
    components = [v for v in (subject.theory, subject.practical, subject.internal_assessment)
                  if v is not None]
    return (subject.total is not None and bool(components)
            and (sum(components) > subject.total + 1e-6
                 or len(components) > 1 and abs(sum(components) - subject.total) > 1e-6))


def check_arithmetic(marksheet: Marksheet) -> list[str]:
    """
    Verify that theory + practical = total for each subject.
    Filters out bogus header rows and auto-reconciles missing practical/IA marks.
    """
    warnings = []
    headers = {"ADDITIONAL SUBJECT", "ADDITIONAL", "COMPULSORY", "ELECTIVE",
               "INTERNAL ASSESSMENT", "OVERALL RESULT", "RESULT"}
    absent = {"AB", "ABSENT", "EX", "EXEMPT", "EXEMPTED"}
    kept = []
    for subject in marksheet.subjects:
        name = subject.name.strip().upper()
        values = (subject.theory, subject.practical, subject.internal_assessment,
                  subject.total, subject.max_marks, subject.grade, subject.grade_point, subject.assessment_status)
        if name in headers and all(value is None for value in values):
            continue
        if (subject.grade or "").strip().upper() in absent and not subject.assessment_status:
            subject.assessment_status = subject.grade.strip().upper()
        kept.append(subject)
    marksheet.subjects = kept

    # 2. Arithmetic reconciliation
    for subj in marksheet.subjects:

        if subj.total is None and (subj.theory is not None or subj.practical is not None or subj.internal_assessment is not None):
            warnings.append(f"{subj.name}: subject total is missing. Check the source row.")

        if component_conflict(subj):
            warnings.append(f"{subj.name}: component marks disagree with the total. Check each column.")

    return warnings


def check_identity(marksheet: Marksheet) -> list[str]:
    student = marksheet.student_info
    warnings = []
    for field in ("name", "mother_name", "father_name"):
        text = getattr(student, field)
        if text and (any(ch.isdigit() for ch in text) or not any(ch.isalpha() for ch in text)):
            warnings.append(f"Check the printed {field.replace('_', ' ')}.")
    if student.mother_name and student.father_name and student.mother_name.casefold() == student.father_name.casefold():
        warnings.append("The two parent names are identical. Check both labels.")
    if student.dob:
        text = student.dob.strip()
        match = re.fullmatch(r"(\d{1,2})[./-](\d{1,2})[./-](\d{4})", text)
        try:
            if match:
                date(int(match[3]), int(match[2]), int(match[1]))
            elif re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
                date.fromisoformat(text)
            else:
                warnings.append("Date of birth format needs review against the document.")
        except ValueError:
            warnings.append("Date of birth is not a valid calendar date.")
    board = marksheet.board or ""
    exam = marksheet.examination or ""
    if re.search(r"\bCBSE\b|CENTRAL BOARD OF SECONDARY EDUCATION", board, re.I):
        year = re.findall(r"\b(?:19|20)\d{2}\b", exam)
        if student.roll_no and (not re.fullmatch(r"[0-9]{7,8}", student.roll_no)
                                or year and int(year[-1]) >= 2020 and len(student.roll_no) != 8):
            warnings.append("CBSE roll number format needs review against the printed ID.")
    if re.search(r"\b(?:CISCE|ICSE|ISC)\b|COUNCIL FOR THE INDIAN SCHOOL", f"{board} {exam}", re.I):
        if student.roll_no and re.fullmatch(r"(?:No\.?\s*)?[A-Z]{1,3}\s*\d{6,9}", student.roll_no, re.I):
            warnings.append("Roll number resembles a certificate serial. Check the printed Unique ID and Index Number.")
        if student.unique_id and not re.fullmatch(r"\d{7}", student.unique_id):
            warnings.append("CISCE Unique ID format needs review.")
    for i, subject in enumerate(marksheet.subjects, 1):
        if subject.total is not None and subject.grade and subject.grade.strip().upper() in _ABSENCE:
            warnings.append(f"Subject row {i}: a numeric score conflicts with its absence or exemption grade.")
    return warnings


def invalid_range(subject: Subject) -> bool:
    maximum = subject.max_marks
    values = (subject.theory, subject.practical, subject.internal_assessment, subject.total)
    return (maximum is not None and (not math.isfinite(maximum) or maximum <= 0)
            or any(v is not None and (not math.isfinite(v) or v < 0 or maximum is not None and v > maximum)
                   for v in values))


def repeated_score_column(subjects: list[Subject], result: Result) -> Optional[str]:
    if len({s.name.strip().casefold() for s in subjects if s.name.strip()}) < 3:
        return None
    pairs = {(s.total, s.max_marks) for s in subjects}
    if len(pairs) != 1:
        return None
    score, maximum = next(iter(pairs))
    if score is None or maximum is None or score <= 0:
        return None
    if (score, maximum) == (result.total_obtained, result.maximum_marks):
        return "Every subject repeats the printed grand total and maximum. Check the score columns."
    if score > 200 and maximum > 200:
        return "Every subject repeats the same unusually high score and maximum. Check for a copied grand total."
    grades = {s.grade.strip().casefold() for s in subjects if s.grade and s.grade.strip()}
    if score == maximum and len(grades) > 1:
        return "Every subject score equals its maximum but the grades differ. Check the score columns."
    return None


def reconcile_aggregate_results(marksheet: Marksheet) -> list[str]:
    """
    Cross-check printed results without filling in absent fields.
    """
    warnings = []
    invalid = [f"{s.name}: mark outside valid range or invalid maximum."
               for s in marksheet.subjects if invalid_range(s)]
    if invalid:
        return invalid
    seen = set()
    for subject in marksheet.subjects:
        name = re.sub(r"\W+", "", subject.name.casefold())
        if not name:
            return ["An unnamed subject row prevents an aggregate check."]
        key = (name, (subject.term or "").strip().casefold())
        if key in seen:
            return ["Duplicate subject rows prevent an aggregate check."]
        seen.add(key)
    if any(component_conflict(s) for s in marksheet.subjects):
        return warnings
    if any((s.category or "").lower() == "component" for s in marksheet.subjects):
        return ["Unresolved component papers prevent an aggregate check."]
    rule = re.sub(r"[-_\s]+", " ", marksheet.result.counting_rule or "").lower().strip()
    best_five = bool(re.fullmatch(r"best (?:of )?(?:5|five)(?: subjects)?", rule))
    if rule and not best_five and rule not in {"all", "all subjects", "compulsory", "main"}:
        return ["Unrecognized counting rule. Verify the aggregate manually."]
    academic_subjs = []
    for subject in marksheet.subjects:
        category = (subject.category or "").strip().lower()
        if category in {"non-academic", "co-scholastic", "internal assessment", "grade only"}:
            continue
        if category in {"additional", "additional subject", "optional"} and not best_five and rule not in {"all", "all subjects"}:
            warnings.append(f"{subject.name} excluded from the arithmetic check. Verify optional subject rules.")
            continue
        if subject.total is None:
            return warnings + ["Incomplete or grade-only rows. Verify the aggregate manually."]
        academic_subjs.append(subject)
    if not academic_subjs:
        return warnings
    basis = "sum of included rows"
    if best_five:
        if len(academic_subjs) < 5 or len({s.max_marks for s in academic_subjs}) > 1:
            return ["Best five needs at least five comparable subjects. Check maxima and missing rows."]
        academic_subjs = sorted(academic_subjs, key=lambda s: s.total, reverse=True)[:5]
        basis = "best five by total"
    repeated = repeated_score_column(academic_subjs, marksheet.result)
    if repeated:
        return warnings + [repeated]
    sum_obtained = sum(s.total for s in academic_subjs)
    sum_max = None
    if all(s.max_marks is not None for s in academic_subjs):
        sum_max = sum(s.max_marks for s in academic_subjs)

    curr_total = marksheet.result.total_obtained
    if curr_total is not None and abs(curr_total - sum_obtained) > 1e-6:
        warnings.append(f"Printed grand total {curr_total:g} differs from the subject sum {sum_obtained:g}. Review counting rules and rows.")
    if sum_max is not None and marksheet.result.maximum_marks is not None and marksheet.result.maximum_marks != sum_max:
        warnings.append("Printed maximum differs from the sum of subject maxima.")

    marksheet.calculated = Calculation(
        basis=basis, total_obtained=sum_obtained, maximum_marks=sum_max,
        percentage=f"{round(sum_obtained * 100 / sum_max, 2)}%" if sum_max and sum_obtained <= sum_max else None,
    )
    return warnings


def verify_result(result: Result) -> list[str]:
    warnings = []
    obtained, maximum = result.total_obtained, result.maximum_marks
    if ((obtained is not None and (not math.isfinite(obtained) or obtained < 0))
            or maximum is not None and (not math.isfinite(maximum) or maximum <= 0
                                        or obtained is not None and obtained > maximum)):
        warnings.append("Overall marks or maximum outside the valid range.")
    if result.percentage is not None:
        match = re.fullmatch(r"([0-9]+(?:[.][0-9]+)?)\s*%?", result.percentage)
        if not match or float(match[1]) > 100:
            warnings.append("Invalid percentage. Check the printed result.")
            result.percentage = None
        else:
            value = float(match[1])
            result.percentage = match[1] + "%"
            if maximum and obtained is not None and abs(value - obtained * 100 / maximum) > 0.01:
                warnings.append("Percentage disagrees with the printed overall marks.")
    return warnings


# ── Main Validation ───────────────────────────────────────────────────────────

def validate(raw_data: dict) -> tuple[Marksheet, list[str]]:
    """
    Validate raw VLM output and return a clean Marksheet + warnings.

    Args:
        raw_data: dict from the VLM's JSON response

    Returns:
        (marksheet, warnings) — validated Pydantic model + any issues found
    """
    # Pydantic handles type coercion, missing fields, and structure validation
    if not isinstance(raw_data, dict):
        raise ValueError("Extraction must be a JSON object.")
    raw_data = raw_data.copy()
    layout_warnings = raw_data.pop("_layout_warnings", [])
    normalized, numeric_warnings = normalize_marks(raw_data)
    mark_conflicts = bool(numeric_warnings)
    marksheet = Marksheet.model_validate(normalized)
    marksheet.calculated = None
    meaningful_rows = any(s.name.strip() and any(v is not None for v in
                          (s.total, s.theory, s.practical, s.internal_assessment, s.grade, s.grade_point, s.assessment_status))
                          for s in marksheet.subjects)
    if not meaningful_rows and not any(marksheet.result.model_dump().get(k) is not None
                                       for k in ("total_obtained", "status", "cgpa", "percentage")):
        # Preserve labeled rows with unreadable scores for manual review.
        if not any(s.name.strip() or s.total is not None for s in marksheet.subjects):
            raise ValueError("Extraction did not contain any recognizable academic data.")
    if not marksheet.student_info.name and not any((marksheet.student_info.roll_no,
             marksheet.student_info.unique_id, marksheet.student_info.enrollment_no, marksheet.student_info.index_no)):
        numeric_warnings.append("Candidate name and identifiers are missing. Review the top of the document.")
    for value, model, label in [(raw_data, Marksheet, "document"), (raw_data.get("student_info"), StudentInfo, "student"),
                                (raw_data.get("result"), Result, "result")]:
        if isinstance(value, dict) and value.keys() - model.model_fields.keys():
            numeric_warnings.append(f"Unrecognized fields in the {label} extraction. Review the document.")

    # Step 1: Reconcile board identity if institutional location conflicts
    board_warnings = reconcile_board_identity(marksheet)

    # Step 2: Reconcile ICSE component sub-papers into aggregate subjects
    icse_warnings = reconcile_icse_subjects(marksheet)

    # Step 3: Run arithmetic sanity checks
    arith_warnings = check_arithmetic(marksheet)

    # Step 4: Reconcile grand total & percentage if missing or partial
    agg_warnings = reconcile_aggregate_results(marksheet)

    if mark_conflicts or layout_warnings:
        marksheet.calculated = None
    warnings = layout_warnings + numeric_warnings + board_warnings + icse_warnings + arith_warnings + agg_warnings + check_identity(marksheet) + verify_result(marksheet.result)
    text = f"{marksheet.board or ''} {marksheet.examination or ''}"
    if re.search(r"\b(?:CISCE|ICSE|ISC|COUNCIL FOR THE INDIAN SCHOOL|INDIAN CERTIFICATE OF SECONDARY EDUCATION|INDIAN SCHOOL CERTIFICATE)\b", text, re.I):
        for subject in marksheet.subjects:
            grade_marks = parse_icse_grade_marks(subject.grade)
            if grade_marks is not None and subject.total is not None and grade_marks != subject.total:
                warnings.append(f"{subject.name}: printed mark in words disagrees with the numeric total.")
                marksheet.calculated = None
    return marksheet, warnings
