from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from hyperscience.contracts import CaseError, ResearchCase
from hyperscience.storage import Conflict, NotFound, ResearchStore, StoreError


ROOT = Path(__file__).resolve().parents[1]


class MechanismStoreTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "research.db"
        self.store = ResearchStore(self.path)
        self.addCleanup(self.store.close)
        self.case = ResearchCase.load(ROOT / "fixtures/01-baseline.json")
        self.topic = self.store.create_from_case(self.case)
        self.topic_id = self.topic["topic_id"]
        self.source = next(s for s in self.topic["current_sources"] if s["external_id"] == "S-ERG")
        self.annotation = json.loads((ROOT / "examples/native-reserve.annotation.json").read_text())

    def create(self):
        return self.store.create_mechanism(self.topic_id, self.source["source_id"], 1, self.annotation, actor="synthetic-test")

    def review(self, record, action="verify"):
        return self.store.review_mechanism(self.topic_id, record["native_id"], expected_version=record["version"],
                                           action=action, actor="synthetic-reviewer", note="Checked source wording; not empirical validation.")

    def test_verify_retire_and_reopen_are_new_immutable_versions(self):
        proposed = self.create()
        verified = self.review(proposed)
        retired = self.review(verified, "retire")
        self.assertEqual([proposed["state"], verified["state"], retired["state"]], ["proposed", "verified", "retired"])
        self.assertEqual(retired["version"], 3)
        self.assertEqual(verified["checks"]["empirical_status"], "unknown")
        self.assertEqual(self.store.get_mechanism(self.topic_id, proposed["native_id"], 1), proposed)
        with self.assertRaises(Conflict): self.review(retired)
        revised = self.store.revise_mechanism(self.topic_id, retired["native_id"], 1, self.annotation,
                                             expected_version=3, actor="reviewer", note="Reopen this interpretation for another review.")
        self.assertEqual(revised["state"], "proposed")
        self.assertEqual(revised["version"], 4)
        self.assertEqual(revised["checks"]["source_faithfulness"], "needs_human_review")
        with ResearchStore(self.path) as reopened:
            self.assertEqual(reopened.get_mechanism(self.topic_id, proposed["native_id"], 2), verified)
        for statement in ("UPDATE mechanism_versions SET state='verified'", "DELETE FROM mechanism_versions", "DELETE FROM mechanisms"):
            with self.subTest(statement=statement), self.assertRaises(sqlite3.IntegrityError):
                self.store.connection.execute(statement)

    def test_source_updates_preserve_old_card_and_require_new_extraction_before_verification(self):
        old = self.create()
        source = deepcopy(self.case.payload["sources"][0])
        source["abstract"] += " A later observation remains undecided."
        self.store.save_source(self.topic_id, source)
        with self.assertRaises(Conflict): self.review(old)
        self.assertEqual(self.store.get_mechanism(self.topic_id, old["native_id"]), old)
        revised = self.store.revise_mechanism(self.topic_id, old["native_id"], 2, self.annotation,
                                             expected_version=1, actor="test", note="Use updated abstract.")
        self.assertEqual(revised["source_reference"]["version"], 2)
        self.assertEqual(self.review(revised)["state"], "verified")
        self.assertEqual(self.store.get_mechanism(self.topic_id, old["native_id"], 1), old)

    def test_source_exclusion_blocks_current_library_without_erasing_history(self):
        verified = self.review(self.create())
        self.store.confirm_frame(self.topic_id, expected_revision=1, confirmed_by="test")
        source = deepcopy(self.case.payload["sources"][0])
        source["excluded"] = True
        self.store.save_source(self.topic_id, source)
        screened = self.store.screen_mechanisms(self.topic_id, 1)["records"][0]
        self.assertEqual(screened["status"], "unavailable")
        self.assertIn("source_excluded", screened["reasons"])
        self.assertEqual(self.store.get_mechanism(self.topic_id, verified["native_id"], verified["version"]), verified)
        with self.assertRaises(CaseError):
            self.store.create_mechanism(self.topic_id, self.source["source_id"], 2, self.annotation, actor="test")

    def test_source_only_context_is_unchanged_by_a_target_frame_edit(self):
        context = self.store.get_extraction_context(self.topic_id, self.source["source_id"], 1)
        frame = deepcopy(self.topic["draft"]["frame"])
        frame["target_field"] = "A new unrelated field"
        frame["conditions"] = {"new_target_assumption": "present"}
        self.store.save_draft(self.topic_id, frame, expected_revision=1)
        self.assertEqual(self.store.get_extraction_context(self.topic_id, self.source["source_id"], 1), context)
        self.assertNotIn("original_question", json.dumps(context))

    def test_failed_extraction_does_not_leave_a_partial_identity(self):
        proposal = deepcopy(self.annotation)
        proposal["quote"] = "This quote does not occur in the source."
        with self.assertRaises(CaseError):
            self.store.create_mechanism(self.topic_id, self.source["source_id"], 1, proposal, actor="test")
        self.assertEqual(self.store.list_mechanisms(self.topic_id), [])
        self.assertEqual(self.store.connection.execute("SELECT COUNT(*) FROM mechanisms").fetchone()[0], 0)

    def test_record_and_source_ids_cannot_cross_topic_boundaries(self):
        record = self.create()
        other = self.store.create_from_case(self.case)["topic_id"]
        with self.assertRaises(NotFound): self.store.get_mechanism(other, record["native_id"], 1)
        with self.assertRaises(NotFound): self.store.create_mechanism(other, self.source["source_id"], 1, self.annotation, actor="test")
        with self.assertRaises(CaseError): self.store.get_mechanism(self.topic_id, record["native_id"], True)

    def test_two_concurrent_reviews_accept_one_version_and_reject_the_other(self):
        record = self.create()
        def attempt(_):
            with ResearchStore(self.path) as store:
                try:
                    return store.review_mechanism(self.topic_id, record["native_id"], expected_version=1,
                                                  action="verify", actor="test", note="Review wording.")["version"]
                except Conflict:
                    return "conflict"
        with ThreadPoolExecutor() as pool:
            results = list(pool.map(attempt, range(2)))
        self.assertCountEqual(results, [2, "conflict"])
        self.assertEqual(self.store.get_mechanism(self.topic_id, record["native_id"])["version"], 2)

    def test_same_field_stays_reference_and_known_cross_field_conflicts_block(self):
        self.review(self.create())
        frame = deepcopy(self.topic["draft"]["frame"])
        frame["target_field"] = " INDUSTRIAL  ENGINEERING "
        self.store.save_draft(self.topic_id, frame, expected_revision=1)
        self.store.confirm_frame(self.topic_id, expected_revision=2, confirmed_by="test")
        self.assertEqual(self.store.screen_mechanisms(self.topic_id, 1)["records"][0]["status"], "reference")
        frame["target_field"] = "Emergency logistics"
        frame["conditions"]["independent_failures"] = "absent"
        self.store.save_draft(self.topic_id, frame, expected_revision=2)
        self.store.confirm_frame(self.topic_id, expected_revision=3, confirmed_by="test")
        result = self.store.screen_mechanisms(self.topic_id, 2)
        self.assertEqual(result["records"][0]["status"], "blocked")
        self.assertFalse(result["ranked"])
        self.assertFalse(result["auto_execute"])

    def test_pairs_compare_structure_and_scope_without_deduplicating_by_name(self):
        examples = json.loads((ROOT / "examples/mechanism-pairs.json").read_text())["records"]
        records = []
        for example in examples:
            source = self.store.save_source(self.topic_id, example["source"])
            records.append(self.store.create_mechanism(self.topic_id, source["source_id"], 1, example["annotation"], actor="test"))
        a, b, c = records
        compare = lambda left, right: self.store.compare_mechanisms(self.topic_id, left["native_id"], 1, right["native_id"], 1)
        self.assertFalse(compare(a, b)["same_structure"])
        self.assertTrue(compare(a, c)["same_structure"])
        self.assertFalse(compare(a, c)["same_declared_scope"])
        self.assertEqual(compare(a, c)["status"], "review_required")
        self.assertEqual(compare(a, c)["independent_publications"], "not_established")
        self.assertFalse(compare(a, a)["distinct_source_records"])
        self.assertEqual(len(self.store.list_mechanisms(self.topic_id)), 3)

    def test_new_mechanism_source_cannot_be_substituted_into_an_old_frame(self):
        self.store.confirm_frame(self.topic_id, expected_revision=1, confirmed_by="test")
        source = deepcopy(self.case.payload["sources"][0])
        source["abstract"] += " New source version."
        self.store.save_source(self.topic_id, source)
        created = self.store.create_mechanism(self.topic_id, self.source["source_id"], 2, self.annotation, actor="test")
        self.review(created)
        result = self.store.screen_mechanisms(self.topic_id, 1)["records"][0]
        self.assertEqual(result["status"], "unavailable")
        self.assertIn("source_not_pinned_to_frame", result["reasons"])


class MechanismMigrationTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / "v1.db"
        with patch.object(ResearchStore, "_upgrade_mechanisms", return_value=None):
            with ResearchStore(self.path) as old:
                self.topic = old.create_from_case(ResearchCase.load(ROOT / "fixtures/01-baseline.json"))
                self.frame = old.confirm_frame(self.topic["topic_id"], expected_revision=1, confirmed_by="old-review")
                self.topic = old.get_topic(self.topic["topic_id"])
                self.assertEqual(old.connection.execute("PRAGMA user_version").fetchone()[0], 1)

    def test_real_v1_records_and_pinned_frames_survive_upgrade(self):
        with ResearchStore(self.path) as upgraded:
            self.assertEqual(upgraded.connection.execute("PRAGMA user_version").fetchone()[0], 3)
            self.assertEqual(upgraded.get_topic(self.topic["topic_id"]), self.topic)
            self.assertEqual(upgraded.get_frame(self.topic["topic_id"], 1), self.frame)
            self.assertEqual(upgraded.list_mechanisms(self.topic["topic_id"]), [])

    def test_migration_failure_rolls_back_schema_and_preserves_old_data(self):
        original = Path.read_text
        def injected(path, *args, **kwargs):
            if path.name == "migration_2.sql":
                return "CREATE TABLE partial_migration (id TEXT);\nPRAGMA user_version = 2;\nINVALID SQL;\n"
            return original(path, *args, **kwargs)
        with patch.object(Path, "read_text", injected), self.assertRaises(sqlite3.Error):
            ResearchStore(self.path)
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 1)
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='partial_migration'").fetchone())
            self.assertEqual(db.execute("SELECT original_question FROM topics").fetchone()[0], self.topic["original_question"])

    def test_two_connections_upgrade_once(self):
        def open_store(_):
            with ResearchStore(self.path) as store:
                return store.connection.execute("PRAGMA user_version").fetchone()[0]
        with ThreadPoolExecutor() as pool:
            self.assertEqual(list(pool.map(open_store, range(2))), [3, 3])

    def test_unrecognized_database_with_a_known_version_is_not_modified(self):
        path = Path(self.folder.name) / "foreign.db"
        with sqlite3.connect(path) as db:
            db.execute("CREATE TABLE other (value TEXT)")
            db.execute("PRAGMA user_version = 1")
        with self.assertRaises(StoreError): ResearchStore(path)
        with sqlite3.connect(path) as db:
            self.assertEqual(db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall(), [("other",)])
