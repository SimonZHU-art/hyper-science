from copy import deepcopy
from pathlib import Path
import sqlite3
import tempfile
import unittest

from hyperscience.contracts import CaseError, ResearchCase
from hyperscience.evaluation import evaluate_case
from hyperscience.storage import Conflict, NotFound, ResearchStore, StoreError


ROOT = Path(__file__).resolve().parents[1]


class ResearchStoreTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "research.sqlite3"
        self.store = ResearchStore(self.path)
        self.addCleanup(self.store.close)
        self.case = ResearchCase.load(ROOT / "fixtures/01-baseline.json")
        self.topic = self.store.create_from_case(self.case)
        self.topic_id = self.topic["topic_id"]

    def confirm(self, revision=1):
        return self.store.confirm_frame(self.topic_id, expected_revision=revision, confirmed_by="test-reviewer")

    def test_import_does_not_confirm_or_change_the_original_input(self):
        original = deepcopy(self.case.payload)
        question = "  原始问题：\nKeep spacing.  "
        topic = self.store.create_topic(question, self.case.payload["frame"])
        self.assertEqual(topic["original_question"], question)
        self.assertEqual(topic["confirmed_versions"], [])
        self.assertEqual(topic["draft"]["revision"], 1)
        self.assertEqual(self.case.payload, original)
        with self.assertRaises(NotFound):
            self.store.get_frame(topic["topic_id"], 1)

    def test_two_frames_and_exact_question_survive_closing_and_reopening(self):
        first = self.confirm()
        second_draft = deepcopy(self.case.payload["frame"])
        second_draft["conditions"]["independent_failures"] = "absent"
        self.store.save_draft(self.topic_id, second_draft, expected_revision=1)
        second = self.confirm(2)
        with ResearchStore(self.path) as reopened:
            self.assertEqual(reopened.get_frame(self.topic_id, 1), first)
            self.assertEqual(reopened.get_frame(self.topic_id, 2), second)
            self.assertEqual(second["version"], 2)
            self.assertEqual(second["frame"]["version"], 2)
            self.assertEqual(first["frame_id"], second["frame_id"])
            self.assertEqual(first["frame"]["conditions"]["independent_failures"], "unknown")
            self.assertEqual(second["frame"]["conditions"]["independent_failures"], "absent")
            self.assertEqual(reopened.get_topic(self.topic_id)["original_question"], self.case.payload["brief"]["original_question"])

    def test_confirmation_grounds_units_without_changing_the_editable_proposal(self):
        first = self.confirm()
        self.assertEqual(first["frame"]["observables"][0]["unit"], "minutes")
        self.assertIsNone(self.store.get_topic(self.topic_id)["draft"]["frame"]["observables"][0]["unit"])
        proposed = deepcopy(self.case.payload["frame"])
        proposed["observables"][0]["unit"] = "hours"
        self.store.save_draft(self.topic_id, proposed, expected_revision=1)
        second = self.confirm(2)
        self.assertIsNone(second["frame"]["observables"][0]["unit"])
        self.assertEqual(second["frame"]["observables"][0]["unit_check"]["status"], "conflict")

    def test_stale_editor_cannot_overwrite_or_confirm_another_revision(self):
        with ResearchStore(self.path) as other:
            other.save_draft(self.topic_id, self.case.payload["frame"], expected_revision=1)
        with self.assertRaises(Conflict):
            self.store.save_draft(self.topic_id, self.case.payload["frame"], expected_revision=1)
        with self.assertRaises(Conflict):
            self.confirm(1)
        self.assertEqual(self.store.get_topic(self.topic_id)["draft"]["revision"], 2)

    def test_duplicate_confirmation_is_idempotent_until_sources_change(self):
        first = self.confirm()
        self.assertEqual(self.confirm(), first)
        source = deepcopy(self.case.payload["sources"][0])
        source["excluded"] = True
        self.store.save_source(self.topic_id, source)
        with self.assertRaisesRegex(Conflict, "Sources changed"):
            self.confirm()
        self.assertEqual(len(self.store.get_topic(self.topic_id)["confirmed_versions"]), 1)

    def test_new_source_version_does_not_rewrite_the_first_frames_evidence(self):
        first = self.confirm()
        source = deepcopy(self.case.payload["sources"][0])
        source["abstract"] = "Updated abstract with different evidence."
        saved = self.store.save_source(self.topic_id, source)
        self.assertEqual(saved["version"], 2)
        self.assertEqual(self.store.save_source(self.topic_id, source), saved)
        self.assertEqual(self.store.get_frame(self.topic_id, 1), first)
        self.store.save_draft(self.topic_id, self.case.payload["frame"], expected_revision=1)
        second = self.confirm(2)
        old = next(item for item in first["sources"] if item["external_id"] == source["id"])
        new = next(item for item in second["sources"] if item["external_id"] == source["id"])
        self.assertEqual(old["source_id"], new["source_id"])
        self.assertEqual((old["version"], new["version"]), (1, 2))
        self.assertNotEqual(old["content_sha256"], new["content_sha256"])
        self.assertEqual(old["source"]["abstract"], self.case.payload["sources"][0]["abstract"])

    def test_same_external_source_id_in_two_topics_has_separate_identity(self):
        another = self.store.create_from_case(self.case)
        first_id = self.topic["current_sources"][0]["source_id"]
        self.assertNotIn(first_id, [s["source_id"] for s in another["current_sources"]])
        with self.assertRaises(NotFound):
            self.store.get_source(another["topic_id"], first_id, 1)
        self.assertEqual(len(self.store.list_topics()), 2)

    def test_sql_rejects_changes_to_confirmed_history_and_original_question(self):
        self.confirm()
        statements = [
            "UPDATE topics SET original_question = 'replacement'",
            "UPDATE topics SET frame_id = 'replacement'",
            "UPDATE frames SET frame_json = '{}'", "DELETE FROM frames",
            "UPDATE sources SET external_id = 'replacement'", "DELETE FROM sources",
            "UPDATE source_versions SET payload_json = '{}'", "DELETE FROM source_versions",
            "UPDATE frame_sources SET source_version = 2", "DELETE FROM frame_sources",
        ]
        for statement in statements:
            with self.subTest(statement=statement), self.assertRaises(sqlite3.IntegrityError):
                self.store.connection.execute(statement)

    def test_failed_confirmation_rolls_back_frame_and_source_links_together(self):
        self.store.connection.execute(
            "CREATE TRIGGER inject_failure BEFORE INSERT ON frame_sources BEGIN SELECT RAISE(ABORT, 'injected failure'); END"
        )
        with self.assertRaisesRegex(sqlite3.IntegrityError, "injected failure"):
            self.confirm()
        self.assertEqual(self.store.get_topic(self.topic_id)["confirmed_versions"], [])
        self.assertEqual(self.store.connection.execute("SELECT COUNT(*) FROM frame_sources").fetchone()[0], 0)
        self.store.connection.execute("DROP TRIGGER inject_failure")
        self.assertEqual(self.confirm()["version"], 1)

    def test_invalid_import_does_not_leave_a_partial_topic(self):
        payload = deepcopy(self.case.payload)
        payload["sources"][1]["reading_scope"] = "imaginary_scope"
        case = ResearchCase.from_dict({"case_id": "new", "input": payload})
        with self.assertRaises(CaseError):
            self.store.create_from_case(case)
        self.assertEqual(len(self.store.list_topics()), 1)
        frame = deepcopy(self.case.payload["frame"])
        frame["relations"] = [{"id": "edge", "from": "T1", "to": "unregistered"}]
        with self.assertRaises(CaseError):
            self.store.save_draft(self.topic_id, frame, expected_revision=1)
        self.assertEqual(self.store.get_topic(self.topic_id)["draft"]["revision"], 1)

    def test_saved_first_frame_can_replay_after_later_conditions_change(self):
        self.confirm()
        revised = deepcopy(self.case.payload["frame"])
        revised["conditions"]["independent_failures"] = "absent"
        self.store.save_draft(self.topic_id, revised, expected_revision=1)
        self.confirm(2)
        with ResearchStore(self.path) as reopened:
            for version, status in ((1, "needs_evidence"), (2, "blocked")):
                saved = reopened.get_frame(self.topic_id, version)
                payload = deepcopy(self.case.payload)
                payload["frame"], payload["brief"] = saved["frame"], saved["brief"]
                payload["sources"] = [{**s["source"], "version": s["version"]} for s in saved["sources"]]
                result = evaluate_case(ResearchCase.from_dict({"case_id": "persisted-case", "input": payload}))
                self.assertEqual(result["status"], status)
                self.assertEqual(result["evidence_check"]["anchor"]["source_version"], 1)

    def test_unknown_or_future_database_is_not_overwritten(self):
        for version in (0, 99):
            path = Path(self.folder.name) / f"foreign-{version}.db"
            with sqlite3.connect(path) as database:
                database.execute("CREATE TABLE keep_me (value TEXT)")
                database.execute("INSERT INTO keep_me VALUES ('preserved')")
                database.execute(f"PRAGMA user_version = {version}")
            with self.assertRaises(StoreError):
                ResearchStore(path)
            with sqlite3.connect(path) as database:
                self.assertEqual(database.execute("SELECT value FROM keep_me").fetchone()[0], "preserved")


if __name__ == "__main__":
    unittest.main()
