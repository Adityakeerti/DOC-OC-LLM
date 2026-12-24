import json
import unittest

from training.score_marksheets import parse_raw, score_predictions


def label(expected, scope="reviewed_record"):
    return {"label_scope": scope, "expected": expected}


def prediction(value):
    return {"raw_text": json.dumps(value)}


class MarksheetScoringTests(unittest.TestCase):
    def test_row_matching_counts_wrong_codes_and_missing_or_extra_rows(self):
        labels = {"x": label({"student_info": {"roll_no": "0012"}, "subjects": [
            {"name": "English", "code": "001", "total": 85},
            {"name": "Maths", "code": "041", "total": 96},
            {"name": "Physics", "code": "042", "total": 90},
        ]})}
        report = score_predictions(labels, {"x": prediction({
            "student_info": {"roll_no": "12"}, "subjects": [
                {"name": " maths ", "code": "041", "total": "096"},
                {"name": "English", "code": "1", "total": "85"},
                {"name": "History", "code": "090", "total": 90},
            ],
        })})["raw"]
        self.assertEqual(report["missing_reviewed_subject_rows"], 1)
        self.assertEqual(report["extra_subject_rows_on_reviewed_records"], 1)
        self.assertEqual(report["exact_record"], {"correct": 0, "reviewed": 1})
        self.assertEqual(report["fields"]["subject_codes"], {"correct": 1, "reviewed": 3})
        self.assertEqual(report["fields"]["identity"], {"correct": 0, "reviewed": 1})
        self.assertEqual(report["fields"]["totals"], {"correct": 2, "reviewed": 3})

    def test_explicit_null_is_distinct_from_missing_and_zero(self):
        labels = {"x": label({"subjects": [
            {"name": "English", "total": None, "internal_assessment": 0},
            {"name": "Maths", "total": None},
        ]})}
        raw = score_predictions(labels, {"x": prediction({"subjects": [
            {"name": "English", "total": None, "internal_assessment": "0"},
            {"name": "Maths"},
        ]})})["raw"]
        self.assertEqual(raw["fields"]["reviewed_blank_totals"], {"correct": 1, "reviewed": 2})
        self.assertEqual(raw["fields"]["component_marks"], {"correct": 1, "reviewed": 1})
        self.assertEqual(raw["exact_record"], {"correct": 0, "reviewed": 1})

    def test_partial_rows_only_score_reviewed_totals(self):
        labels = {"x": label({"subjects": [{"name": "English", "total": 87}]}, "printed_subject_totals_only")}
        raw = score_predictions(labels, {"x": prediction({"subjects": [
            {"name": "English", "total": 87, "theory": 99},
            {"name": "Maths", "total": 94},
        ]})})["raw"]
        self.assertEqual(raw["exact_record"], {"correct": 0, "reviewed": 0})
        self.assertEqual(raw["fields"]["totals"], {"correct": 1, "reviewed": 1})
        self.assertNotIn("subjects.theory", raw["fields"])
        self.assertEqual(raw["extra_subject_rows_on_reviewed_records"], 0)
        self.assertEqual(raw["unmatched_subject_rows_on_totals_only_records"], 1)

    def test_validator_rewrite_is_scored_separately(self):
        labels = {"x": label({"subjects": [{"name": "Biology", "total": 70, "practical": 20}]})}
        report = score_predictions(labels, {"x": prediction({"subjects": [
            {"name": "Biology", "theory": 50, "practical": 20, "total": None},
        ]})})
        self.assertEqual(report["generation_successes"], 1)
        self.assertEqual(report["raw"]["exact_record"], {"correct": 0, "reviewed": 1})
        self.assertEqual(report["validated"]["exact_record"], {"correct": 1, "reviewed": 1})

    def test_duplicate_subject_output_does_not_cover_another_subject(self):
        labels = {"x": label({"subjects": [{"name": "Maths", "total": 99}, {"name": "English", "total": 99}]})}
        raw = score_predictions(labels, {"x": prediction({"subjects": [
            {"name": "Maths", "total": 99}, {"name": "Maths", "total": 99},
        ]})})["raw"]
        self.assertEqual(raw["missing_reviewed_subject_rows"], 1)
        self.assertEqual(raw["extra_subject_rows_on_reviewed_records"], 1)

    def test_same_name_subjects_pair_by_code_before_name(self):
        subjects = [
            {"name": "Language", "code": "009", "total": 91},
            {"name": "Language", "code": "010", "total": 74},
        ]
        labels = {"x": label({"subjects": subjects})}
        raw = score_predictions(labels, {"x": prediction({"subjects": subjects[::-1]})})["raw"]
        self.assertEqual(raw["exact_record"], {"correct": 1, "reviewed": 1})
        self.assertEqual(raw["fields"]["subjects.total.printed_numeric"], {"correct": 2, "reviewed": 2})

    def test_unparseable_generation_counts_as_processing_but_all_fields_are_wrong(self):
        labels = {"x": label({"subjects": [{"name": "Maths", "total": 99}]})}
        report = score_predictions(labels, {"x": {"raw_text": "{malformed"}})
        self.assertEqual(report["generation_successes"], 1)
        self.assertEqual(report["raw"]["parsed_objects"], 0)
        self.assertEqual(report["raw"]["fields"]["totals"], {"correct": 0, "reviewed": 1})
        self.assertIsNone(parse_raw('{"subjects": [], "subjects": []}'))
        self.assertIsNone(parse_raw('{"total": NaN}'))

    def test_prediction_ids_outside_label_manifest_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "outside"):
            score_predictions({}, {"x": prediction({})})

    def test_fenced_object_is_decoded_without_changing_values(self):
        labels = {"x": label({"subjects": [{"name": "Maths", "code": "001", "total": None}]})}
        raw_text = '```json\n{"subjects":[{"name":"Maths","code":"001","total":null}]}\n```'
        report = score_predictions(labels, {"x": {"raw_text": raw_text}})
        self.assertEqual(report["fenced_json_objects"], 1)
        self.assertEqual(report["raw"]["exact_record"], {"correct": 1, "reviewed": 1})
        self.assertIsNone(parse_raw("Here are the results:\n" + raw_text))
        self.assertIsNone(parse_raw(raw_text + "\n" + raw_text))
        self.assertIsNone(parse_raw('```json\n{"total":90,"total":91}\n```'))


if __name__ == "__main__":
    unittest.main()
