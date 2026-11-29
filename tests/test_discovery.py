from copy import deepcopy
import json
from pathlib import Path
import unittest

from hyperscience.contracts import CaseError, ResearchCase
from hyperscience.discovery import DEFAULT_CAPS, normalize_request, replay_retrieval, reserve, retrieve
from hyperscience.evaluation import evaluate_case


ROOT = Path(__file__).resolve().parents[1]


class DiscoveryRulesTests(unittest.TestCase):
    def setUp(self):
        self.case = json.loads((ROOT / "fixtures/08-offline-fallback.json").read_text())
        self.sources = {s["id"]: s for s in self.case["input"]["sources"]}
        self.request = json.loads((ROOT / "examples/discovery-request.json").read_text())
        self.frame_sources = [{"source": s} for s in self.sources.values()]

    def test_receipts_are_ordered_offline_and_hold_retry_scope_and_version(self):
        result = replay_retrieval(self.case["input"]["retrieval"], self.sources)
        self.assertEqual(result["catalog_mode"], "snapshot")
        self.assertEqual(result["catalog_version"], "teaching-1")
        self.assertEqual([a["status"] for a in result["provider_attempts"]], ["rate_limited", "completed"])
        self.assertEqual(result["provider_attempts"][0]["retry_after_seconds"], 90)
        self.assertEqual([s["id"] for s in result["sources"]], ["S-ERG"])
        self.assertTrue(all(a["mode"] == "offline_replay" for a in result["provider_attempts"]))

    def test_denied_external_consent_never_invokes_transport(self):
        spec = normalize_request(self.request, self.frame_sources)
        def forbidden(_): self.fail("External replay invoked without consent")
        result = retrieve(spec["catalog"], spec["replay"], False, transport=forbidden)
        self.assertEqual(result["provider_attempts"], [])
        self.assertEqual(result["catalog_mode"], "snapshot")
        self.assertEqual(len(result["sources"]), 3)

    def test_timeout_and_failed_fallback_keep_local_snapshot(self):
        spec = normalize_request(self.request, self.frame_sources)
        def timeout(_): raise TimeoutError("private transport detail")
        result = retrieve(spec["catalog"], spec["replay"], True, transport=timeout)
        self.assertEqual([a["status"] for a in result["provider_attempts"]], ["timed_out", "timed_out"])
        self.assertEqual(len(result["sources"]), 3)
        self.assertNotIn("private transport detail", json.dumps(result))

    def test_metadata_consent_redacts_abstract_before_search_and_hashing(self):
        request = deepcopy(self.request)
        request["consent"]["reading_scopes"] = ["metadata_only"]
        spec = normalize_request(request, self.frame_sources)
        self.assertTrue(all(s["abstract"] is None for s in spec["catalog"]["sources"]))
        result = retrieve(spec["catalog"], None, False,
                          query={"text": "independent failures", "field": "Industrial engineering"})
        self.assertEqual(result["sources"], [])
        self.assertIsNotNone(self.sources["S-ERG"]["abstract"])

    def test_unconsented_field_and_unknown_replay_source_cannot_be_smuggled_in(self):
        request = deepcopy(self.request)
        request["consent"]["fields"] = ["Industrial engineering"]
        with self.assertRaises(CaseError): normalize_request(request, self.frame_sources)
        request["queries"] = request["queries"][:1]
        spec = normalize_request(request, self.frame_sources)
        self.assertEqual(spec["omitted_scope_records"], 2)
        result = retrieve(spec["catalog"], spec["replay"], True)
        self.assertEqual(result["provider_attempts"][1]["source_ids"], ["S-ERG", "S-LOG", "S-META"])
        self.assertEqual(result["provider_attempts"][1]["outside_catalog_scope_ids"], ["S-LOG", "S-META"])
        self.assertEqual([s["id"] for s in result["sources"]], ["S-ERG"])
        request["replay"]["fallback"]["source_ids"].append("unregistered")
        with self.assertRaises(CaseError): normalize_request(request, self.frame_sources)

    def test_invalid_budget_consent_and_observation_types_are_rejected(self):
        for change in (lambda r: r.update(budget={"sources": True}),
                       lambda r: r.update(budget={"model_calls": 29}),
                       lambda r: r.update(budget={"repair_calls": 28}),
                       lambda r: r["consent"].update(allow_external="yes"),
                       lambda r: r["replay"]["primary"].update(http_status=True),
                       lambda r: r["queries"][0].update(auto_execute=True)):
            request = deepcopy(self.request)
            change(request)
            with self.assertRaises(CaseError): normalize_request(request, self.frame_sources)

    def test_query_scope_and_result_limit_apply_after_replayed_fallback(self):
        spec = normalize_request(self.request, self.frame_sources)
        result = retrieve(spec["catalog"], spec["replay"], True, query=spec["queries"][1], limit=1)
        self.assertEqual([s["id"] for s in result["sources"]], ["S-LOG"])
        result = retrieve(spec["catalog"], None, False, limit=1)
        self.assertEqual(result["truncated_count"], 2)

    def test_repair_and_expansion_share_the_same_model_budget(self):
        usage = {key: 0 for key in DEFAULT_CAPS}
        self.assertTrue(reserve(usage, DEFAULT_CAPS, "model_calls", 27))
        self.assertTrue(reserve(usage, DEFAULT_CAPS, "model_calls", 1))
        before = deepcopy(usage)
        self.assertFalse(reserve(usage, DEFAULT_CAPS, "model_calls", 1))
        self.assertEqual(usage, before)

    def test_new_case_ids_and_provider_names_use_evidence_not_acceptance_lookup(self):
        case = deepcopy(self.case)
        case["case_id"] = "new-retrieval-case"
        case["input"]["retrieval"]["primary"]["provider"] = "Synthetic catalog"
        case["input"]["retrieval"]["fallback"]["source_ids"] = ["S-META"]
        original = deepcopy(case)
        result = evaluate_case(ResearchCase.from_dict(case))
        self.assertEqual(result["status"], "rejected_evidence")
        self.assertEqual(result["provider_attempts"][0]["provider"], "Synthetic catalog")
        self.assertEqual(case, original)
        self.assertFalse(result["auto_execute"])
