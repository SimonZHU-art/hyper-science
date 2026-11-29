from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from hyperscience.api import create_app
from hyperscience.service import ResearchService
from tools.check import errors_for


ROOT = Path(__file__).resolve().parents[1]


class ResearchApiTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.database = Path(self.folder.name) / "api.sqlite3"
        self.app = create_app(self.database)
        self.client = self.enterContext(TestClient(self.app))
        self.case = json.loads((ROOT / "fixtures/01-baseline.json").read_text())

    def request_ok(self, method, path, body=None, status=200):
        response = self.client.request(method, path, json=body)
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    def import_topic(self):
        return self.request_ok("POST", "/api/topics/import", self.case, status=201)

    def confirm(self, topic_id, revision=1):
        return self.request_ok("POST", f"/api/topics/{topic_id}/frames",
                               {"expected_revision": revision, "confirmed_by": "synthetic-test"})

    def mapping_request(self):
        return {"case_id": "saved-http-case", "native": self.case["input"]["native"], "draft": self.case["input"]["draft"]}

    def assert_error(self, response, status, code):
        self.assertEqual(response.status_code, status, response.text)
        payload = response.json()
        self.assertEqual(payload["error"]["code"], code)
        self.assertTrue(payload["error"]["message"])
        self.assertIsInstance(payload["error"]["details"], list)
        return payload["error"]

    def test_liveness_and_openapi_describe_the_local_service(self):
        self.assertEqual(self.request_ok("GET", "/api/health")["mode"], "offline")
        specification = self.request_ok("GET", "/api/openapi.json")
        self.assertIn("/api/topics/{topic_id}/frames/{version}/evaluate", specification["paths"])
        confirmation = specification["components"]["schemas"]["FrameConfirmation"]
        self.assertFalse(confirmation["additionalProperties"])
        self.assertIn("expected_revision", confirmation["required"])

    def test_import_is_an_unconfirmed_draft_with_original_source_ids(self):
        topic = self.import_topic()
        self.assertEqual(topic["original_question"], self.case["input"]["brief"]["original_question"])
        self.assertEqual(topic["confirmed_versions"], [])
        self.assertEqual({s["external_id"] for s in topic["current_sources"]}, {"S-ERG", "S-LOG", "S-META"})
        self.assertEqual(self.request_ok("GET", f"/api/topics/{topic['topic_id']}"), topic)
        self.assertEqual(len(self.request_ok("GET", "/api/topics")), 1)

    def test_example_route_serves_unchanged_synthetic_input_without_creating_records(self):
        self.assertEqual(self.request_ok("GET", "/api/examples/baseline"), self.case)
        self.assertEqual(self.request_ok("GET", "/api/topics"), [])

    def test_empty_intake_can_be_saved_but_not_confirmed_before_an_outcome_exists(self):
        topic = self.request_ok("POST", "/api/topics", {
            "original_question": "Which intervention changes wait time?",
            "frame": {"target_field": "Logistics", "entities": [], "observables": []},
        }, status=201)
        self.assert_error(self.client.post(f"/api/topics/{topic['topic_id']}/frames", json={
            "expected_revision": 1, "confirmed_by": "test",
        }), 422, "invalid_input")
        self.assertEqual(self.request_ok("GET", f"/api/topics/{topic['topic_id']}")["confirmed_versions"], [])

    def test_built_ui_and_assets_share_origin_without_shadowing_api_errors(self):
        web_root = Path(self.folder.name) / "web"
        web_root.mkdir()
        (web_root / "index.html").write_text('<!doctype html><title>Test workbench</title>', encoding="utf-8")
        (web_root / "app.js").write_text('const marker = "local";', encoding="utf-8")
        with TestClient(create_app(self.database, frontend=web_root)) as client:
            self.assertIn("Test workbench", client.get("/").text)
            self.assertEqual(client.get("/app.js").status_code, 200)
            self.assertEqual(client.get("/api/health").json()["mode"], "offline")
            self.assert_error(client.get("/api/missing"), 404, "not_found")
            self.assert_error(client.post("/api/topics", json={}), 422, "validation_error")

    def test_new_question_and_record_extensions_survive_http_without_normalization(self):
        question = "  新的研究问题？\n保留换行与空格。  "
        frame = deepcopy(self.case["input"]["frame"])
        frame["researcher_note"] = {"scope": "a new setting"}
        topic = self.request_ok("POST", "/api/topics", {"original_question": question, "frame": frame}, status=201)
        self.assertEqual(topic["original_question"], question)
        self.assertEqual(topic["draft"]["frame"]["researcher_note"], frame["researcher_note"])
        saved = self.confirm(topic["topic_id"])
        self.assertIsNone(saved["frame"]["observables"][0]["unit"])
        self.assertEqual(saved["sources"], [])

    def test_body_types_are_strict_and_extra_authority_is_rejected(self):
        topic = self.import_topic()
        path = f"/api/topics/{topic['topic_id']}/frames"
        for revision in ("1", True, 1.0):
            with self.subTest(revision=revision):
                error = self.assert_error(self.client.post(path, json={"expected_revision": revision, "confirmed_by": "test"}),
                                          422, "validation_error")
                self.assertIn("expected_revision", error["details"][0]["location"])
        self.assert_error(self.client.post(path, json={"expected_revision": 1, "confirmed_by": "test", "auto_execute": True}),
                          422, "validation_error")
        body = deepcopy(self.case)
        body["input"]["sources"][0]["excluded"] = "false"
        self.assert_error(self.client.post("/api/topics/import", json=body), 422, "validation_error")
        self.assertEqual(self.request_ok("GET", f"/api/topics/{topic['topic_id']}")["confirmed_versions"], [])

    def test_malformed_json_has_a_structured_error_without_echoing_the_body(self):
        response = self.client.post("/api/topics", content='{"private_note":"do-not-echo",', headers={"Content-Type": "application/json"})
        self.assert_error(response, 422, "validation_error")
        self.assertNotIn("do-not-echo", response.text)
        self.assertNotIn("Traceback", response.text)

    def test_invalid_graph_does_not_create_a_partial_topic(self):
        body = deepcopy(self.case)
        body["input"]["frame"]["relations"] = [{"id": "edge", "from": "T1", "to": "missing"}]
        self.assert_error(self.client.post("/api/topics/import", json=body), 422, "invalid_input")
        self.assertEqual(self.request_ok("GET", "/api/topics"), [])

    def test_confirm_edit_and_historical_read_preserve_the_first_version(self):
        topic = self.import_topic()
        topic_id = topic["topic_id"]
        first = self.confirm(topic_id)
        frame = deepcopy(topic["draft"]["frame"])
        frame["conditions"]["independent_failures"] = "absent"
        self.request_ok("PUT", f"/api/topics/{topic_id}/draft", {"expected_revision": 1, "frame": frame})
        second = self.confirm(topic_id, 2)
        self.assertEqual(second["version"], 2)
        self.assertEqual(self.request_ok("GET", f"/api/topics/{topic_id}/frames/1"), first)
        with TestClient(create_app(self.database)) as reopened:
            self.assertEqual(reopened.get(f"/api/topics/{topic_id}/frames/2").json(), second)
        self.assert_error(self.client.post(f"/api/topics/{topic_id}/frames", json={"expected_revision": 1, "confirmed_by": "stale"}),
                          409, "conflict")

    def test_two_simultaneous_edits_allow_one_revision_and_reject_the_stale_one(self):
        topic = self.import_topic()
        body = {"expected_revision": 1, "frame": topic["draft"]["frame"]}
        path = f"/api/topics/{topic['topic_id']}/draft"
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: self.client.put(path, json=body), range(2)))
        self.assertEqual(sorted(response.status_code for response in responses), [200, 409])
        self.assertEqual(self.request_ok("GET", f"/api/topics/{topic['topic_id']}")["draft"]["revision"], 2)

    def test_source_changes_leave_pinned_content_and_identity_intact(self):
        topic = self.import_topic()
        topic_id = topic["topic_id"]
        first = self.confirm(topic_id)
        original = next(source for source in first["sources"] if source["external_id"] == "S-ERG")
        source = deepcopy(original["source"])
        source["abstract"] = "A new version without the old quoted sentence."
        changed = self.request_ok("POST", f"/api/topics/{topic_id}/sources", source)
        self.assertEqual(changed["source_id"], original["source_id"])
        self.assertEqual(changed["version"], 2)
        path = f"/api/topics/{topic_id}/sources/{original['source_id']}/versions/1"
        self.assertEqual(self.request_ok("GET", path), original)
        evaluated = self.request_ok("POST", f"/api/topics/{topic_id}/frames/1/evaluate", self.mapping_request())
        self.assertEqual(evaluated["evaluation"]["status"], "needs_evidence")
        self.assertEqual(evaluated["evaluation"]["evidence_check"]["anchor"]["source_version"], 1)
        other = self.import_topic()
        wrong_owner = f"/api/topics/{other['topic_id']}/sources/{original['source_id']}/versions/1"
        self.assert_error(self.client.get(wrong_owner), 404, "not_found")

    def test_saved_evaluation_uses_the_requested_frame_and_refuses_overrides(self):
        topic = self.import_topic()
        topic_id = topic["topic_id"]
        self.confirm(topic_id)
        frame = deepcopy(topic["draft"]["frame"])
        frame["conditions"]["independent_failures"] = "absent"
        self.request_ok("PUT", f"/api/topics/{topic_id}/draft", {"expected_revision": 1, "frame": frame})
        self.confirm(topic_id, 2)
        for version, expected in ((1, "needs_evidence"), (2, "blocked")):
            result = self.request_ok("POST", f"/api/topics/{topic_id}/frames/{version}/evaluate", self.mapping_request())
            self.assertEqual(result["frame_reference"]["version"], version)
            self.assertEqual(result["evaluation"]["status"], expected)
            self.assertFalse(result["evaluation"]["auto_execute"])
        for field, override in (("frame", frame), ("sources", []), ("auto_execute", True)):
            request = {**self.mapping_request(), field: override}
            self.assert_error(self.client.post(f"/api/topics/{topic_id}/frames/1/evaluate", json=request), 422, "validation_error")

    def test_six_offline_contracts_pass_through_http(self):
        expectations = json.loads((ROOT / "fixtures/acceptance.json").read_text())["cases"]
        for case_id in ("01-baseline", "02-no-unit", "03-unlocated-quote", "04-same-field", "07-metadata-only", "08-offline-fallback"):
            with self.subTest(case=case_id):
                case = json.loads((ROOT / "fixtures" / f"{case_id}.json").read_text())
                result = self.request_ok("POST", "/api/evaluations/offline", case)
                self.assertEqual(errors_for(result, case_id, expectations[case_id]), [])
        unsupported = json.loads((ROOT / "fixtures/11-two-exports.json").read_text())
        self.assert_error(self.client.post("/api/evaluations/offline", json=unsupported), 422, "invalid_input")

    def test_unknown_records_and_bad_versions_have_distinct_errors(self):
        self.assert_error(self.client.get("/api/topics/unknown"), 404, "not_found")
        self.assert_error(self.client.get("/api/nonexistent-route"), 404, "not_found")
        topic = self.import_topic()
        self.assert_error(self.client.get(f"/api/topics/{topic['topic_id']}/frames/9"), 404, "not_found")
        self.assert_error(self.client.get(f"/api/topics/{topic['topic_id']}/frames/0"), 422, "validation_error")

    def test_storage_failure_is_explicit_without_exposing_internal_details(self):
        with patch.object(ResearchService, "list_topics", side_effect=sqlite3.OperationalError("private-path-or-query")):
            response = self.client.get("/api/topics")
        self.assert_error(response, 503, "storage_unavailable")
        self.assertEqual(response.headers["Retry-After"], "1")
        self.assertNotIn("private-path-or-query", response.text)


if __name__ == "__main__":
    unittest.main()
