"""Run with python3 -m hyperscience."""

import argparse
import json
from pathlib import Path
import sqlite3

from .contracts import CaseError, ResearchCase
from .evaluation import evaluate_case
from .storage import StoreError
from .storage_cli import STORAGE_COMMANDS, configure_storage_commands, run_storage_command
from .mechanism_cli import MECHANISM_COMMANDS, configure_mechanism_commands, run_mechanism_command
from .discovery_cli import DISCOVERY_COMMANDS, configure_discovery_commands, run_discovery_command


def main() -> int:
    parser = argparse.ArgumentParser(description="Hyper Science research workbench")
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("inspect", help="Validate and summarize a case envelope")
    inspect.add_argument("case", type=Path)
    inspect.add_argument("--json", action="store_true", help="Print a machine-readable summary")
    solve = commands.add_parser("solve", help="Evaluate an offline evidence and mapping case")
    solve.add_argument("case", type=Path)
    solve.add_argument("--output", type=Path, help="Write the result as JSON; defaults to stdout")
    serve = commands.add_parser("serve", help="Start the local HTTP API (requires API dependencies)")
    serve.add_argument("--db", type=Path, default=Path("data/hyperscience.sqlite3"))
    serve.add_argument("--host", choices=("127.0.0.1", "localhost", "::1"), default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8820)
    configure_storage_commands(commands)
    configure_mechanism_commands(commands)
    configure_discovery_commands(commands)
    args = parser.parse_args()
    try:
        if args.command == "serve":
            if not 0 <= args.port <= 65535:
                raise CaseError("Port must be between 0 and 65535.")
            try:
                import uvicorn
                from .api import create_app
            except ModuleNotFoundError:
                parser.error("Install API dependencies with: python3 -m pip install -r requirements.txt")
            uvicorn.run(create_app(args.db), host=args.host, port=args.port)
            return 0
        if args.command in STORAGE_COMMANDS:
            print(json.dumps(run_storage_command(args), ensure_ascii=False, indent=2))
            return 0
        if args.command in MECHANISM_COMMANDS:
            print(json.dumps(run_mechanism_command(args), ensure_ascii=False, indent=2))
            return 0
        if args.command in DISCOVERY_COMMANDS:
            print(json.dumps(run_discovery_command(args), ensure_ascii=False, indent=2))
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
