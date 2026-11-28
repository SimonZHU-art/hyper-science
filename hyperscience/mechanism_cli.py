"""Offline native-mechanism operations, with no API/model dependency."""

import json
from pathlib import Path

from .storage import ResearchStore


MECHANISM_COMMANDS = {"mechanism-context", "mechanism-extract", "mechanism-list", "mechanism-show",
                      "mechanism-revise", "mechanism-review", "mechanism-compare", "mechanism-screen"}


def configure_mechanism_commands(commands):
    context = commands.add_parser("mechanism-context", help="Read only the pinned source material available for extraction")
    extract = commands.add_parser("mechanism-extract", help="Compile manual source-only annotations as a proposed native mechanism")
    listing = commands.add_parser("mechanism-list", help="List the latest native mechanism records in a topic")
    show = commands.add_parser("mechanism-show", help="Read a current or historical native mechanism")
    revise = commands.add_parser("mechanism-revise", help="Save a new proposed revision with a pinned source version")
    review = commands.add_parser("mechanism-review", help="Record source-faithfulness verification or retire a mechanism")
    compare = commands.add_parser("mechanism-compare", help="Compare role-graph signatures and source references")
    screen = commands.add_parser("mechanism-screen", help="Screen current mechanisms against a confirmed frame without ranking")
    for command in (context, extract, listing, show, revise, review, compare, screen):
        command.add_argument("topic_id")
        command.add_argument("--db", type=Path, default=Path("data/hyperscience.sqlite3"))
    for command in (context, extract):
        command.add_argument("source_id")
    for command in (context, extract, revise):
        command.add_argument("--source-version", type=int, required=True)
    for command in (show, revise, review):
        command.add_argument("native_id")
    for command in (extract, revise):
        command.add_argument("annotation", type=Path, help="JSON source annotations; no target question or frame")
    for command in (extract, revise, review):
        command.add_argument("--actor", required=True, help="Self-reported record label, not authentication")
    for command in (revise, review):
        command.add_argument("--expected-version", type=int, required=True)
        command.add_argument("--note", required=True)
    show.add_argument("--version", type=int)
    review.add_argument("--action", choices=("verify", "retire"), required=True)
    compare.add_argument("left_id")
    compare.add_argument("right_id")
    compare.add_argument("--left-version", type=int, required=True)
    compare.add_argument("--right-version", type=int, required=True)
    screen.add_argument("--frame-version", type=int, required=True)


def run_mechanism_command(args):
    with ResearchStore(args.db) as store:
        if args.command == "mechanism-context":
            return store.get_extraction_context(args.topic_id, args.source_id, args.source_version)
        if args.command == "mechanism-list":
            return store.list_mechanisms(args.topic_id)
        if args.command == "mechanism-show":
            return store.get_mechanism(args.topic_id, args.native_id, args.version)
        if args.command == "mechanism-review":
            return store.review_mechanism(args.topic_id, args.native_id, expected_version=args.expected_version,
                                         action=args.action, actor=args.actor, note=args.note)
        if args.command == "mechanism-compare":
            return store.compare_mechanisms(args.topic_id, args.left_id, args.left_version, args.right_id, args.right_version)
        if args.command == "mechanism-screen":
            return store.screen_mechanisms(args.topic_id, args.frame_version)
        annotation = json.loads(args.annotation.read_text(encoding="utf-8"))
        if args.command == "mechanism-extract":
            return store.create_mechanism(args.topic_id, args.source_id, args.source_version, annotation, actor=args.actor)
        return store.revise_mechanism(args.topic_id, args.native_id, args.source_version, annotation,
                                     expected_version=args.expected_version, actor=args.actor, note=args.note)
