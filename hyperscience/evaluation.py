"""Compose offline judgment checks without network access or expected answers."""

from .contracts import CaseError, ResearchCase
from .discovery import replay_retrieval
from .mechanisms import same_field
from .judgment import (
    check_conditions, check_mapping, check_source, ground_observables,
    index_records, require_object, require_text,
)


def evaluate_case(case: ResearchCase) -> dict:
    payload = case.payload
    later_workflows = {"prior_work", "prediction", "rounds", "actions", "prior_negative", "new_evidence"}
    unsupported = sorted(later_workflows.intersection(payload))
    if unsupported:
        raise CaseError("This slice does not evaluate these workflow sections yet: " + ", ".join(unsupported))
    brief = require_object(payload.get("brief"), "input.brief")
    question = require_text(brief.get("original_question"), "brief.original_question")
    frame = require_object(payload.get("frame"), "input.frame")
    native = require_object(payload.get("native"), "input.native")
    draft = require_object(payload.get("draft"), "input.draft")
    target_field = require_text(frame.get("target_field"), "frame.target_field")
    sources = index_records(payload.get("sources"), "input.sources")
    retrieval = replay_retrieval(payload["retrieval"], sources) if "retrieval" in payload else None
    if retrieval is not None:
        sources = {source["id"]: source for source in retrieval["sources"]}
    observables = ground_observables(question, frame)
    evidence = check_source(native, sources)
    result = {
        "case_id": case.case_id, "status": "needs_evidence", "auto_execute": False,
        "notes": [], "source_reading": evidence["reading_scope"],
        "observable_unit": observables[0]["unit"] if observables else None,
        "observables": observables, "evidence_check": evidence,
        "retained_source_ids": [], "reference_source_ids": [],
        "method_status": "unknown", "empirical_status": "unknown",
    }
    result["notes"].append(evidence["reason"])
    if retrieval is not None:
        result.update({key: retrieval[key] for key in
                       ("catalog_mode", "catalog_version", "provider_attempts", "retrieval_mode", "query_scope")})
        result["notes"].append("Provider responses were replayed offline; no live retrieval was performed. The local catalog and available fallback remain within the supplied field scope.")
    if evidence["status"] == "rejected":
        result["status"] = "rejected_evidence"
        return result
    source_id = evidence["source_id"]
    source_field = require_text(sources[source_id].get("field"), f"source {source_id}.field")
    if evidence["status"] == "reference" or same_field(source_field, target_field):
        result["status"] = "reference"
        result["reference_source_ids"] = [source_id]
        result["notes"].append("This record remains a reference; it is not retained as a cross-domain mechanism candidate.")
        return result
    mapping = check_mapping(native, draft, frame)
    result.update({
        "mapping_closed": mapping["mapping_closed"],
        "mapped_relation_ids": mapping["mapped_relation_ids"],
        "unresolved_relation_ids": mapping["unresolved_relation_ids"],
        "mapping_check": mapping,
    })
    if not mapping["mapping_closed"]:
        result["status"] = "invalid_mapping"
        result["notes"].extend(mapping["issues"])
        return result
    conditions = check_conditions(native, frame)
    result["conditions_status"] = conditions["status"]
    result["condition_checks"] = conditions["checks"]
    if conditions["status"] == "not_met":
        result["status"] = "blocked"
        result["notes"].append("A known prerequisite conflicts with the target conditions; adoption is blocked.")
        return result
    result["retained_source_ids"] = [source_id]
    result["notes"].append(
        "The quote is located and the graph references close. Role/direction correspondence, "
        "method applicability and the effect in the target setting still require review and evidence."
    )
    if conditions["status"] == "unknown":
        result["notes"].append("Prerequisite evidence remains incomplete.")
    if any(item["status"] != "grounded" for item in observables):
        result["notes"].append("Some observable units remain unknown or conflicting; they were not guessed.")
    return result
