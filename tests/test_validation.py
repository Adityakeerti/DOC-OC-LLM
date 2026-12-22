import unittest

from pipeline.validate import validate


def row(name, total, theory=None, practical=None, maximum=100, **extra):
    return dict(name=name, theory=theory, practical=practical,
                total=total, max_marks=maximum, **extra)


def read(*subjects, result=None, **data):
    return validate({"subjects": list(subjects), "result": result or {}, **data})


class ValidationTests(unittest.TestCase):

    def test_order_never_changes_awarded_marks(self):
        rows = [row("A", 50, 30, 20), row("B", 60, 40, 20)]
        for diff in (5, 10, 20):
            for ordered in (rows, rows[::-1]):
                sheet, warnings = read(*ordered, result={"total_obtained": 110 + diff})
                self.assertEqual({s.name: s.total for s in sheet.subjects}, {"A": 50, "B": 60})
                self.assertTrue(warnings)

    def test_status_uses_whole_phrases(self):
        for value, expected in (("NOT PASSED", "FAIL"), ("PASSED", "PASS"),
                                ("COMPLETE", "COMPLETE"), ("NOT QUALIFIED", "NOT QUALIFIED"),
                                ("COMP", "COMPARTMENT"), (None, None)):
            self.assertEqual(read(row("X", 5), result={"status": value})[0].result.status,
                             expected)

    def test_zero_counts_towards_maximum(self):
        for score in (80, 0):
            sheet, _ = read(row("A", 0), row("B", score))
            self.assertEqual(sheet.calculated.maximum_marks, 200)
            self.assertEqual(sheet.calculated.percentage, f"{score / 2}%")

    def test_missing_subject_preserves_printed_aggregate(self):
        for score in (359, 450):
            sheet, _ = read(*(row(str(i), 90) for i in range(4)),
                            result={"total_obtained": score, "maximum_marks": 500})
            self.assertEqual((sheet.result.total_obtained, sheet.result.maximum_marks), (score, 500))

    def test_grand_total_conflict(self):
        _, notices = read(row("A", 80), row("B", 80), result={
            "total_obtained": 130, "maximum_marks": 200, "percentage": "65%"})
        self.assertTrue(any("grand total" in message for message in notices))

    def test_percentage_is_checked(self):
        for percentage in ("999%", "75%", "35% pass"):
            sheet, notices = read(row("X", 80), result={
                "total_obtained": 80, "maximum_marks": 100, "percentage": percentage})
            self.assertTrue(any("percentage" in text.lower() for text in notices))
            self.assertEqual(sheet.result.percentage, "75%" if percentage == "75%" else None)

    def test_calculation_is_not_a_printed_field(self):
        sheet, _ = read(row("Math", 81))
        self.assertIsNone(sheet.result.total_obtained)
        self.assertIsNone(sheet.result.maximum_marks)
        self.assertIsNone(sheet.result.percentage)
        self.assertEqual(sheet.calculated.total_obtained, 81)

    def test_counting_rule(self):
        rows = [row(str(i), mark) for i, mark in enumerate([73, 69, 72, 77, 66, 87])]
        sheet, _ = read(*rows, result={"counting_rule": "BEST FIVE"})
        self.assertEqual((sheet.calculated.total_obtained, sheet.calculated.maximum_marks), (378, 500))
        rows[-1]["category"] = "additional"
        self.assertEqual(read(*rows)[0].calculated.total_obtained, 357)
        self.assertIsNone(read(*rows, result={"counting_rule": "weighted"})[0].calculated)
        self.assertIsNone(read(row("X", 33, maximum=None))[0].calculated.percentage)

    def test_maximum_is_independent_of_total(self):
        sheet, warnings = read(row("X", 160, 70, 90))
        s = sheet.subjects[0]
        self.assertEqual((s.theory, s.practical, s.total, s.max_marks), (70, 90, 160, 100))
        self.assertTrue(any("maximum" in m for m in warnings))

    def test_out_of_range(self):
        for subject in (row("X", 200, 180, 20), row("Y", 101), row("Z", 0, maximum=0)):
            sheet, notices = read(subject)
            self.assertIsNone(sheet.calculated)
            self.assertTrue(any("range" in m for m in notices))

    def test_equal_and_zero_components(self):
        for th, pr, total in [(50, 50, None), (65, 0, 65), (0, 20, 20), (0, 0, 0)]:
            subject = read(row("IT", total, th, pr))[0].subjects[0]
            self.assertEqual((subject.theory, subject.practical), (th, pr))

    def test_scores_do_not_identify_columns(self):
        for th, pr, total in [(41, 20, 80), (75, 30, 105)]:
            subject = read(row("X", total, th, pr, maximum=125))[0].subjects[0]
            self.assertEqual((subject.theory, subject.practical, subject.total, subject.max_marks),
                             (th, pr, total, 125))

    def test_one_mark_matters(self):
        for total in (74, 76, 77, 100):
            sheet, notices = read(row("X", total, 55, 20))
            self.assertEqual(sheet.subjects[0].total, total)
            self.assertTrue(any("component" in m for m in notices))
            self.assertIsNone(sheet.calculated)
        self.assertFalse(any("component" in m for m in read(row("X", 80, 55, 20, internal_assessment=5))[1]))

    def test_full_score_on_state_board(self):
        for board in ("Haryana", "Karnataka"):
            s = read(row("X", 100, 70, 30), board=board)[0].subjects[0]
            self.assertEqual((s.theory, s.practical, s.total), (70, 30, 100))

    def test_no_subject_or_component_swaps(self):
        sheet, _ = read(row("Painting", 80, 55, 25, grade="A"),
                        row("Computer Applications", 95, 40, 55, grade="B"),
                        row("English", 82, 20, 62))
        self.assertEqual([(s.total, s.grade) for s in sheet.subjects],
                         [(80, "A"), (95, "B"), (82, None)])
        self.assertEqual((sheet.subjects[2].theory, sheet.subjects[2].practical), (20, 62))

    def test_missing_marks_and_nonstandard_maxima(self):
        sheet, _ = read(row("X", None, 40, 20), row("Y", 55, 40, maximum=250))
        self.assertIsNone(sheet.subjects[0].total)
        self.assertIsNone(sheet.subjects[1].practical)
        self.assertEqual(sheet.subjects[1].max_marks, 250)

    def test_subject_presence_and_uniqueness(self):
        sheet, _ = read(row("Elective English", 94), row("Math", None, grade="AB"))
        self.assertEqual([s.name for s in sheet.subjects], ["Elective English", "Math"])
        self.assertEqual(sheet.subjects[1].assessment_status, "AB")
        for rows in [(row("Math", 72), row("MATH", 72)), (row("", 80),)]:
            sheet, warnings = read(*rows)
            self.assertIsNone(sheet.calculated)
            self.assertTrue(warnings)

    def test_karnataka_location_is_not_the_issuing_board(self):
        for board in ("CBSE", "Karnataka"):
            sheet, _ = read(row("X", 85), board=board,
                            student_info={"school_name": "School in Bengaluru"})
            self.assertEqual(sheet.board, board)
            self.assertEqual(sheet.calculated.percentage, "85.0%")

    def test_board_conflict_does_not_reassign(self):
        sheet, notices = read(row("X", 65), board="Uttar Pradesh", examination="Uttarakhand Class X")
        self.assertEqual(sheet.board, "Uttar Pradesh")
        self.assertTrue(any("different states" in m for m in notices))
        sheet, notices = read(row("X", 65), examination="Haryana Class X")
        self.assertIsNone(sheet.board)
        self.assertTrue(any("Issuing board" in m for m in notices))

    def test_other_boards_keep_component_columns_and_standalone_subjects(self):
        for board, exam in (("CBSE", "Class X"), ("CISCE", "Indian School Certificate"),
                            ("CISCE", "Class XII"), ("CISCE", None)):
            sheet, _ = read(row("English", 50), row("English Language", 40),
                            row("Geography", 90, 70, 20), board=board, examination=exam)
            self.assertEqual(len(sheet.subjects), 3)
            self.assertEqual(sheet.subjects[-1].practical, 20)

    def test_icse_parent_must_be_printed(self):
        sheet, warnings = read(row("Physics", 82), board="ICSE")
        self.assertEqual([(s.name, s.total) for s in sheet.subjects], [("Physics", 82)])
        self.assertIsNone(sheet.calculated)
        self.assertTrue(any("missing confirmed parent" in m for m in warnings))
        sheet, _ = read(row("History Civics & Geography", 90), row("Geography", 82), board="ICSE")
        self.assertEqual(len(sheet.subjects), 1)
        self.assertEqual(sheet.subjects[0].total, 90)

    def test_cisce_words_do_not_override_numeric_scores(self):
        for board in ("ICSE", "Indian School Certificate"):
            sheet, notices = read(row("Math", 89, grade="EIGHT EIGHT"), board=board)
            self.assertEqual(sheet.subjects[0].total, 89)
            self.assertIsNone(sheet.subjects[0].theory)
            self.assertTrue(any("in words" in m for m in notices))

    def test_strict_numeric_fields(self):
        for invalid in ("7O", "A1", "70 + 20", True, float("inf")):
            sheet, warnings = read(row("X", invalid))
            self.assertIsNone(sheet.subjects[0].total)
            self.assertTrue(any("invalid total" in message for message in warnings))
        sheet, _ = read(row("A", "007", maximum=100), row("B", "AB"), row("C", "-5"))
        self.assertEqual([s.total for s in sheet.subjects], [7, None, -5])
        self.assertEqual(sheet.subjects[1].assessment_status, "AB")
        sheet, warnings = read(row("X", "71/75", maximum=None), result={"total_obtained": "71 / 75"})
        self.assertEqual((sheet.subjects[0].max_marks, sheet.result.maximum_marks), (75, 75))
        sheet, warnings = read(row("X", "71/75", maximum=100))
        self.assertEqual(sheet.subjects[0].max_marks, 100)
        self.assertTrue(any("conflicting maxima" in message for message in warnings))

    def test_identity_checks_keep_historical_ids(self):
        student = {"roll_no": "0012345", "dob": "31/02/2008"}
        _, warnings = read(row("X", 80, grade="AB"), board="CBSE", examination="Class X 2024", student_info=student)
        self.assertTrue(any("roll number" in m for m in warnings))
        self.assertTrue(any("calendar" in m for m in warnings))
        self.assertTrue(any("grade" in m for m in warnings))
        sheet, warnings = read(row("X", 80), board="CBSE", examination="Class X 2008",
                               student_info={**student, "dob": "29/02/2008"})
        self.assertEqual(sheet.student_info.roll_no, "0012345")
        self.assertFalse(any("roll number" in m for m in warnings))

    def test_empty_extraction_is_an_error(self):
        for payload in ({}, {"student_info": {"name": "Sample Candidate"}},
                        {"subjects": [], "result": {}}):
            with self.assertRaises(ValueError):
                validate(payload)
        sheet, notices = read(row("X", 85), student_info={"enrollment_number": "000012"})
        self.assertEqual(sheet.subjects[0].total, 85)
        self.assertTrue(any("Unrecognized" in m for m in notices))

    def test_complete_english_words_in_subject_total(self):
        for value, expected in (("SEVENTY NINE", 79), ("ninety-one", 91), ("EIGHTY", 80),
                                ("ONE HUNDRED", 100), ("SEVENTY NINE marks", None),
                                ("EIGHTY ZERO", None), ("A ONE", None), ("minimum seventy", None)):
            sheet, _ = read(row("X", value, grade="A1"))
            self.assertEqual(sheet.subjects[0].total, expected)
            self.assertEqual(sheet.subjects[0].grade, "A1")

    def test_repeated_maxima_and_copied_aggregate_require_review(self):
        rows = [row(name, 100, grade=grade) for name, grade in zip("ABC", ("A2", "B1", "A3"))]
        sheet, warnings = read(*rows)
        self.assertTrue(any("grades differ" in message for message in warnings))
        self.assertIsNone(sheet.calculated)
        self.assertEqual([s.total for s in sheet.subjects], [100, 100, 100])
        sheet, _ = read(*(row(name, 100, grade="A1") for name in "ABC"))
        self.assertEqual(sheet.calculated.total_obtained, 300)
        sheet, warnings = read(*(row(name, 360, maximum=500) for name in "ABC"),
                              result={"total_obtained": 360, "maximum_marks": 500})
        self.assertTrue(any("repeats the printed grand total" in message for message in warnings))
        self.assertIsNone(sheet.calculated)

    def test_repeated_high_aggregate_without_result_fields_is_flagged(self):
        sheet, warnings = read(*(row(name, 360, maximum=500) for name in "ABC"))
        self.assertIsNone(sheet.calculated)
        self.assertTrue(any("copied grand total" in message for message in warnings))
        self.assertEqual(len(sheet.subjects), 3)
