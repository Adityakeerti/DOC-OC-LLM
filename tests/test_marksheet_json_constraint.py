import importlib.util
import json
import string
import unittest

from training.marksheet_format import MARKSHEET_SCHEMA
from training.score_marksheets import parse_raw


@unittest.skipUnless(importlib.util.find_spec("xgrammar"), "fine-tuning dependencies required")
class MarksheetJsonConstraintTests(unittest.TestCase):
    def test_subject_array_must_close_with_bracket(self):
        import xgrammar

        tokenizer = xgrammar.TokenizerInfo(
            list(string.printable) + ["<eos>"], stop_token_ids=[len(string.printable)]
        )
        grammar = xgrammar.GrammarCompiler(tokenizer).compile_json_schema(MARKSHEET_SCHEMA)
        student = dict.fromkeys(MARKSHEET_SCHEMA["properties"]["student_info"]["properties"])
        subject = dict.fromkeys(MARKSHEET_SCHEMA["properties"]["subjects"]["items"]["properties"])
        result = dict.fromkeys(MARKSHEET_SCHEMA["properties"]["result"]["properties"])
        subject.update(name="Mathematics", code="041", total="090")
        record = dict(board="Board", examination="Class X", student_info=student,
                      subjects=[subject], result=result)
        text = json.dumps(record, separators=(",", ":"))
        malformed = text.replace('],"result"', '},"result"')
        matcher = xgrammar.GrammarMatcher(grammar, terminate_without_stop_token=True)
        self.assertTrue(matcher.accept_string(text))
        self.assertTrue(matcher.is_completed())
        self.assertEqual(parse_raw(text)["subjects"][0]["code"], "041")
        invalid_matcher = xgrammar.GrammarMatcher(grammar, terminate_without_stop_token=True)
        self.assertFalse(invalid_matcher.accept_string(malformed))


if __name__ == "__main__":
    unittest.main()
