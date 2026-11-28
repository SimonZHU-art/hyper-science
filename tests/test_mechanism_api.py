from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient

from hyperscience.api import create_app


ROOT = Path(__file__).resolve().parents[1]


class MechanismApiTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.client = self.enterContext(TestClient(create_app(Path(folder.name) / "api.db")))
        case = json.loads((ROOT / "fixtures/01-baseline.json").read_text())
        self.topic = self.client.post("/api/topics/import", json=case).json()
        self.base = f"/api/topics/{self.topic['topic_id']}"
        self.source = next(s for s in self.topic["current_sources"] if s["external_id"] == "S-ERG")
        self.body = {"source_id": self.source["source_id"], "source_version": 1, "actor": "test",
                     "annotation": json.loads((ROOT / "examples/native-reserve.annotation.json").read_text())}

    def create(self):
        response = self.client.post(self.base + "/mechanisms", json=self.body)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_context_and_extraction_accept_only_source_scope(self):
        context = self.client.get(self.base + f"/sources/{self.source['source_id']}/versions/1/extraction-context")
        self.assertEqual(context.status_code, 200)
        self.assertNotIn("original_question", context.text)
        self.assertNotIn("target_field", context.text)
        record = self.create()
        self.assertEqual(record["state"], "proposed")
        self.assertEqual(record["extraction"]["mode"], "manual_source_only")
        self.assertEqual(self.client.get(self.base + "/mechanisms").json(), [record])

    def test_target_injection_coercions_and_ungrounded_names_do_not_create_records(self):
        for location in ("root", "annotation", "entity", "coercion", "source_phrase"):
            with self.subTest(location=location):
                body = deepcopy(self.body)
                if location == "root": body["target_frame"] = self.topic["draft"]["frame"]
                if location == "annotation": body["annotation"]["target_question"] = "use reserves in storms"
                if location == "entity": body["annotation"]["entities"][0]["target_id"] = "T1"
                if location == "coercion": body["source_version"] = True
                if location == "source_phrase": body["annotation"]["entities"][0]["label"] = "road closures"
                response = self.client.post(self.base + "/mechanisms", json=body)
                self.assertEqual(response.status_code, 422, response.text)
                self.assertIn(response.json()["error"]["code"], ("validation_error", "invalid_input"))
        self.assertEqual(self.client.get(self.base + "/mechanisms").json(), [])

    def test_review_revise_retire_and_explicit_history_survive_http(self):
        proposed = self.create()
        path = self.base + "/mechanisms/" + proposed["native_id"]
        review = {"expected_version": 1, "action": "verify", "actor": "reviewer", "note": "Checked source interpretation only."}
        verified = self.client.post(path + "/reviews", json=review)
        self.assertEqual(verified.status_code, 200, verified.text)
        self.assertEqual(verified.json()["state"], "verified")
        self.assertFalse(verified.json()["checks"]["auto_execute"])
        self.assertEqual(self.client.post(path + "/reviews", json=review).status_code, 409)
        revision = {"expected_version": 2, "source_version": 1, "annotation": self.body["annotation"], "actor": "reviewer", "note": "Recheck prerequisites."}
        revised = self.client.put(path, json=revision)
        self.assertEqual(revised.status_code, 200, revised.text)
        self.assertEqual(revised.json()["state"], "proposed")
        retired = self.client.post(path + "/reviews", json={**review, "expected_version": 3, "action": "retire"})
        self.assertEqual(retired.status_code, 200, retired.text)
        self.assertEqual(retired.json()["state"], "retired")
        self.assertEqual(self.client.get(path + "/versions/1").json(), proposed)
        self.assertEqual(self.client.get(path).json()["version"], 4)

    def test_comparison_and_frame_screening_keep_review_and_science_separate(self):
        record = self.create()
        reference = {"native_id": record["native_id"], "version": 1}
        compared = self.client.post(self.base + "/mechanisms/compare", json={"left": reference, "right": reference})
        self.assertEqual(compared.status_code, 200, compared.text)
        self.assertTrue(compared.json()["same_structure"])
        self.assertEqual(compared.json()["status"], "review_required")
        self.assertFalse(compared.json()["distinct_source_records"])
        self.client.post(self.base + "/frames", json={"expected_revision": 1, "confirmed_by": "test"})
        screened = self.client.get(self.base + "/frames/1/mechanisms")
        self.assertEqual(screened.status_code, 200, screened.text)
        self.assertEqual(screened.json()["records"][0]["status"], "review_required")
        self.assertFalse(screened.json()["auto_execute"])

    def test_unknown_ids_and_versions_have_structured_errors(self):
        record = self.create()
        for path, status in (("/mechanisms/missing", 404), (f"/mechanisms/{record['native_id']}/versions/0", 422),
                             (f"/mechanisms/{record['native_id']}/versions/9", 404), ("/frames/9/mechanisms", 404)):
            response = self.client.get(self.base + path)
            self.assertEqual(response.status_code, status, response.text)
            self.assertIn("error", response.json())
