"""Shared image-to-JSON task for Gemma training and evaluation."""

import json


def _printed_fields(*fields):
    return {
        "type": "object",
        "properties": {key: {"type": ["string", "null"]} for key in fields},
        "required": list(fields),
        "additionalProperties": False,
    }


MARKSHEET_SCHEMA = _printed_fields("board", "examination")
MARKSHEET_SCHEMA["properties"].update(
    student_info=_printed_fields(
        "name", "roll_no", "unique_id", "father_name", "mother_name", "school_name", "dob"
    ),
    subjects={
        "type": "array",
        "items": _printed_fields(
            "name", "code", "theory", "practical", "internal_assessment",
            "total", "max_marks", "grade", "category",
        ),
    },
    result=_printed_fields("total_obtained", "maximum_marks", "percentage", "status", "cgpa"),
)
MARKSHEET_SCHEMA["required"].extend(("student_info", "subjects", "result"))

MARKSHEET_PROMPT = """Read this Indian academic marksheet and output only one JSON object following the schema below.
Transcribe printed values only. Use null for blank or unprinted fields. Keep every digit of subject codes, roll numbers, and unique IDs, including leading zeros. Output printed numbers and codes as strings.
Use the student identity fields in the candidate section. Keep each parent's name separate. Use DD-MM-YYYY for an explicit date of birth. For CISCE with both index number and unique ID, use the index number as roll_no and the unique ID as unique_id. Ignore document serial numbers.
Return one row per printed academic subject in reading order, including grade-only academic subjects. Omit headers, aggregate rows and co-scholastic sections. For CISCE return main subjects, leaving theory and practical null when the sheet prints only a subject score.
Read the column headers separately for theory, practical, and internal assessment. Use internal_assessment for an internal-assessment column and practical for a practical column. For a combined IA/PR column, follow any component type explicitly identified by the sheet; if it gives no distinction, use practical. Put printed subject scores in total and leave it null for grade-only rows. Keep passing marks separate from scored marks. Only include a subject category if explicitly marked.
Do not infer or calculate totals, percentages, grades, or maximum marks. Include grand totals and overall maximum marks only when explicitly printed.
""" + json.dumps(MARKSHEET_SCHEMA, ensure_ascii=False)


def marksheet_messages(image):
    return [
        {
            "role": "user",
            "content": [
                {"type": "image", "image": image},
                {"type": "text", "text": MARKSHEET_PROMPT},
            ],
        }
    ]
