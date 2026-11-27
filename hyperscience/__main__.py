"""Run with python3 -m hyperscience."""

import argparse
import json
from pathlib import Path
import sqlite3

from .contracts import CaseError, ResearchCase
from .evaluation import evaluate_case
from .storage import StoreError
from .storage_cli import STORAGE_COMMANDS, configure_storage_commands, run_storage_command


def main() -> int:
    parser = argparse.ArgumentParser(description="Hyper Science research workbench")
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="Validate and summarize a case envelope")
    inspect.add_argument("case", type=Path)
    inspect.add_argument("--json", action="store_true", help="Print a machine-readable summary")
    solve = commands.add_parser("solve", help="Evaluate an offline evidence and mapping case")
    solve.add_argument("case", type=Path)
    solve.add_argument("--output", type=Path, help="Write the result as JSON; defaults to stdout")
    configure_storage_commands(commands)
    args = parser.parse_args()
    try:
        if args.command in STORAGE_COMMANDS:
            print(json.dumps(run_storage_command(args), ensure_ascii=False, indent=2))
            return 0
        case = ResearchCase.load(args.case)
        if args.command == "solve":
            if args.output is not None and (
                args.output.resolve() == args.case.resolve()
                or (args.output.exists() and args.output.samefile(args.case))
            ):
                raise CaseError("The output path must not overwrite the input case.")
            result = json.dumps(evaluate_case(case), ensure_ascii=False, indent=2) + "\n"
            if args.output is None:
                print(result, end="")
            else:
                args.output.parent.mkdir(parents=True, exist_ok=True)
                args.output.write_text(result, encoding="utf-8")
                print(f"Wrote {args.output}")
            return 0
    except (CaseError, StoreError, OSError, UnicodeError, json.JSONDecodeError, sqlite3.Error) as error:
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
