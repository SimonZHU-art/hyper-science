"""Import the classroom case and plug in your implementation."""

import argparse
import json
from pathlib import Path


def load_case(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("case_id"), str):
        raise ValueError("A case must contain a case_id")
    if not isinstance(data.get("input"), dict):
        raise ValueError("A case must contain an input object")
    return data


def solve(case):
    """Return the output defined in 05-output-contract.md."""
    raise NotImplementedError("Implement solve(case) or export the same result from your application.")


def main():
    parser = argparse.ArgumentParser(description="Hyper Science classroom starter")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--inspect", type=Path)
    mode.add_argument("--case", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        if args.inspect:
            case = load_case(args.inspect)
            print(case["case_id"])
            print(case.get("title", ""))
            print("Input fields: " + ", ".join(case["input"]))
            return
        if args.output is None:
            parser.error("--case requires --output")
        result = solve(load_case(args.case))
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, NotImplementedError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
