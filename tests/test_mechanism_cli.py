import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


class OfflineMechanismCliTests(unittest.TestCase):
    def test_separate_processes_extract_review_reopen_and_retire_without_site_packages(self):
        with tempfile.TemporaryDirectory() as folder:
            database = str(Path(folder) / "cli.db")
            def command(*args, success=True):
                process = subprocess.run([sys.executable, "-S", "-m", "hyperscience", *args, "--db", database],
                                         cwd=ROOT, text=True, capture_output=True)
                if success:
                    self.assertEqual(process.returncode, 0, process.stderr)
                    return json.loads(process.stdout)
                self.assertNotEqual(process.returncode, 0)
                self.assertNotIn("Traceback", process.stderr)
            topic = command("topic-create", "fixtures/01-baseline.json")
            topic_id = topic["topic_id"]
            source_id = next(s["source_id"] for s in topic["current_sources"] if s["external_id"] == "S-ERG")
            context = command("mechanism-context", topic_id, source_id, "--source-version", "1")
            self.assertNotIn("original_question", context)
            record = command("mechanism-extract", topic_id, source_id, "examples/native-reserve.annotation.json",
                             "--source-version", "1", "--actor", "cli-test")
            native_id = record["native_id"]
            verified = command("mechanism-review", topic_id, native_id, "--expected-version", "1", "--action", "verify",
                               "--actor", "cli-reviewer", "--note", "Source interpretation checked.")
            self.assertEqual(verified["state"], "verified")
            self.assertEqual(command("mechanism-show", topic_id, native_id, "--version", "1"), record)
            compared = command("mechanism-compare", topic_id, native_id, native_id, "--left-version", "1", "--right-version", "2")
            self.assertTrue(compared["same_structure"])
            command("frame-confirm", topic_id, "--expected-revision", "1", "--reviewer", "cli-test")
            self.assertEqual(command("mechanism-screen", topic_id, "--frame-version", "1")["records"][0]["status"], "needs_evidence")
            command("mechanism-review", topic_id, native_id, "--expected-version", "2", "--action", "retire", "--actor", "cli-test", "--note", "Withdraw from current library.")
            self.assertEqual(command("mechanism-list", topic_id)[0]["state"], "retired")
            command("mechanism-review", topic_id, native_id, "--expected-version", "1", "--action", "verify", "--actor", "test", "--note", "Stale review.", success=False)
