"""SQLite research records with explicit confirmation and pinned source versions."""

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from .contracts import CaseError, ResearchCase
from .judgment import ground_observables, index_records, require_object, require_text


class StoreError(ValueError):
    """A persistent record cannot be read or changed as requested."""


class NotFound(StoreError):
    pass


class Conflict(StoreError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json(value) -> str:
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)
    except (ValueError, TypeError) as error:
        raise CaseError(f"Research data must be finite JSON: {error}") from error


def _frame_json(frame: dict, question: str) -> str:
    require_object(frame, "frame")
    require_text(frame.get("target_field"), "frame.target_field")
    ground_observables(question, frame)
    entities = index_records(frame["entities"], "frame.entities")
    for edge in index_records(frame.get("relations", []), "frame.relations").values():
        for endpoint in ("from", "to"):
            identifier = require_text(edge.get(endpoint), f"frame relation.{endpoint}")
            if identifier not in entities:
                raise CaseError("Frame relation endpoints must reference registered entities.")
    conditions = require_object(frame.get("conditions", {}), "frame.conditions")
    if any(value not in ("present", "absent", "unknown") for value in conditions.values()):
        raise CaseError("Frame conditions must use present, absent or unknown.")
    return _json(frame)


def _source_json(source: dict) -> str:
    require_object(source, "source")
    for key in ("id", "title", "field"):
        require_text(source.get(key), f"source.{key}")
    if source.get("reading_scope") not in ("metadata_only", "abstract_only"):
        raise CaseError("Source reading_scope must be metadata_only or abstract_only in this slice.")
    if not isinstance(source.get("excluded", False), bool):
        raise CaseError("Source excluded must be Boolean.")
    if source.get("abstract") is not None and not isinstance(source["abstract"], str):
        raise CaseError("Source abstract must be text or null.")
    return _json(source)


class ResearchStore:
    def __init__(self, path: Path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(path, timeout=5, isolation_level=None)
        self.connection.row_factory = sqlite3.Row
        try:
            self.connection.execute("PRAGMA foreign_keys = ON")
            version = self.connection.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                tables = self.connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
                if tables:
                    raise StoreError("Refusing to initialize an unrecognized existing database.")
                self.connection.executescript(Path(__file__).with_name("schema.sql").read_text())
            elif version != 1:
                raise StoreError(f"Unsupported database schema version {version}; no migration was attempted.")
        except Exception:
            self.connection.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        self.connection.close()

    @contextmanager
    def _transaction(self):
        self.connection.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise

    def _topic(self, topic_id: str):
        row = self.connection.execute("SELECT * FROM topics WHERE topic_id = ?", (topic_id,)).fetchone()
        if row is None:
            raise NotFound(f"Unknown topic {topic_id!r}.")
        return row

    def create_from_case(self, case: ResearchCase) -> dict:
        brief = require_object(case.payload.get("brief"), "input.brief")
        return self.create_topic(
            require_text(brief.get("original_question"), "brief.original_question"),
            case.payload.get("frame"), title=case.title, brief=brief,
            sources=list(index_records(case.payload.get("sources", []), "input.sources").values()),
        )

    def create_topic(self, question: str, frame: dict, *, title: str = "", brief=None, sources=()) -> dict:
        require_text(question, "original_question")
        if not isinstance(title, str):
            raise CaseError("Topic title must be text.")
        brief = {"original_question": question} if brief is None else require_object(brief, "brief")
        if brief.get("original_question") != question:
            raise CaseError("The brief must preserve the exact original question.")
        frame_json, brief_json = _frame_json(frame, question), _json(brief)
        source_records = index_records(list(sources), "sources")
        source_json = [(source_id, _source_json(source)) for source_id, source in source_records.items()]
        topic_id, frame_id, now = "topic_" + uuid4().hex, "frame_" + uuid4().hex, _now()
        with self._transaction():
            self.connection.execute("INSERT INTO topics VALUES (?, ?, ?, ?, ?, ?)",
                                    (topic_id, frame_id, title, question, brief_json, now))
            self.connection.execute("INSERT INTO frame_drafts VALUES (?, 1, ?, ?)", (topic_id, frame_json, now))
            for external_id, payload in source_json:
                self._save_source(topic_id, external_id, payload)
        return self.get_topic(topic_id)

    def list_topics(self) -> list[dict]:
        return [dict(row) for row in self.connection.execute(
            "SELECT topic_id, title, original_question, created_at FROM topics ORDER BY created_at, topic_id"
        )]

    def get_topic(self, topic_id: str) -> dict:
        row = self._topic(topic_id)
        draft = self.connection.execute("SELECT * FROM frame_drafts WHERE topic_id = ?", (topic_id,)).fetchone()
        versions = self.connection.execute(
            "SELECT version, draft_revision, confirmed_by, confirmed_at FROM frames WHERE topic_id = ? ORDER BY version",
            (topic_id,),
        )
        return {"topic_id": topic_id, "frame_id": row["frame_id"], "title": row["title"],
                "original_question": row["original_question"], "brief": json.loads(row["brief_json"]),
                "created_at": row["created_at"],
                "draft": {"revision": draft["revision"], "frame": json.loads(draft["frame_json"])},
                "confirmed_versions": [dict(version) for version in versions],
                "current_sources": self._current_source_refs(topic_id)}

    def save_draft(self, topic_id: str, frame: dict, *, expected_revision: int) -> dict:
        with self._transaction():
            topic = self._topic(topic_id)
            payload = _frame_json(frame, topic["original_question"])
            self._require_revision(topic_id, expected_revision)
            self.connection.execute(
                "UPDATE frame_drafts SET revision = revision + 1, frame_json = ?, updated_at = ? WHERE topic_id = ?",
                (payload, _now(), topic_id),
            )
        return self.get_topic(topic_id)["draft"]

    def _require_revision(self, topic_id: str, expected_revision: int):
        if type(expected_revision) is not int or expected_revision < 1:
            raise CaseError("expected_revision must be a positive integer.")
        draft = self.connection.execute("SELECT * FROM frame_drafts WHERE topic_id = ?", (topic_id,)).fetchone()
        if draft["revision"] != expected_revision:
            raise Conflict(f"Draft changed to revision {draft['revision']}; reload before saving or confirming.")
        return draft

    def _current_source_refs(self, topic_id: str) -> list[dict]:
        return [dict(row) for row in self.connection.execute(
            "SELECT s.source_id, s.external_id, MAX(v.version) AS version FROM sources s "
            "JOIN source_versions v USING (source_id) WHERE s.topic_id = ? GROUP BY s.source_id ORDER BY s.source_id",
            (topic_id,),
        )]

    def confirm_frame(self, topic_id: str, *, expected_revision: int, confirmed_by: str) -> dict:
        require_text(confirmed_by, "confirmed_by")
        with self._transaction():
            topic = self._topic(topic_id)
            draft = self._require_revision(topic_id, expected_revision)
            refs = self._current_source_refs(topic_id)
            existing = self.connection.execute(
                "SELECT version FROM frames WHERE topic_id = ? AND draft_revision = ?", (topic_id, expected_revision)
            ).fetchone()
            if existing:
                saved = self.get_frame(topic_id, existing["version"])
                saved_refs = [{key: source[key] for key in ("source_id", "external_id", "version")} for source in saved["sources"]]
                if refs != saved_refs:
                    raise Conflict("Sources changed since confirmation; save a new draft revision before confirming them.")
                return saved
            version = self.connection.execute(
                "SELECT COALESCE(MAX(version), 0) + 1 FROM frames WHERE topic_id = ?", (topic_id,)
            ).fetchone()[0]
            frame = json.loads(draft["frame_json"])
            if not frame["entities"] or not frame["observables"]:
                raise CaseError("A confirmed research frame needs at least one object and one observable.")
            frame["version"] = version
            for observable, check in zip(frame["observables"], ground_observables(topic["original_question"], frame)):
                observable["unit"] = check["unit"]
                observable["unit_check"] = check
            self.connection.execute("INSERT INTO frames VALUES (?, ?, ?, ?, ?, ?, ?)",
                                    (topic_id, version, expected_revision, _json(frame), topic["brief_json"], confirmed_by, _now()))
            self.connection.executemany("INSERT INTO frame_sources VALUES (?, ?, ?, ?)",
                                        [(topic_id, version, source["source_id"], source["version"]) for source in refs])
        return self.get_frame(topic_id, version)

    def get_frame(self, topic_id: str, version: int) -> dict:
        topic = self._topic(topic_id)
        if type(version) is not int or version < 1:
            raise CaseError("Frame version must be a positive integer.")
        row = self.connection.execute("SELECT * FROM frames WHERE topic_id = ? AND version = ?", (topic_id, version)).fetchone()
        if row is None:
            raise NotFound(f"Topic {topic_id!r} has no confirmed frame version {version}.")
        refs = self.connection.execute(
            "SELECT s.source_id, fs.source_version FROM frame_sources fs JOIN sources s USING (source_id) "
            "WHERE fs.topic_id = ? AND fs.frame_version = ? ORDER BY s.source_id", (topic_id, version)
        ).fetchall()
        return {"topic_id": topic_id, "frame_id": topic["frame_id"], "version": version,
                "draft_revision": row["draft_revision"], "original_question": topic["original_question"],
                "brief": json.loads(row["brief_json"]), "frame": json.loads(row["frame_json"]),
                "confirmed_by": row["confirmed_by"], "confirmed_at": row["confirmed_at"],
                "sources": [self.get_source(topic_id, ref["source_id"], ref["source_version"]) for ref in refs]}

    def save_source(self, topic_id: str, source: dict) -> dict:
        payload = _source_json(source)
        with self._transaction():
            self._topic(topic_id)
            source_id, version = self._save_source(topic_id, source["id"], payload)
        return self.get_source(topic_id, source_id, version)

    def _save_source(self, topic_id: str, external_id: str, payload: str):
        record = self.connection.execute(
            "SELECT source_id FROM sources WHERE topic_id = ? AND external_id = ?", (topic_id, external_id)
        ).fetchone()
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        if record is None:
            source_id, version = "source_" + uuid4().hex, 1
            self.connection.execute("INSERT INTO sources VALUES (?, ?, ?, ?)", (source_id, topic_id, external_id, _now()))
        else:
            source_id = record["source_id"]
            latest = self.connection.execute(
                "SELECT version, content_sha256 FROM source_versions WHERE source_id = ? ORDER BY version DESC LIMIT 1",
                (source_id,),
            ).fetchone()
            if latest["content_sha256"] == digest:
                return source_id, latest["version"]
            version = latest["version"] + 1
        self.connection.execute("INSERT INTO source_versions VALUES (?, ?, ?, ?, ?)", (source_id, version, payload, digest, _now()))
        return source_id, version

    def get_source(self, topic_id: str, source_id: str, version: int) -> dict:
        if type(version) is not int or version < 1:
            raise CaseError("Source version must be a positive integer.")
        row = self.connection.execute(
            "SELECT s.external_id, v.* FROM sources s JOIN source_versions v USING (source_id) "
            "WHERE s.topic_id = ? AND s.source_id = ? AND v.version = ?", (topic_id, source_id, version)
        ).fetchone()
        if row is None:
            raise NotFound("Source version does not exist in this topic.")
        return {"source_id": source_id, "external_id": row["external_id"], "version": version,
                "content_sha256": row["content_sha256"], "source": json.loads(row["payload_json"]),
                "created_at": row["created_at"]}
