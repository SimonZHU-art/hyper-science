import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from hyperscience.contracts import CaseError, ResearchCase


ROOT = Path(__file__).resolve().parents[1]


class CaseContractTests(unittest.TestCase):
    def test_supplied_case_envelopes_load_without_changing_inputs(self):
        paths = sorted((ROOT / "fixtures").glob("[0-9][0-9]-*.json"))
        self.assertEqual(len(paths), 12)
        ids = set()
        for path in paths:
            with self.subTest(path=path.name):
                original = json.loads(path.read_text())
                case = ResearchCase.load(path)
                self.assertEqual(case.payload, original["input"])
                self.assertNotIn(case.case_id, ids)
                ids.add(case.case_id)

    def test_new_cases_are_not_limited_to_known_ids(self):
        question = "  Can a new mechanism work?\n保留原问题。  "
        case = ResearchCase.from_dict({
            "case_id": "peer-new-case", "input": {"question": question}
        })
        self.assertEqual(case.payload["question"], question)

    def test_invalid_envelopes_fail_explicitly(self):
        invalid = [
            [], {}, {"case_id": 1, "input": {"x": 1}},
            {"case_id": " ", "input": {"x": 1}},
            {"case_id": "x", "input": []}, {"case_id": "x", "input": {}},
            {"case_id": "x", "input": {"x": 1}, "requirements": [False]},
            {"case_id": "x", "input": {"x": 1}, "title": None},
        ]
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(CaseError):
                ResearchCase.from_dict(value)

    def test_inspect_cli_produces_valid_json(self):
        process = subprocess.run(
            [sys.executable, "-m", "hyperscience", "inspect",
             "fixtures/11-two-exports.json", "--json"],
            cwd=ROOT, text=True, capture_output=True, check=True,
        )
        result = json.loads(process.stdout)
        self.assertEqual(result["case_id"], "11-two-exports")
        self.assertEqual(result["input_fields"], ["scope", "rounds", "actions"])

    def test_malformed_input_is_a_cli_error_without_traceback(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "broken.json"
            path.write_text("{broken")
            process = subprocess.run(
                [sys.executable, "-m", "hyperscience", "inspect", str(path)],
                cwd=ROOT, text=True, capture_output=True,
            )
        self.assertEqual(process.returncode, 2)
        self.assertIn("Cannot read case", process.stderr)
        self.assertNotIn("Traceback", process.stderr)


if __name__ == "__main__":
    unittest.main()
