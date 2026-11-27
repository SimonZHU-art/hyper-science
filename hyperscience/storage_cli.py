"""Local record commands; browser/API entry points will reuse ResearchStore."""

import json
from pathlib import Path

from .contracts import ResearchCase
from .storage import ResearchStore


STORAGE_COMMANDS = {"topic-create", "topic-list", "topic-show", "frame-save", "frame-confirm", "source-save", "source-show"}


def configure_storage_commands(commands):
    create = commands.add_parser("topic-create", help="Import a case as an unconfirmed local topic")
    create.add_argument("case", type=Path)
    listing = commands.add_parser("topic-list", help="List local topics")
    show = commands.add_parser("topic-show", help="Read a topic or an exact confirmed frame version")
    show.add_argument("topic_id")
    show.add_argument("--frame-version", type=int)
    save = commands.add_parser("frame-save", help="Save an edited frame draft without changing confirmed history")
    save.add_argument("topic_id")
    save.add_argument("frame", type=Path, help="JSON containing the frame object")
    save.add_argument("--expected-revision", type=int, required=True)
    confirm = commands.add_parser("frame-confirm", help="Explicitly confirm a frame and pin its current sources")
    confirm.add_argument("topic_id")
    confirm.add_argument("--expected-revision", type=int, required=True)
    confirm.add_argument("--reviewer", required=True, help="Self-reported review label; not authentication")
    source_save = commands.add_parser("source-save", help="Append a source version, preserving its external ID")
    source_save.add_argument("topic_id")
    source_save.add_argument("source", type=Path, help="JSON containing the source object")
    source_show = commands.add_parser("source-show", help="Read an exact saved source version")
    source_show.add_argument("topic_id")
    source_show.add_argument("source_id")
    source_show.add_argument("--version", type=int, required=True)
    for command in (create, listing, show, save, confirm, source_save, source_show):
        command.add_argument("--db", type=Path, default=Path("data/hyperscience.sqlite3"))


def run_storage_command(args):
    with ResearchStore(args.db) as store:
        if args.command == "topic-create":
            return store.create_from_case(ResearchCase.load(args.case))
        if args.command == "topic-list":
            return store.list_topics()
        if args.command == "topic-show":
            if args.frame_version is not None:
                return store.get_frame(args.topic_id, args.frame_version)
            return store.get_topic(args.topic_id)
        if args.command == "frame-save":
            frame = json.loads(args.frame.read_text(encoding="utf-8"))
            return store.save_draft(args.topic_id, frame, expected_revision=args.expected_revision)
        if args.command == "frame-confirm":
            return store.confirm_frame(args.topic_id, expected_revision=args.expected_revision, confirmed_by=args.reviewer)
        if args.command == "source-save":
            source = json.loads(args.source.read_text(encoding="utf-8"))
            return store.save_source(args.topic_id, source)
        return store.get_source(args.topic_id, args.source_id, args.version)
