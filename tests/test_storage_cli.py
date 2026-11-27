import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class StorageCliTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.db = Path(self.folder.name) / "cli.sqlite3"

    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-m", "hyperscience", *map(str, args), "--db", str(self.db)],
                              cwd=ROOT, text=True, capture_output=True)

    def read_result(self, *args):
        process = self.run_cli(*args)
        self.assertEqual(process.returncode, 0, process.stderr)
        return json.loads(process.stdout)

    def test_save_confirm_and_reopen_two_versions_in_separate_processes(self):
        topic = self.read_result("topic-create", "fixtures/01-baseline.json")
        topic_id = topic["topic_id"]
        first = self.read_result("frame-confirm", topic_id, "--expected-revision", 1, "--reviewer", "cli-test")
        frame = topic["draft"]["frame"]
        frame["conditions"]["independent_failures"] = "absent"
        path = Path(self.folder.name) / "revised.json"
        path.write_text(json.dumps(frame))
        self.read_result("frame-save", topic_id, path, "--expected-revision", 1)
        self.read_result("frame-confirm", topic_id, "--expected-revision", 2, "--reviewer", "cli-test")
        self.assertEqual(self.read_result("topic-show", topic_id, "--frame-version", 1), first)
        self.assertEqual(len(self.read_result("topic-show", topic_id)["confirmed_versions"]), 2)
        self.assertEqual(len(self.read_result("topic-list")), 1)

    def test_stale_revision_and_unknown_topic_are_explicit_cli_errors(self):
        topic = self.read_result("topic-create", "fixtures/01-baseline.json")
        for args in [("frame-confirm", topic["topic_id"], "--expected-revision", 2, "--reviewer", "cli-test"),
                     ("topic-show", "unknown-topic")]:
            process = self.run_cli(*args)
            self.assertEqual(process.returncode, 2)
            self.assertNotIn("Traceback", process.stderr)
            self.assertIn("error:", process.stderr)

    def test_source_save_and_exact_version_read(self):
        topic = self.read_result("topic-create", "fixtures/01-baseline.json")
        ref = topic["current_sources"][0]
        old = self.read_result("source-show", topic["topic_id"], ref["source_id"], "--version", 1)
        source = dict(old["source"])
        source["excluded"] = True
        path = Path(self.folder.name) / "source.json"
        path.write_text(json.dumps(source))
        new = self.read_result("source-save", topic["topic_id"], path)
        self.assertEqual(new["version"], 2)
        self.assertEqual(self.read_result("source-show", topic["topic_id"], ref["source_id"], "--version", 1), old)


if __name__ == "__main__":
    unittest.main()
