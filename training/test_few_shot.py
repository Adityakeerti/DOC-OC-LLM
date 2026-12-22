"""Compare prompts on reviewed held-out scans. Use --live only with an authorized model."""
import argparse
from collections import Counter
from importlib import import_module
import json
from pathlib import Path
import re
import sys
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from benchmarks.benchmark import cases, evaluate
from dataset.groups import gold_path
from dataset.migrate_labels import read_gold


EXAMPLES = """
These fictional layouts illustrate field order. Never copy example values.
Input: Name of candidate = DEMO CANDIDATE A, Mother's name = DEMO PARENT B
Output fragment: {"student_info":{"name":"DEMO CANDIDATE A","mother_name":"DEMO PARENT B"}}
Input: Father's name = DEMO PARENT C, This is to certify that DEMO CANDIDATE D
Output fragment: {"student_info":{"name":"DEMO CANDIDATE D","father_name":"DEMO PARENT C"}}
"""


def normalized(text):
    return re.sub(r"[^\w]", "", str(text).casefold())


def check_prompt(prompt, records):
    """Reject known identity overlaps before the first request."""
    prompt = normalized(prompt)
    for record in records:
        info = record["student_info"]
        for key in ("name", "mother_name", "father_name", "roll_no", "unique_id", "index_no"):
            value = normalized(info.get(key) or "")
            if value and value in prompt:
                raise ValueError("A reviewed identity appears in the prompt. Remove it before evaluation.")


def compare(paths, labels, live=False):
    engine = import_module("pipeline.extract")
    stems = Counter(path.stem for path in paths)
    reviewed = {}
    for path in paths:
        label = gold_path(labels, path.name, stems)
        if label.is_file():
            reviewed[path] = read_gold(label)
    if not reviewed:
        raise ValueError("No reviewed documents for this comparison")
    check_prompt("\n".join((engine.SYSTEM_PROMPT, engine.USER_PROMPT, EXAMPLES,
                            json.dumps(engine.MARKSHEET_SCHEMA))), reviewed.values())
    result = {"requested": len(paths), "reviewed": len(reviewed), "mode": "prompt check only"}
    if live:
        result["mode"] = "live paired evaluation"
        # Standalone, single-process experiment. Restore the production prompt on errors too.
        for name, suffix in (("baseline", ""), ("few_shot", EXAMPLES)):
            with patch.object(engine, "SYSTEM_PROMPT", engine.SYSTEM_PROMPT + suffix):
                result[name] = evaluate(list(reviewed), labels)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--labels", type=Path)
    parser.add_argument("--live", action="store_true", help="Send each reviewed test image twice")
    args = parser.parse_args()
    labels = args.labels or args.dataset / "ground_truth"
    result = compare(cases(args.dataset, "test" if args.live else None, labels), labels, args.live)
    print(json.dumps(result, indent=2))
    if args.live:
        return int(any(result[key]["completed"] != result["reviewed"] for key in ("baseline", "few_shot")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
