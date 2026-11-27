import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


def solve(*arguments):
    return subprocess.run(
        [sys.executable, "-m", "hyperscience", "solve", *map(str, arguments)],
        cwd=ROOT, text=True, capture_output=True,
    )


class SolveCliTests(unittest.TestCase):
    def test_stdout_and_file_outputs_are_equal(self):
        source = ROOT / "fixtures/01-baseline.json"
        stdout = solve(source)
        self.assertEqual(stdout.returncode, 0, stdout.stderr)
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "new-folder/result.json"
            process = solve(source, "--output", output)
            self.assertEqual(process.returncode, 0, process.stderr)
            self.assertEqual(json.loads(output.read_text()), json.loads(stdout.stdout))

    def test_cannot_overwrite_the_input_file(self):
        original = (ROOT / "fixtures/01-baseline.json").read_bytes()
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "case.json"
            source.write_bytes(original)
            alias = Path(folder) / "same-inode.json"
            alias.hardlink_to(source)
            for output in (source, alias):
                with self.subTest(output=output.name):
                    process = solve(source, "--output", output)
                    self.assertEqual(process.returncode, 2)
                    self.assertIn("must not overwrite", process.stderr)
                    self.assertNotIn("Traceback", process.stderr)
                    self.assertEqual(source.read_bytes(), original)

    def test_future_workflow_has_an_explicit_error_and_no_result_file(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "result.json"
            process = solve(ROOT / "fixtures/11-two-exports.json", "--output", output)
            self.assertEqual(process.returncode, 2)
            self.assertIn("does not evaluate", process.stderr)
            self.assertNotIn("Traceback", process.stderr)
            self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
