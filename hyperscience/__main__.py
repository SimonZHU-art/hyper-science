"""Run with python3 -m hyperscience."""

import argparse
import json
from pathlib import Path

from .contracts import CaseError, ResearchCase


def main() -> int:
    parser = argparse.ArgumentParser(description="Hyper Science research workbench")
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="Validate and summarize a case envelope")
    inspect.add_argument("case", type=Path)
    inspect.add_argument("--json", action="store_true", help="Print a machine-readable summary")
    args = parser.parse_args()
    try:
        case = ResearchCase.load(args.case)
    except CaseError as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(case.inspection(), ensure_ascii=False, indent=2))
    else:
        print(case.case_id)
        print(case.title)
        print("Requirements: " + ", ".join(case.requirements))
        print("Input fields: " + ", ".join(case.payload))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
