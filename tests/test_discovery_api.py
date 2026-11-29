from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from fastapi.testclient import TestClient

from hyperscience.api import create_app
from hyperscience.contracts import ResearchCase
from hyperscience.discovery_store import DiscoveryStore


ROOT = Path(__file__).resolve().parents[1]


class DiscoveryApiTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.client = self.enterContext(TestClient(create_app(Path(folder.name) / "api.db")))
        self.topic = self.client.post("/api/topics/import", json=json.loads((ROOT / "fixtures/01-baseline.json").read_text())).json()
        self.base = f"/api/topics/{self.topic['topic_id']}"
        self.client.post(self.base + "/frames", json={"expected_revision": 1, "confirmed_by": "test"})
        self.request = json.loads((ROOT / "examples/discovery-request.json").read_text())

    def create(self, request=None):
        response = self.client.post(self.base + "/discovery", json=self.request if request is None else request)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_full_run_http_progress_receipts_and_old_revision(self):
        initial = self.create()
        path = self.base + "/discovery/" + initial["run_id"]
        current = initial
        for _ in range(3):
            response = self.client.post(path + "/advance", json={"expected_revision": current["revision"]})
            self.assertEqual(response.status_code, 200, response.text)
            current = response.json()
        self.assertEqual(current["state"]["status"], "completed")
        self.assertEqual(current["batches"][0]["provider_attempts"][0]["http_status"], 429)
        self.assertEqual(self.client.get(path + "/revisions/1").json(), initial)
        self.assertEqual(self.client.get(self.base + "/discovery").json(), [current])
        self.assertEqual(self.client.post(path + "/advance", json={"expected_revision": 1}).status_code, 409)

    def test_stop_and_fail_require_explicit_valid_commands(self):
        for action, expected in (("cancel", "cancelled"), ("fail", "failed")):
            run = self.create()
            path = self.base + "/discovery/" + run["run_id"]
            response = self.client.post(path + "/stop", json={"expected_revision": 1, "actor": "test", "note": "Stop this run.", "action": action})
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["state"]["status"], expected)
            self.assertEqual(self.client.post(path + "/advance", json={"expected_revision": 2}).status_code, 409)

    def test_bad_scope_boolean_coercion_extra_authority_and_missing_frame_fail(self):
        for change, status in ((lambda r: r.update(frame_version=9), 404),
                               (lambda r: r.update(frame_version=True), 422),
                               (lambda r: r.update(auto_execute=True), 422),
                               (lambda r: r.update(budget={"sources": "10"}), 422),
                               (lambda r: r["consent"].update(allow_external=1), 422),
                               (lambda r: r["queries"][0].update(field="Unconsented field"), 422)):
            request = deepcopy(self.request)
            change(request)
            response = self.client.post(self.base + "/discovery", json=request)
            self.assertEqual(response.status_code, status, response.text)
        self.assertEqual(self.client.get(self.base + "/discovery").json(), [])

    def test_explicit_null_optional_replay_and_catalog_are_supported(self):
        request = deepcopy(self.request)
        request.update(catalog=None, replay=None)
        request["consent"]["allow_external"] = False
        run = self.create(request)
        self.assertEqual(run["request"]["mode"], "local_snapshot")
        request["replay"] = {"primary": self.request["replay"]["primary"], "fallback": None}
        self.create(request)


class DiscoveryCliTests(unittest.TestCase):
    def test_stdlib_only_commands_create_step_read_and_cancel_durable_run(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / "cli.db"
            with DiscoveryStore(database) as store:
                topic = store.create_from_case(ResearchCase.load(ROOT / "fixtures/01-baseline.json"))
                topic_id = topic["topic_id"]
                store.confirm_frame(topic_id, expected_revision=1, confirmed_by="test")
            def cli(command, *args):
                result = subprocess.run([sys.executable, "-S", "-m", "hyperscience", command, topic_id,
                                         *args, "--db", str(database)], cwd=ROOT, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                return json.loads(result.stdout)
            initial = cli("discovery-create", str(ROOT / "examples/discovery-request.json"))
            run = cli("discovery-advance", initial["run_id"], "--expected-revision", "1")
            self.assertEqual(run["state"]["usage"]["query_groups"], 1)
            stopped = cli("discovery-stop", run["run_id"], "--expected-revision", str(run["revision"]), "--actor", "test", "--note", "Enough for now.")
            self.assertEqual(stopped["state"]["status"], "cancelled")
            self.assertEqual(cli("discovery-show", run["run_id"], "--revision", "1"), initial)
