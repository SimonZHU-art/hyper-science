"""Check student-produced offline outputs against the teaching contract."""

import argparse
import json
from pathlib import Path


PACK = Path(__file__).resolve().parents[1]


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def compare(actual, expected, location="$"):
    if type(actual) is not type(expected):
        return [f"{location} must be {type(expected).__name__}"]
    if isinstance(expected, dict):
        errors = []
        for key, value in expected.items():
            path = f"{location}.{key}"
            if key not in actual:
                errors.append(f"{path} is missing")
            else:
                errors.extend(compare(actual[key], value, path))
        return errors
    if isinstance(expected, list):
        if len(actual) != len(expected):
            return [f"{location} expects {len(expected)} items, got {len(actual)}"]
        errors = []
        for i, (got, want) in enumerate(zip(actual, expected, strict=True)):
            errors.extend(compare(got, want, f"{location}[{i}]"))
        return errors
    return [] if actual == expected else [f"{location} expected {expected!r}, got {actual!r}"]


def errors_for(result, case_id, expected):
    errors = compare(result, {"case_id": case_id, "auto_execute": False, **expected})
    if isinstance(result, dict):
        notes = result.get("notes")
        if not isinstance(notes, list) or not notes or not all(isinstance(note, str) and note.strip() for note in notes):
            errors.append("$.notes must include a nonempty reason")
    return errors


def self_test(acceptance):
    if len(acceptance) != 12:
        raise ValueError("The case catalog is incomplete")
    for case_id, expected in acceptance.items():
        case = read_json(PACK / "fixtures" / f"{case_id}.json")
        if case["case_id"] != case_id or not case["input"] or "status" not in expected:
            raise ValueError(f"Incomplete contract for {case_id}")
        demo = {"case_id": case_id, "auto_execute": False, "notes": ["Checker self-test rationale."], **expected}
        if errors_for(demo, case_id, expected):
            raise ValueError(f"Checker self-test failed for {case_id}")
        faulty = {**demo, "auto_execute": True}
        if not errors_for(faulty, case_id, expected):
            raise ValueError(f"Checker did not flag the execution state for {case_id}")
    if not compare({"values": [0]}, {"values": [False]}):
        raise ValueError("Checker did not distinguish the number from the Boolean")
    print("Checker self-test passed for all 12 offline cases.")


def main():
    parser = argparse.ArgumentParser(description="Hyper Science classroom result checker")
    parser.add_argument("outputs", type=Path, nargs="?")
    parser.add_argument("--case", help="Check only this case ID")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    try:
        acceptance = read_json(PACK / "fixtures" / "acceptance.json")["cases"]
        if args.self_test:
            self_test(acceptance)
            return 0
        if args.outputs is None:
            parser.error("Provide a results folder or use --self-test")
        if args.case and args.case not in acceptance:
            parser.error("Unknown case " + args.case)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))

    selected = [args.case] if args.case else list(acceptance)
    failed = 0
    for case_id in selected:
        try:
            errors = errors_for(read_json(args.outputs / f"{case_id}.json"), case_id, acceptance[case_id])
        except (OSError, ValueError) as error:
            errors = [str(error)]
        if errors:
            failed += 1
            print(f"FAIL {case_id}")
            for error in errors:
                print(f"  {error}")
        else:
            print(f"PASS {case_id}")
    print(f"{len(selected) - failed}/{len(selected)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
