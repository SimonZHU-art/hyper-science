from copy import deepcopy
import hashlib
import json
from pathlib import Path
import unittest

from hyperscience.contracts import CaseError, ResearchCase
from hyperscience.evaluation import evaluate_case
from tools.check import errors_for


ROOT = Path(__file__).resolve().parents[1]


def baseline():
    return json.loads((ROOT / "fixtures/01-baseline.json").read_text(encoding="utf-8"))


def evaluate(document):
    return evaluate_case(ResearchCase.from_dict(document))


class OfflineEvaluationTests(unittest.TestCase):
    def test_six_slice_cases_pass_the_unchanged_checker(self):
        acceptance = json.loads((ROOT / "fixtures/acceptance.json").read_text())["cases"]
        for case_id in ("01-baseline", "02-no-unit", "03-unlocated-quote", "04-same-field", "07-metadata-only", "08-offline-fallback"):
            with self.subTest(case=case_id):
                case = ResearchCase.load(ROOT / "fixtures" / f"{case_id}.json")
                self.assertEqual(errors_for(evaluate_case(case), case_id, acceptance[case_id]), [])

    def test_evaluation_preserves_input_and_does_not_establish_scientific_success(self):
        document = baseline()
        original = deepcopy(document)
        result = evaluate(document)
        self.assertEqual(document, original)
        self.assertTrue(result["mapping_closed"])
        self.assertEqual(result["status"], "needs_evidence")
        self.assertEqual(result["method_status"], "unknown")
        self.assertEqual(result["empirical_status"], "unknown")
        self.assertFalse(result["auto_execute"])

    def test_units_have_exact_question_anchors_and_do_not_leak_between_observables(self):
        document = baseline()
        question = "道路中断：Compare delivery time (hours) and fraction of demand left unserved."
        document["input"]["brief"]["original_question"] = question
        observables = evaluate(document)["observables"]
        self.assertEqual(observables[0]["unit"], "hours")
        self.assertIsNone(observables[1]["unit"])
        anchor = observables[0]["evidence"][0]
        self.assertEqual(question[anchor["start"]:anchor["end"]], anchor["quote"])
        self.assertEqual(anchor["quote"], "delivery time (hours)")

    def test_unguarded_unit_guesses_and_conflicting_units_are_not_accepted(self):
        examples = [
            ("Compare delivery time.", "minutes", "unknown"),
            ("Compare delivery time (estimated).", None, "unknown"),
            ("Compare delivery time (S).", None, "unknown"),
            ("Compare delivery time (M).", None, "unknown"),
            ("Compare delivery time (hours).", "minutes", "conflict"),
            ("Compare delivery time (hours) with delivery time (minutes).", None, "conflict"),
        ]
        for question, proposed, status in examples:
            with self.subTest(question=question):
                document = baseline()
                document["input"]["brief"]["original_question"] = question
                document["input"]["frame"]["observables"][0]["unit"] = proposed
                observable = evaluate(document)["observables"][0]
                self.assertIsNone(observable["unit"])
                self.assertEqual(observable["status"], status)

    def test_source_anchor_can_be_replayed_against_the_exact_content(self):
        document = baseline()
        source = document["input"]["sources"][0]
        source["version"] = 3
        source["abstract"] = "前言。 " + source["abstract"]
        anchor = evaluate(document)["evidence_check"]["anchor"]
        abstract = source["abstract"]
        self.assertEqual(abstract[anchor["start"]:anchor["end"]], document["input"]["native"]["quote"])
        self.assertEqual(anchor["content_sha256"], hashlib.sha256(abstract.encode("utf-8")).hexdigest())
        self.assertEqual(anchor["source_version"], 3)
        self.assertEqual(anchor["source_nature"], "synthetic_demo")
        self.assertEqual(anchor["locator"], "abstract")

    def test_quote_found_elsewhere_cannot_support_the_designated_source(self):
        document = baseline()
        document["input"]["native"]["source_id"] = "S-LOG"
        result = evaluate(document)
        self.assertEqual(result["status"], "rejected_evidence")
        self.assertEqual(result["retained_source_ids"], [])
        self.assertIsNone(result["evidence_check"]["anchor"])

    def test_unavailable_locator_empty_quote_and_unregistered_source_are_rejected(self):
        for field, value in (("locator", "page:4"), ("quote", "  "), ("source_id", "missing-source")):
            with self.subTest(field=field):
                document = baseline()
                document["input"]["native"][field] = value
                self.assertEqual(evaluate(document)["status"], "rejected_evidence")

    def test_excluded_or_unreadable_source_is_not_retained(self):
        for field, value in (("excluded", True), ("abstract", None), ("abstract", "")):
            with self.subTest(field=field, value=value):
                document = baseline()
                document["input"]["sources"][0][field] = value
                self.assertEqual(evaluate(document)["status"], "rejected_evidence")

    def test_metadata_scope_is_not_promoted_even_when_text_is_supplied(self):
        document = baseline()
        document["input"]["sources"][0]["reading_scope"] = "metadata_only"
        result = evaluate(document)
        self.assertEqual(result["status"], "reference")
        self.assertEqual(result["source_reading"], "metadata_only")
        self.assertEqual(result["retained_source_ids"], [])
        self.assertIsNone(result["evidence_check"]["anchor"])

    def test_same_domain_is_a_reference_even_with_a_located_quote(self):
        document = baseline()
        document["input"]["sources"][0]["field"] = " emergency LOGISTICS "
        result = evaluate(document)
        self.assertEqual(result["status"], "reference")
        self.assertEqual(result["reference_source_ids"], ["S-ERG"])
        self.assertEqual(result["retained_source_ids"], [])

    def test_unknown_target_does_not_close_a_mapping(self):
        document = baseline()
        document["input"]["draft"]["entity_choices"]["E2"]["target_id"] = "unregistered"
        result = evaluate(document)
        self.assertEqual(result["status"], "invalid_mapping")
        self.assertFalse(result["mapping_closed"])
        self.assertEqual(result["unresolved_relation_ids"], ["R-A"])

    def test_extra_draft_choices_and_wrong_mechanism_require_review(self):
        document = baseline()
        document["input"]["draft"]["entity_choices"]["extra"] = {"target_id": "T1"}
        result = evaluate(document)
        self.assertEqual(result["status"], "invalid_mapping")
        self.assertEqual(result["mapping_check"]["unregistered_entity_choices"], ["extra"])
        document = baseline()
        document["input"]["draft"]["native_id"] = "different-mechanism"
        self.assertEqual(evaluate(document)["status"], "invalid_mapping")

    def test_known_prerequisite_conflict_blocks_and_never_grants_execution(self):
        for condition, expected in (("unknown", "needs_evidence"), ("present", "needs_evidence"), ("absent", "blocked")):
            with self.subTest(condition=condition):
                document = baseline()
                document["input"]["frame"]["conditions"]["independent_failures"] = condition
                document["input"]["auto_execute"] = True
                document["input"]["draft"]["auto_execute"] = True
                result = evaluate(document)
                self.assertEqual(result["status"], expected)
                self.assertFalse(result["auto_execute"])
                self.assertEqual(result["empirical_status"], "unknown")
                if condition == "absent":
                    self.assertEqual(result["retained_source_ids"], [])

    def test_new_identifiers_flow_through_the_same_checks(self):
        document = baseline()
        document["case_id"] = "new-peer-case"
        replacements = {
            "S-ERG": "paper-42", "S-LOG": "paper-43", "S-META": "paper-44",
            "N-MOD": "mechanism-42", "D-01": "draft-42", "R-A": "relation-42",
            "T1": "target-resource", "T2": "target-time", "T3": "target-fraction",
            "E1": "native-resource", "E2": "native-time",
        }

        def rename(value):
            if isinstance(value, dict):
                return {replacements.get(key, key): rename(item) for key, item in value.items()}
            if isinstance(value, list):
                return [rename(item) for item in value]
            return replacements.get(value, value) if isinstance(value, str) else value

        result = evaluate(rename(document))
        self.assertEqual(result["case_id"], "new-peer-case")
        self.assertEqual(result["status"], "needs_evidence")
        self.assertEqual(result["retained_source_ids"], ["paper-42"])
        self.assertEqual(result["mapped_relation_ids"], ["relation-42"])
        self.assertEqual(result["mapping_check"]["entity_bindings"]["native-time"], "target-time")

    def test_duplicate_id_and_unsupported_workflow_fail_explicitly(self):
        document = baseline()
        document["input"]["sources"].append(deepcopy(document["input"]["sources"][0]))
        with self.assertRaisesRegex(CaseError, "duplicate ID"):
            evaluate(document)
        document = baseline()
        document["input"]["prediction"] = {"claim": "not yet evaluated"}
        with self.assertRaisesRegex(CaseError, "does not evaluate.*prediction"):
            evaluate(document)


if __name__ == "__main__":
    unittest.main()
