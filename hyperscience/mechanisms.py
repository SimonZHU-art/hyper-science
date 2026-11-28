"""Source-only manual extraction and small, exact role-graph signatures.

Located text and graph similarity do not establish entailment, equivalence,
causality, transfer applicability, or permission to execute an experiment.
"""

from copy import deepcopy
import hashlib
from itertools import permutations, product
import json
import re
import unicodedata

from .contracts import CaseError
from .judgment import index_records, require_object, require_text


ROLES = {"resource", "process", "observable", "context", "unknown"}
DIRECTIONS = {"inhibits", "promotes", "associated", "unknown"}
STATES = {"present", "absent", "unknown"}


def normalized_text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def same_field(source_field: str, target_field: str) -> bool:
    """Conservative label comparison, not a discipline ontology."""
    return normalized_text(require_text(source_field, "source.field")) == normalized_text(require_text(target_field, "frame.target_field"))


def _json(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _digest(value) -> str:
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _fields(record, allowed, required, path):
    require_object(record, path)
    if set(record) - set(allowed):
        raise CaseError(f"{path} has unexpected fields: {', '.join(sorted(set(record) - set(allowed)))}.")
    if set(required) - set(record):
        raise CaseError(f"{path} is missing required fields: {', '.join(sorted(set(required) - set(record)))}.")


def source_context(source_version: dict) -> dict:
    """An explicit allowlist prevents topic/frame metadata entering extraction."""
    source = source_version["source"]
    return {
        "source_id": source_version["source_id"], "external_id": source_version["external_id"],
        "version": source_version["version"], "content_sha256": source_version["content_sha256"],
        "title": source["title"], "field": source["field"], "reading_scope": source["reading_scope"],
        "excluded": source.get("excluded", False), "nature": source.get("nature"),
        "locator": "abstract" if source["reading_scope"] == "abstract_only" else None,
        "text": source.get("abstract") if source["reading_scope"] == "abstract_only" else None,
    }


def _anchor(context: dict, quote: str, within: str) -> dict:
    require_text(quote, "source quote")
    if quote not in within:
        raise CaseError("Every extracted phrase and relation quote must occur exactly within the selected source excerpt.")
    # Find relative to the selected excerpt, not an unrelated occurrence earlier
    # in the abstract. Offsets are Unicode character indexes, end-exclusive.
    excerpt_start = context["text"].index(within)
    start = excerpt_start + within.index(quote)
    return {"source_id": context["source_id"], "source_version": context["version"],
            "locator": "abstract", "quote": quote, "start": start, "end": start + len(quote),
            "text_sha256": hashlib.sha256(context["text"].encode("utf-8")).hexdigest()}


def extract_manual(source_version: dict, annotation: dict) -> dict:
    """Compile a researcher's source annotations; this is not an NLP model.

    The interface takes one pinned source plus annotations. It has no target
    question/frame argument. Names must be verbatim source phrases; roles,
    directions and prerequisites remain interpretations needing human review.
    """
    context = source_context(source_version)
    if context["excluded"]:
        raise CaseError("An excluded source cannot be used for mechanism extraction.")
    if context["reading_scope"] != "abstract_only" or not context["text"]:
        raise CaseError("A readable abstract is required; metadata alone remains a reference.")
    _fields(annotation, {"original_problem", "locator", "quote", "entities", "relations", "prerequisites"},
            {"original_problem", "locator", "quote", "entities", "relations"}, "annotation")
    if annotation["locator"] != "abstract":
        raise CaseError("The requested locator is outside the available source reading scope.")
    quote = require_text(annotation["quote"], "annotation.quote")
    if len(quote) > 12000:
        raise CaseError("Select a source excerpt of at most 12000 characters.")
    evidence = _anchor(context, quote, context["text"])
    problem = require_text(annotation["original_problem"], "annotation.original_problem")
    problem_anchor = _anchor(context, problem, quote)
    entities = index_records(annotation["entities"], "annotation.entities")
    relations = index_records(annotation["relations"], "annotation.relations")
    if not 1 <= len(entities) <= 8 or not 1 <= len(relations) <= 16:
        raise CaseError("A small native mechanism needs 1–8 entities and 1–16 relations.")
    native_entities = []
    for entity in entities.values():
        _fields(entity, {"id", "label", "role_type"}, {"id", "label", "role_type"}, "entity")
        if require_text(entity["role_type"], "entity.role_type") not in ROLES:
            raise CaseError("Use a declared native role or unknown.")
        anchor = _anchor(context, require_text(entity["label"], "entity.label"), quote)
        native_entities.append({**entity, "evidence": anchor})
    native_relations = []
    for relation in relations.values():
        _fields(relation, {"id", "from", "to", "direction", "quote"}, {"id", "from", "to", "direction", "quote"}, "relation")
        for endpoint in ("from", "to"):
            if require_text(relation[endpoint], f"relation.{endpoint}") not in entities:
                raise CaseError("Native relation endpoints must reference registered native entities.")
        if require_text(relation["direction"], "relation.direction") not in DIRECTIONS:
            raise CaseError("Use inhibits, promotes, associated or unknown for a native relation.")
        anchor = _anchor(context, relation["quote"], quote)
        if any(entities[relation[key]]["label"] not in relation["quote"] for key in ("from", "to")):
            raise CaseError("A relation quote must contain both endpoint phrases; review the excerpt or select a wider one.")
        native_relations.append({**relation, "evidence": anchor})
    prerequisites = annotation.get("prerequisites", [])
    if not isinstance(prerequisites, list) or len(prerequisites) > 16:
        raise CaseError("prerequisites must be an array of at most 16 source-backed conditions.")
    requires, prerequisite_evidence, normalized_keys = {}, [], set()
    for condition in prerequisites:
        _fields(condition, {"key", "state", "quote"}, {"key", "state", "quote"}, "prerequisite")
        key = require_text(condition["key"], "prerequisite.key")
        normalized = normalized_text(key)
        if normalized in normalized_keys or require_text(condition["state"], "prerequisite.state") not in STATES:
            raise CaseError("Prerequisites need unique keys and present, absent or unknown states.")
        normalized_keys.add(normalized)
        requires[key] = condition["state"]
        prerequisite_evidence.append({**condition, "evidence": _anchor(context, condition["quote"], quote)})
    native = {
        "source_id": context["external_id"], "source_version": context["version"],
        "original_problem": problem, "problem_evidence": problem_anchor,
        "locator": "abstract", "quote": quote, "evidence": evidence,
        "entities": native_entities, "relations": native_relations,
        "requires": requires, "prerequisite_evidence": prerequisite_evidence,
    }
    return {"native": deepcopy(native), "signatures": mechanism_signatures(native),
            "extraction": {"mode": "manual_source_only", "context_sha256": _digest(context)},
            "checks": {"excerpt_status": "located", "graph_status": "closed",
                       "source_faithfulness": "needs_human_review", "target_applicability": "not_evaluated",
                       "method_status": "unknown", "empirical_status": "unknown", "auto_execute": False}}


def mechanism_signatures(native: dict) -> dict:
    """Canonicalize small directed role graphs, preserving edge multiplicity.

    Ignore IDs, ordering, names and prose. Preserve role, topology, direction
    and declared prerequisite keys/states. Exact canonicalization is bounded
    to eight nodes (at most 8! permutations); no graph hash collision heuristic.
    Matching signatures suggest a review, never automatic merging or proof.
    """
    entities = native["entities"]
    if not 1 <= len(entities) <= 8:
        raise CaseError("Signatures support 1–8 entities.")
    roles = sorted({entity["role_type"] for entity in entities})
    groups = [[e["id"] for e in entities if e["role_type"] == role] for role in roles]
    canonical_edges = None
    for choices in product(*(permutations(group) for group in groups)):
        ordering = [identifier for group in choices for identifier in group]
        positions = {identifier: i for i, identifier in enumerate(ordering)}
        edges = tuple(sorted((positions[edge["from"]], positions[edge["to"]], edge["direction"]) for edge in native["relations"]))
        if canonical_edges is None or edges < canonical_edges:
            canonical_edges = edges
    graph = {"roles": [role for role, group in zip(roles, groups) for _ in group], "edges": canonical_edges}
    prerequisites = sorted((normalized_text(key), state) for key, state in native["requires"].items())
    keywords = sorted(set(re.findall(r"[^\W_]+", normalized_text(" ".join([native["original_problem"], *(e["label"] for e in entities)])))))
    return {"version": "native-role-graph-v1", "structure_sha256": _digest(graph),
            "scope_sha256": _digest({"graph": graph, "prerequisites": prerequisites}),
            "keywords": keywords}


def compare_mechanisms(left: dict, right: dict) -> dict:
    a, b = left["signatures"], right["signatures"]
    compatible = a["version"] == b["version"]
    return {"left": {"native_id": left["native_id"], "version": left["version"]},
            "right": {"native_id": right["native_id"], "version": right["version"]},
            "signature_versions_compatible": compatible,
            "same_structure": compatible and a["structure_sha256"] == b["structure_sha256"],
            "same_declared_scope": compatible and a["scope_sha256"] == b["scope_sha256"],
            "shared_keywords": sorted(set(a["keywords"]) & set(b["keywords"])),
            "source_references": [left["source_reference"], right["source_reference"]],
            "distinct_source_records": left["source_reference"]["source_id"] != right["source_reference"]["source_id"],
            "independent_publications": "not_established", "status": "review_required", "auto_execute": False,
            "notes": ["Signatures compare declared roles, directions and prerequisite labels, not scientific equivalence.",
                      "Source excerpts, interpretation and independent publication identity still need review."]}
