"""Offline checks for question grounding, source anchors and graph references.

These checks establish what the supplied text and IDs support. They do not
establish the effect of a transferred mechanism in a new research setting.
"""

import hashlib
import re
from typing import Any

from .contracts import CaseError


def require_object(value: Any, path: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise CaseError(f"{path} must be an object.")
    return value


def require_text(value: Any, path: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise CaseError(f"{path} must be a nonempty string.")
    return value


def index_records(value: Any, path: str) -> dict[str, dict[str, Any]]:
    if not isinstance(value, list):
        raise CaseError(f"{path} must be an array.")
    indexed = {}
    for position, record in enumerate(value):
        item_path = f"{path}[{position}]"
        record = require_object(record, item_path)
        identifier = require_text(record.get("id"), f"{item_path}.id")
        if identifier in indexed:
            raise CaseError(f"{path} contains duplicate ID {identifier!r}.")
        indexed[identifier] = record
    return indexed


# A deliberately small vocabulary, not a dimensional analysis engine. Unknown
# parenthetical text is not silently interpreted as a measurement unit.
_UNIT_ALIASES = {
    "s": "seconds", "second": "seconds", "seconds": "seconds",
    "min": "minutes", "minute": "minutes", "minutes": "minutes",
    "h": "hours", "hour": "hours", "hours": "hours",
    "day": "days", "days": "days",
    "m": "meters", "meter": "meters", "meters": "meters",
    "metre": "meters", "metres": "meters",
    "km": "kilometers", "kilometer": "kilometers", "kilometers": "kilometers",
    "kg": "kilograms", "kilogram": "kilograms", "kilograms": "kilograms",
    "g": "grams", "gram": "grams", "grams": "grams",
    "%": "%", "percent": "%", "percentage": "%", "fraction": "fraction",
}
_UNIT_SYMBOLS = {"s", "min", "h", "m", "km", "kg", "g", "%"}


def _canonical_unit(text: str) -> str | None:
    text = text.strip()
    # Symbols are case-sensitive: for example, M must not become meters.
    key = text if text.casefold() in _UNIT_SYMBOLS else text.casefold()
    return _UNIT_ALIASES.get(key)


def ground_observables(question: str, frame: dict[str, Any]) -> list[dict[str, Any]]:
    """Ground label (unit) phrases; retain exact Python character offsets."""
    entities = index_records(frame.get("entities"), "frame.entities")
    observables = frame.get("observables")
    if not isinstance(observables, list):
        raise CaseError("frame.observables must be an array.")
    results = []
    seen = set()
    for position, observable in enumerate(observables):
        path = f"frame.observables[{position}]"
        observable = require_object(observable, path)
        entity_id = require_text(observable.get("entity_id"), f"{path}.entity_id")
        if entity_id not in entities or entity_id in seen:
            raise CaseError(f"{path}.entity_id must reference a unique registered entity.")
        seen.add(entity_id)
        label = require_text(entities[entity_id].get("label"), f"entity {entity_id}.label")
        declared = observable.get("unit")
        if declared is not None:
            require_text(declared, f"{path}.unit")
        label_pattern = r"\s+".join(re.escape(word) for word in label.split())
        pattern = re.compile(
            rf"(?<!\w){label_pattern}\s*\(\s*(?P<unit>[^()\n]+?)\s*\)",
            re.IGNORECASE,
        )
        evidence = []
        for match in pattern.finditer(question):
            unit_text = match.group("unit").strip()
            evidence.append({
                "locator": "brief.original_question", "quote": match.group(),
                "start": match.start(), "end": match.end(),
                "unit_text": unit_text, "unit": _canonical_unit(unit_text),
            })
        supported = {item["unit"] for item in evidence if item["unit"] is not None}
        unit = None
        status = "unknown"
        reason = "No unambiguous supported unit is attached to this observable in the question."
        if len(supported) == 1 and all(item["unit"] is not None for item in evidence):
            unit = next(iter(supported))
            if declared is not None and _canonical_unit(declared) != unit:
                unit, status = None, "conflict"
                reason = "The proposed frame unit conflicts with the question; review is required."
            else:
                status = "grounded"
                reason = "The original question explicitly associates this observable with the unit."
        elif len(supported) > 1:
            status = "conflict"
            reason = "The question gives different units for this observable; review is required."
        results.append({
            "entity_id": entity_id, "unit": unit, "proposed_unit": declared,
            "status": status, "reason": reason, "evidence": evidence,
        })
    return results


def check_source(native: dict[str, Any], sources: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Check only the designated source and locator, without changing its scope."""
    source_id = require_text(native.get("source_id"), "native.source_id")
    source = sources.get(source_id)
    if source is None:
        return {"status": "rejected", "source_id": source_id, "reading_scope": None,
                "reason": "The cited source ID is not registered.", "anchor": None}
    scope = source.get("reading_scope")
    if scope not in ("abstract_only", "metadata_only"):
        raise CaseError("This slice supports abstract_only and metadata_only sources only.")
    excluded = source.get("excluded", False)
    if not isinstance(excluded, bool):
        raise CaseError(f"source {source_id}.excluded must be Boolean.")
    result = {"status": "rejected", "source_id": source_id, "reading_scope": scope,
              "reason": "", "anchor": None}
    if excluded:
        result["reason"] = "The cited source is explicitly excluded."
    elif scope == "metadata_only":
        result.update(status="reference", reason="Metadata can identify a reference but cannot support a mechanism quote.")
    elif native.get("locator") != "abstract":
        result["reason"] = "The claimed locator is not available within the recorded reading scope."
    else:
        abstract, quote = source.get("abstract"), native.get("quote")
        if not isinstance(abstract, str) or not abstract.strip():
            result["reason"] = "No readable abstract was supplied."
        elif not isinstance(quote, str) or not quote.strip() or quote not in abstract:
            result["reason"] = "The exact nonempty quote is absent from the designated abstract."
        else:
            start = abstract.index(quote)
            result.update(status="verified", reason="The exact quote is present at the recorded abstract location.")
            result["anchor"] = {
                "source_id": source_id, "source_version": source.get("version"),
                "source_nature": source.get("nature"), "locator": "abstract",
                "quote": quote, "start": start, "end": start + len(quote),
                "content_sha256": hashlib.sha256(abstract.encode("utf-8")).hexdigest(),
            }
    return result


def check_mapping(native: dict[str, Any], draft: dict[str, Any], frame: dict[str, Any]) -> dict[str, Any]:
    """Check ID closure only; role and scientific correspondence remain open."""
    native_id = require_text(native.get("id"), "native.id")
    entities = index_records(native.get("entities"), "native.entities")
    relations = index_records(native.get("relations"), "native.relations")
    targets = index_records(frame.get("entities"), "frame.entities")
    choices = require_object(draft.get("entity_choices"), "draft.entity_choices")
    edges = require_object(draft.get("relation_choices"), "draft.relation_choices")
    issues = []
    if draft.get("native_id") != native_id:
        issues.append("The draft references a different native mechanism.")
    if not entities or not relations:
        issues.append("A baseline mapping needs a nonempty native graph.")
    extra_slots = [key for key in choices if key not in entities]
    extra_relations = [key for key in edges if key not in relations]
    if extra_slots or extra_relations:
        issues.append("Unregistered draft choices require review; isolation/repair is not implemented yet.")
    resolved = {}
    for entity_id in entities:
        choice = choices.get(entity_id)
        target_id = choice.get("target_id") if isinstance(choice, dict) else None
        if isinstance(target_id, str) and target_id in targets:
            resolved[entity_id] = target_id
        else:
            issues.append(f"Native entity {entity_id} has no registered target endpoint.")
    mapped, unresolved = [], []
    for relation_id, relation in relations.items():
        source_endpoint = require_text(relation.get("from"), f"relation {relation_id}.from")
        destination = require_text(relation.get("to"), f"relation {relation_id}.to")
        edge = edges.get(relation_id)
        if (source_endpoint not in resolved or destination not in resolved
                or not isinstance(edge, dict)
                or not isinstance(edge.get("target_direction"), str)
                or not edge["target_direction"].strip()):
            unresolved.append(relation_id)
        else:
            mapped.append(relation_id)
    if unresolved:
        issues.append("One or more native relations have an unresolved endpoint or missing relation choice.")
    return {
        "mapping_closed": not issues, "mapped_relation_ids": mapped,
        "unresolved_relation_ids": unresolved, "entity_bindings": resolved,
        "unregistered_entity_choices": extra_slots, "unregistered_relation_choices": extra_relations,
        "issues": issues, "scope": "ID references only; scientific correspondence is not established.",
    }


def check_conditions(native: dict[str, Any], frame: dict[str, Any]) -> dict[str, Any]:
    """Do not retain a proposal as eligible when a known prerequisite conflicts."""
    required = require_object(native.get("requires", {}), "native.requires")
    observed = require_object(frame.get("conditions", {}), "frame.conditions")
    checks = []
    for name, expected in required.items():
        actual = observed.get(name, "unknown")
        if expected not in ("present", "absent") or actual not in ("present", "absent", "unknown"):
            raise CaseError(f"Condition {name!r} must use present/absent, with unknown allowed for observations.")
        status = "unknown" if actual == "unknown" else ("met" if actual == expected else "not_met")
        checks.append({"condition": name, "required": expected, "observed": actual, "status": status})
    statuses = {item["status"] for item in checks}
    status = "not_met" if "not_met" in statuses else ("unknown" if "unknown" in statuses or not checks else "met")
    return {"status": status, "checks": checks}
