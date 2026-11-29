from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import tempfile
from threading import Event
import unittest
from unittest.mock import patch

from hyperscience.contracts import CaseError, ResearchCase
from hyperscience.discovery_store import DiscoveryStore, advance_run
from hyperscience.storage import Conflict, NotFound, ResearchStore


ROOT = Path(__file__).resolve().parents[1]


class DiscoveryStoreTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "research.db"
        self.request = json.loads((ROOT / "examples/discovery-request.json").read_text())
        with DiscoveryStore(self.db) as store:
            self.topic = store.create_from_case(ResearchCase.load(ROOT / "fixtures/01-baseline.json"))
            self.topic_id = self.topic["topic_id"]
            self.frame = store.confirm_frame(self.topic_id, expected_revision=1, confirmed_by="test")

    def create(self, request=None):
        with DiscoveryStore(self.db) as store:
            return store.create_run(self.topic_id, self.request if request is None else request)

    def step(self, run, **kwargs):
        return advance_run(self.db, self.topic_id, run["run_id"], run["revision"], **kwargs)

    def test_batch_progress_receipts_and_history_survive_reopening(self):
        initial = self.create()
        current = initial
        while current["state"]["status"] not in {"completed", "failed", "cancelled"}:
            current = self.step(current)
        self.assertEqual(current["state"]["status"], "completed")
        self.assertEqual(current["state"]["usage"]["query_groups"], 3)
        self.assertEqual(current["state"]["usage"]["sources"], 3)
        self.assertEqual(current["state"]["usage"]["model_calls"], 0)
        self.assertEqual([s["status"] for s in current["state"]["sources"]],
                         ["awaiting_annotation", "reference_same_field", "reference_metadata"])
        attempts = [a for batch in current["batches"] for a in batch["provider_attempts"]]
        self.assertEqual(len([a for a in attempts if a["operation"] == "catalog"]), 1)
        self.assertEqual(attempts[0]["status"], "rate_limited")
        self.assertTrue(all(len(s["content_sha256"]) == 64 for s in current["state"]["sources"]))
        with DiscoveryStore(self.db) as store:
            self.assertEqual(store.get_run(self.topic_id, initial["run_id"], 1), initial)
            self.assertEqual(store.list_runs(self.topic_id), [current])
        with self.assertRaises(Conflict): self.step(current)

    def test_frame_library_and_source_snapshots_do_not_follow_later_changes(self):
        with DiscoveryStore(self.db) as store:
            source = next(s for s in self.topic["current_sources"] if s["external_id"] == "S-ERG")
            annotation = json.loads((ROOT / "examples/native-reserve.annotation.json").read_text())
            native = store.create_mechanism(self.topic_id, source["source_id"], 1, annotation, actor="test")
            native = store.review_mechanism(self.topic_id, native["native_id"], expected_version=1,
                                            action="verify", actor="test", note="Read the synthetic source.")
        initial = self.create()
        self.assertEqual(initial["request"]["library"][0]["status"], "needs_evidence")
        with DiscoveryStore(self.db) as store:
            frame = deepcopy(self.frame["frame"])
            frame["conditions"]["independent_failures"] = "absent"
            draft = store.save_draft(self.topic_id, frame, expected_revision=1)
            store.confirm_frame(self.topic_id, expected_revision=draft["revision"], confirmed_by="test")
            store.review_mechanism(self.topic_id, native["native_id"], expected_version=2,
                                   action="retire", actor="test", note="New review required.")
        current = self.step(initial)
        self.assertEqual(current["request"], initial["request"])
        self.assertEqual(current["request_sha256"], initial["request_sha256"])
        self.assertEqual(current["request"]["frame_snapshot"]["version"], 1)
        self.assertEqual(current["request"]["library"][0]["mechanism"]["version"], 2)

    def test_caps_bound_queries_sources_and_mechanism_pool_without_claiming_deep_work(self):
        for budget, expected_queries, expected_sources, reason in (
                ({"query_groups": 0}, 0, 0, "query_group_cap"),
                ({"sources": 0}, 0, 0, "source_cap"),
                ({"query_groups": 1}, 1, 1, "query_group_cap"),
                ({"sources": 1}, 1, 1, "source_cap")):
            with self.subTest(budget=budget):
                request = deepcopy(self.request)
                request["budget"] = budget
                current = self.step(self.create(request))
                self.assertEqual(current["state"]["status"], "completed")
                self.assertEqual(current["state"]["usage"]["query_groups"], expected_queries)
                self.assertEqual(current["state"]["usage"]["sources"], expected_sources)
                self.assertIn(reason, current["state"]["reasons"])
                self.assertEqual(current["state"]["usage"]["deep_evaluations"], 0)
                self.assertEqual(current["state"]["usage"]["priority_comparisons"], 0)

    def test_zero_results_are_not_misreported_as_no_scientific_mechanism_exists(self):
        request = deepcopy(self.request)
        request.pop("replay")
        request["catalog"] = {"version": "empty-local", "sources": []}
        request["queries"] = request["queries"][:1]
        current = self.step(self.create(request))
        self.assertEqual(current["state"]["status"], "completed")
        self.assertIn("no_sources_in_searched_scope", current["state"]["reasons"])
        self.assertIn("no_verified_transfer_mechanisms_in_frozen_library", current["state"]["reasons"])
        self.assertFalse(current["auto_execute"])

    def test_cancel_queued_run_prevents_all_work(self):
        initial = self.create()
        with DiscoveryStore(self.db) as store:
            stopped = store.stop_run(self.topic_id, initial["run_id"], expected_revision=1, actor="test", note="Stop.")
        self.assertEqual(stopped["state"]["status"], "cancelled")
        with self.assertRaises(Conflict): self.step(stopped)
        self.assertEqual(stopped["state"]["usage"]["query_groups"], 0)

    def test_cancel_during_provider_work_preserves_receipt_and_prevents_fallback(self):
        initial = self.create()
        entered, release = Event(), Event()
        calls = []
        def held(observation):
            calls.append(observation["operation"])
            entered.set()
            if not release.wait(5): raise TimeoutError()
            return observation
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(self.step, initial, transport=held)
            try:
                self.assertTrue(entered.wait(5))
                with DiscoveryStore(self.db) as store:
                    running = store.get_run(self.topic_id, initial["run_id"])
                    self.assertTrue(running["state"]["in_flight"])
                    stopped = store.stop_run(self.topic_id, initial["run_id"], expected_revision=running["revision"],
                                             actor="test", note="Cancel during catalog replay.")
                self.assertEqual(stopped["state"]["status"], "cancelled")
            finally:
                release.set()
            current = future.result(timeout=5)
        self.assertEqual(calls, ["catalog"])
        self.assertEqual(current["state"]["status"], "cancelled")
        self.assertFalse(current["state"]["in_flight"])
        self.assertEqual(current["state"]["sources"], [])
        self.assertEqual(current["batches"][0]["status"], "discarded_after_stop")
        self.assertEqual(current["batches"][0]["provider_attempts"][0]["status"], "rate_limited")

    def test_competing_advances_cannot_duplicate_a_batch_or_budget_reservation(self):
        initial = self.create()
        def step_once(_):
            try: return self.step(initial)
            except Conflict: return "conflict"
        with ThreadPoolExecutor(max_workers=2) as executor:
            outcomes = list(executor.map(step_once, range(2)))
        self.assertEqual(outcomes.count("conflict"), 1)
        current = next(outcome for outcome in outcomes if isinstance(outcome, dict))
        self.assertEqual(len(current["batches"]), 1)
        self.assertEqual(current["state"]["usage"]["query_groups"], 1)

    def test_stop_after_a_batch_keeps_previous_sources_and_cannot_reuse_stale_revision(self):
        initial = self.create()
        current = self.step(initial)
        with DiscoveryStore(self.db) as store:
            with self.assertRaises(Conflict):
                store.stop_run(self.topic_id, initial["run_id"], expected_revision=1, actor="test", note="stale")
            stopped = store.stop_run(self.topic_id, initial["run_id"], expected_revision=current["revision"], actor="test", note="Enough sources.")
        self.assertEqual(stopped["state"]["sources"], current["state"]["sources"])

    def test_unexpected_worker_failure_is_durable_and_interrupted_claim_can_be_stopped(self):
        initial = self.create()
        def broken(_): raise RuntimeError("secret exception contents")
        failed = self.step(initial, transport=broken)
        self.assertEqual(failed["state"]["status"], "failed")
        self.assertEqual(failed["batches"][0]["error_kind"], "RuntimeError")
        self.assertNotIn("secret exception contents", json.dumps(failed))
        initial = self.create()
        with DiscoveryStore(self.db) as store:
            store.claim_batch(self.topic_id, initial["run_id"], 1)
            current = store.get_run(self.topic_id, initial["run_id"])
            stopped = store.stop_run(self.topic_id, initial["run_id"], expected_revision=current["revision"],
                                     actor="test", note="Worker was interrupted; no automatic repeat.", action="fail")
        self.assertEqual(stopped["state"]["status"], "failed")
        with self.assertRaises(Conflict): self.step(stopped)

    def test_duplicate_sources_are_not_duplicated_and_attempts_still_use_budget(self):
        request = deepcopy(self.request)
        request["queries"] = [request["queries"][0]] * 2
        current = self.step(self.step(self.create(request)))
        self.assertEqual(len(current["state"]["sources"]), 1)
        self.assertEqual(current["state"]["usage"]["sources"], 2)
        self.assertTrue(current["batches"][1]["source_receipts"][0]["duplicate_in_run"])

    def test_run_ownership_and_all_history_tables_are_immutable(self):
        current = self.step(self.create())
        with DiscoveryStore(self.db) as store:
            with self.assertRaises(NotFound): store.get_run("another-topic", current["run_id"])
            with self.assertRaises(NotFound): store.get_run(self.topic_id, current["run_id"], 100)
            for table in ("discovery_runs", "discovery_events", "discovery_batches"):
                with self.subTest(table=table), self.assertRaises(sqlite3.IntegrityError):
                    store.connection.execute(f"DELETE FROM {table}")

    def test_malformed_second_response_keeps_the_first_receipt(self):
        initial = self.create()
        def malformed(observation):
            return observation if observation["operation"] == "catalog" else {**observation, "http_status": True}
        failed = self.step(initial, transport=malformed)
        self.assertEqual(failed["state"]["status"], "failed")
        attempts = failed["batches"][0]["provider_attempts"]
        self.assertEqual([a["status"] for a in attempts], ["rate_limited", "failed"])
        self.assertEqual(attempts[-1]["error_kind"], "CaseError")

    def test_library_cap_and_scope_apply_to_real_mechanism_records(self):
        with DiscoveryStore(self.db) as store:
            source = next(s for s in self.topic["current_sources"] if s["external_id"] == "S-ERG")
            annotation = json.loads((ROOT / "examples/native-reserve.annotation.json").read_text())
            for _ in range(2):
                store.create_mechanism(self.topic_id, source["source_id"], 1, annotation, actor="test")
        request = deepcopy(self.request)
        request["budget"] = {"mechanisms": 1}
        run = self.create(request)
        self.assertEqual(len(run["request"]["library"]), 1)
        self.assertEqual(run["state"]["usage"]["mechanisms"], 1)
        self.assertEqual(run["request"]["omitted_mechanisms"][0]["reason"], "mechanism_cap")
        request["consent"]["reading_scopes"] = ["metadata_only"]
        run = self.create(request)
        self.assertEqual(run["request"]["library"], [])
        self.assertTrue(all(m["reason"] == "outside_consent" for m in run["request"]["omitted_mechanisms"]))
        self.assertNotIn("With independent failures", json.dumps(run))

    def test_new_run_cannot_reenable_withdrawn_or_changed_evidence_from_old_frame(self):
        for excluded, expected in ((False, "source_version_changed"), (True, "excluded")):
            with self.subTest(excluded=excluded):
                with DiscoveryStore(self.db) as store:
                    # Resolve by external ID; frame source ordering is not a scientific contract.
                    source = deepcopy(next(s["source"] for s in self.frame["sources"] if s["external_id"] == "S-ERG"))
                    source.update(excluded=excluded, abstract=source["abstract"] + " Updated record.")
                    store.save_source(self.topic_id, source)
                current = self.step(self.create())
                receipt = current["state"]["sources"][0]
                self.assertEqual(receipt["status"], expected)
                self.assertIn("pinned_source_has_newer_version", receipt["eligibility_reasons"])


class DiscoveryMigrationTests(unittest.TestCase):
    def test_v2_upgrade_preserves_records_and_rolls_back_failed_ddl(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "old.db"
            with patch.object(ResearchStore, "_upgrade_discovery", return_value=None):
                with ResearchStore(path) as store:
                    topic = store.create_from_case(ResearchCase.load(ROOT / "fixtures/01-baseline.json"))
                    self.assertEqual(store.connection.execute("PRAGMA user_version").fetchone()[0], 2)
            original = Path.read_text
            def broken(path, *args, **kwargs):
                if path.name == "migration_3.sql":
                    return "CREATE TABLE partial_discovery (id TEXT);\nPRAGMA user_version = 3;\nINVALID SQL;\n"
                return original(path, *args, **kwargs)
            with patch.object(Path, "read_text", broken), self.assertRaises(sqlite3.Error): ResearchStore(path)
            with sqlite3.connect(path) as db:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 2)
                self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='partial_discovery'").fetchone())
            with DiscoveryStore(path) as store:
                self.assertEqual(store.get_topic(topic["topic_id"]), topic)
                self.assertEqual(store.list_runs(topic["topic_id"]), [])
                self.assertEqual(store.connection.execute("PRAGMA user_version").fetchone()[0], 3)
