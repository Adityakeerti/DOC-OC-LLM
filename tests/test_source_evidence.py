import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from benchmarks.groundtruth_report import build
from pipeline.numeric_table import apply_numeric_table, parse_numeric_table
from pipeline.ocr_evidence import apply_ocr_totals


class SourceEvidenceTests(unittest.TestCase):
    def test_words_guard_ocr_glyphs_and_same_suffix_subjects(self):
        source = "041 MATHEMATICS 095 XXX O95 NINETY FIVE\nSCIENCE 090 NINETY\nSOCIAL SCIENCE 084 EIGHTY FOUR"
        raw = {"subjects": [{"name": "Mathematics", "total": 190}, {"name": "Science", "total": 160},
                            {"name": "Social Science", "total": 84}]}
        result = apply_ocr_totals(raw, source)
        self.assertEqual([r["total"] for r in result["subjects"]], ["95", "90", 84])
        bad = apply_ocr_totals(raw, "MATHEMATICS 095 NINETY SIX")
        self.assertEqual(bad["subjects"][0]["total"], 190)

    def test_numeric_layout_accounts_for_max_and_absent_practical(self):
        up = ("Subject Max. Marks Theory Practical Total Grade\n"
              "HINDI 100 053 030 083 A2\n"
              "ENGLISH 100 047 030 077 B1\n"
              "SCIENCE 100 050 030 080 B1\n"
              "DRAWING 100 084 029 093 A1")
        self.assertEqual(parse_numeric_table(up)["hindi"], (53, 30, 83, 100))
        self.assertNotIn("drawing", parse_numeric_table(up))
        self.assertEqual(parse_numeric_table(up.split("\n", 1)[1]), {})
        haryana = "Th. Pr. Total Th. Pr.\nHINDI CORE 083 083 100 B+"
        self.assertEqual(parse_numeric_table(haryana)["hindi core"], (83, None, 83, None))
        result = apply_numeric_table({"subjects": [{"name": "Hindi", "total": 100},
                                                      {"name": "English", "total": 100}]}, [(up,)])
        self.assertEqual([row["total"] for row in result["subjects"]], [83, 77, 80])

    def test_private_report_distinguishes_predictions_from_labels(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            scan = root / "sheet.png"
            scan.write_bytes(b"test input")
            cache = root / "cache"
            cache.mkdir()
            (cache / f"{sha256(scan.read_bytes()).hexdigest()}.json").write_text(json.dumps(
                {"data": {"subjects": [{"name": "Mathematics", "total": 88}]}}))
            output = root / "groundtruth.md"
            self.assertEqual(build([root], [cache], output), (1, 1, 0))
            report = output.read_text()
            self.assertIn("Pending manual transcription", report)
            self.assertIn('"total": 88', report)
            self.assertEqual(output.stat().st_mode & 0o777, 0o600)
