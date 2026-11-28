from copy import deepcopy
import hashlib
import json
from pathlib import Path
import unittest

from hyperscience.contracts import CaseError
from hyperscience.mechanisms import compare_mechanisms, extract_manual, mechanism_signatures, same_field, source_context


ROOT = Path(__file__).resolve().parents[1]


def annotation():
    return json.loads((ROOT / "examples/native-reserve.annotation.json").read_text())


def source_version():
    source = json.loads((ROOT / "fixtures/01-baseline.json").read_text())["input"]["sources"][0]
    return {"source_id": "source-test", "external_id": source["id"], "version": 3,
            "content_sha256": hashlib.sha256(json.dumps(source).encode()).hexdigest(), "source": source}


class SourceOnlyExtractionTests(unittest.TestCase):
    def test_allowlisted_context_and_extraction_leave_original_inputs_unchanged(self):
        source = source_version()
        source["source"]["target_frame"] = {"private_question": "target-only content"}
        source["topic"] = {"question": "another target"}
        original = deepcopy(source)
        proposal = annotation()
        result = extract_manual(source, proposal)
        self.assertEqual(source, original)
        self.assertEqual(proposal, annotation())
        self.assertNotIn("target", json.dumps(source_context(source)))
        self.assertNotIn("target-only content", json.dumps(result))
        self.assertEqual(result["native"]["source_version"], 3)
        self.assertEqual(result["checks"]["source_faithfulness"], "needs_human_review")
        self.assertFalse(result["checks"]["auto_execute"])

    def test_unicode_offsets_stay_inside_the_selected_excerpt(self):
        source = source_version()
        source["source"]["abstract"] = "前言：replacement modules。 " + source["source"]["abstract"]
        result = extract_manual(source, annotation())
        evidence = result["native"]["entities"][0]["evidence"]
        text = source["source"]["abstract"]
        self.assertEqual(text[evidence["start"]:evidence["end"]], "replacement modules")
        self.assertGreater(evidence["start"], text.index(annotation()["quote"]))
        self.assertEqual(evidence["text_sha256"], hashlib.sha256(text.encode()).hexdigest())

    def test_metadata_exclusions_and_wrong_locators_do_not_become_mechanisms(self):
        for change in ({"reading_scope": "metadata_only"}, {"excluded": True}, {"abstract": None}):
            with self.subTest(change=change):
                source = source_version()
                source["source"].update(change)
                with self.assertRaises(CaseError):
                    extract_manual(source, annotation())
        proposal = annotation()
        proposal["locator"] = "full_text"
        with self.assertRaises(CaseError):
            extract_manual(source_version(), proposal)

    def test_target_labels_ungrounded_edges_and_extra_target_fields_are_rejected(self):
        for mutation in ("label", "quote", "endpoint", "extra", "problem"):
            with self.subTest(mutation=mutation):
                proposal = annotation()
                if mutation == "label": proposal["entities"][0]["label"] = "emergency delivery reserves"
                if mutation == "quote": proposal["relations"][0]["quote"] = "independent failures"
                if mutation == "endpoint": proposal["relations"][0]["to"] = "missing"
                if mutation == "extra": proposal["target_field"] = "Emergency logistics"
                if mutation == "problem": proposal["original_problem"] = "road closures"
                with self.assertRaises(CaseError):
                    extract_manual(source_version(), proposal)

    def test_prerequisite_evidence_and_nontext_roles_fail_cleanly(self):
        for mutation in ("prerequisite_quote", "duplicate", "role", "direction", "state"):
            with self.subTest(mutation=mutation):
                proposal = annotation()
                if mutation == "prerequisite_quote": proposal["prerequisites"][0]["quote"] = "unmentioned prerequisite"
                if mutation == "duplicate": proposal["prerequisites"].append({**proposal["prerequisites"][0], "key": " INDEPENDENT_FAILURES "})
                if mutation == "role": proposal["entities"][0]["role_type"] = []
                if mutation == "direction": proposal["relations"][0]["direction"] = []
                if mutation == "state": proposal["prerequisites"][0]["state"] = []
                with self.assertRaises(CaseError):
                    extract_manual(source_version(), proposal)

    def test_missing_prerequisites_are_not_filled_from_a_target_or_a_fixture(self):
        proposal = annotation()
        proposal["prerequisites"] = []
        self.assertEqual(extract_manual(source_version(), proposal)["native"]["requires"], {})

    def test_native_graph_size_is_bounded_before_canonicalization(self):
        proposal = annotation()
        proposal["entities"] = [{"id": str(i), "label": "replacement modules", "role_type": "resource"} for i in range(9)]
        with self.assertRaises(CaseError):
            extract_manual(source_version(), proposal)

    def test_ids_input_order_and_names_do_not_determine_the_role_signature(self):
        native = extract_manual(source_version(), annotation())["native"]
        renamed = deepcopy(native)
        renamed["original_problem"] = "a different native problem"
        renamed["entities"] = [{"id": "b", "label": "response latency", "role_type": "observable"},
                               {"id": "a", "label": "cached replies", "role_type": "resource"}]
        renamed["relations"] = [{"id": "new", "from": "a", "to": "b", "direction": "inhibits"}]
        original, other = mechanism_signatures(native), mechanism_signatures(renamed)
        self.assertEqual(original["structure_sha256"], other["structure_sha256"])
        self.assertEqual(original["scope_sha256"], other["scope_sha256"])
        self.assertNotEqual(original["keywords"], other["keywords"])

    def test_same_words_with_different_directions_or_conditions_remain_distinct(self):
        native = extract_manual(source_version(), annotation())["native"]
        changed = deepcopy(native)
        changed["relations"][0]["direction"] = "promotes"
        self.assertNotEqual(mechanism_signatures(native)["structure_sha256"], mechanism_signatures(changed)["structure_sha256"])
        changed = deepcopy(native)
        changed["requires"]["independent_failures"] = "absent"
        self.assertEqual(mechanism_signatures(native)["structure_sha256"], mechanism_signatures(changed)["structure_sha256"])
        self.assertNotEqual(mechanism_signatures(native)["scope_sha256"], mechanism_signatures(changed)["scope_sha256"])

    def test_signature_distinguishes_topology_with_identical_role_counts(self):
        common = {"original_problem": "example", "entities": [{"id": str(i), "label": str(i), "role_type": "process"} for i in range(4)], "requires": {}}
        path = {**common, "relations": [{"from": str(i), "to": str(i + 1), "direction": "promotes"} for i in range(3)]}
        star = {**common, "relations": [{"from": "0", "to": str(i), "direction": "promotes"} for i in range(1, 4)]}
        self.assertNotEqual(mechanism_signatures(path)["structure_sha256"], mechanism_signatures(star)["structure_sha256"])
        names = {"0": "z", "1": "x", "2": "w", "3": "y"}
        renamed = deepcopy(path)
        renamed["entities"] = [{**e, "id": names[e["id"]]} for e in reversed(path["entities"])]
        renamed["relations"] = [{**e, "from": names[e["from"]], "to": names[e["to"]]} for e in reversed(path["relations"])]
        self.assertEqual(mechanism_signatures(path)["structure_sha256"], mechanism_signatures(renamed)["structure_sha256"])

    def test_same_field_normalization_does_not_invent_synonyms(self):
        self.assertTrue(same_field("  Emergency\n LOGISTICS ", "Emergency logistics"))
        self.assertFalse(same_field("Logistics", "Emergency logistics"))
        self.assertFalse(same_field("Industrial engineering", "Emergency logistics"))

    def test_different_signature_versions_are_not_treated_as_comparable(self):
        payload = extract_manual(source_version(), annotation())
        left = {**payload, "native_id": "left", "version": 1, "source_reference": {"source_id": "source-a"}}
        right = deepcopy(left)
        right["native_id"] = "right"
        right["signatures"]["version"] = "another-algorithm"
        result = compare_mechanisms(left, right)
        self.assertFalse(result["signature_versions_compatible"])
        self.assertFalse(result["same_structure"])
        self.assertEqual(result["status"], "review_required")
