"""Standard-library discovery commands; advance executes exactly one batch."""

import json
from pathlib import Path

from .discovery_store import DiscoveryStore, advance_run


DISCOVERY_COMMANDS = {"discovery-create", "discovery-list", "discovery-show", "discovery-advance", "discovery-stop"}


def configure_discovery_commands(commands):
    for name in sorted(DISCOVERY_COMMANDS):
        command = commands.add_parser(name, help="Manage a durable offline discovery run")
        command.add_argument("topic_id")
        command.add_argument("--db", type=Path, default=Path("data/hyperscience.sqlite3"))
        if name == "discovery-create":
            command.add_argument("request", type=Path, help="JSON scope, query groups, budget and optional replay observations")
        elif name != "discovery-list":
            command.add_argument("run_id")
        if name in {"discovery-advance", "discovery-stop"}:
            command.add_argument("--expected-revision", type=int, required=True)
        if name == "discovery-show":
            command.add_argument("--revision", type=int)
        if name == "discovery-stop":
            command.add_argument("--action", choices=("cancel", "fail"), default="cancel")
            command.add_argument("--actor", required=True)
            command.add_argument("--note", required=True)


def run_discovery_command(args):
    if args.command == "discovery-advance":
        return advance_run(args.db, args.topic_id, args.run_id, args.expected_revision)
    with DiscoveryStore(args.db) as store:
        if args.command == "discovery-create":
            return store.create_run(args.topic_id, json.loads(args.request.read_text(encoding="utf-8")))
        if args.command == "discovery-list":
            return store.list_runs(args.topic_id)
        if args.command == "discovery-show":
            return store.get_run(args.topic_id, args.run_id, args.revision)
        return store.stop_run(args.topic_id, args.run_id, expected_revision=args.expected_revision,
                              actor=args.actor, note=args.note, action=args.action)
