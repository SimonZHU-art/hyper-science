"""Bounded offline discovery and explicitly labelled provider-response replay.

No network or model client is used here. Replaying an HTTP status is evidence
about software behavior, never a claim that a public provider was contacted.
"""

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json

from .contracts import CaseError
from .judgment import index_records, require_object, require_text
from .mechanisms import same_field


DEFAULT_CAPS = {"mechanisms": 20, "deep_evaluations": 8, "priority_comparisons": 3,
                "query_groups": 40, "sources": 120, "model_calls": 28}
TERMINAL = {"completed", "failed", "cancelled"}
SCOPES = {"metadata_only", "abstract_only"}


def digest(value):
    try:
        text = json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)
    except (TypeError, ValueError) as error:
        raise CaseError("Discovery records must contain finite JSON values.") from error
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def strict_fields(value, allowed, location):
    require_object(value, location)
    if set(value) - set(allowed):
        raise CaseError(f"Unexpected fields in {location}: {', '.join(sorted(set(value) - set(allowed)))}")


def text_list(value, location, *, nonempty=True):
    if not isinstance(value, list) or (nonempty and not value):
        raise CaseError(f"{location} must be a {'nonempty ' if nonempty else ''}list.")
    for item in value:
        require_text(item, location)
    if len(value) != len(set(value)):
        raise CaseError(f"{location} must not contain duplicates.")
    return value


def normalize_caps(value):
    strict_fields(value, DEFAULT_CAPS, "budget")
    caps = {**DEFAULT_CAPS, **value}
    for key, amount in caps.items():
        if type(amount) is not int or not 0 <= amount <= DEFAULT_CAPS[key]:
            raise CaseError(f"budget.{key} must be an integer from 0 to {DEFAULT_CAPS[key]}.")
    return caps


def reserve(usage, caps, dimension, amount=1):
    """One counter per resource; repair/expansion must use model_calls too."""
    if dimension not in DEFAULT_CAPS or type(amount) is not int or amount < 0:
        raise CaseError("Invalid budget reservation.")
    if usage[dimension] + amount > caps[dimension]:
        return False
    usage[dimension] += amount
    return True


def validate_observation(value, operation):
    strict_fields(value, {"provider", "operation", "http_status", "retry_after_seconds", "source_ids"}, "provider observation")
    require_text(value.get("provider"), "provider")
    if value.get("operation") != operation:
        raise CaseError(f"Expected a {operation} observation.")
    status = value.get("http_status")
    if type(status) is not int or not 100 <= status <= 599:
        raise CaseError("http_status must be an integer from 100 to 599.")
    retry = value.get("retry_after_seconds", 0)
    if type(retry) is not int or retry < 0 or retry > 86400:
        raise CaseError("retry_after_seconds must be an integer from 0 to 86400.")
    text_list(value.get("source_ids", []), "source_ids", nonempty=False)


def normalize_replay(value, available_ids):
    if value is None:
        return None
    strict_fields(value, {"primary", "fallback"}, "replay")
    if "primary" not in value:
        raise CaseError("Replay requires a primary catalog observation.")
    validate_observation(value["primary"], "catalog")
    value = {key: item for key, item in value.items() if item is not None}
    if "primary" not in value:
        raise CaseError("Replay requires a primary catalog observation.")
    if "fallback" in value:
        validate_observation(value["fallback"], "search")
    for observation in value.values():
        if set(observation.get("source_ids", [])) - available_ids:
            raise CaseError("Replay source_ids must resolve to the supplied catalog.")
    return deepcopy(value)


def scoped_source(source, consent):
    """Do not expose hidden abstract text through a metadata-only receipt."""
    for key in ("id", "title", "field"):
        require_text(source.get(key), f"source.{key}")
    if source.get("reading_scope") not in SCOPES or type(source.get("excluded", False)) is not bool:
        raise CaseError("Invalid source reading scope or excluded flag.")
    if source.get("abstract") is not None and not isinstance(source["abstract"], str):
        raise CaseError("Source abstract must be text or null.")
    if not any(same_field(source["field"], field) for field in consent["fields"]):
        return None
    allowed = consent["reading_scopes"]
    scope = source["reading_scope"]
    if scope not in allowed:
        if "metadata_only" not in allowed:
            return None
        scope = "metadata_only"
    result = {key: deepcopy(source[key]) for key in
              ("id", "title", "field", "nature", "doi", "publication_version", "url") if key in source}
    result.update(reading_scope=scope, excluded=source.get("excluded", False),
                  abstract=source.get("abstract") if scope == "abstract_only" else None)
    return result


def normalize_request(request, frame_sources):
    strict_fields(request, {"frame_version", "actor", "consent", "budget", "queries", "catalog", "replay"}, "discovery request")
    version = request.get("frame_version")
    if type(version) is not int or version < 1:
        raise CaseError("frame_version must be a positive integer.")
    require_text(request.get("actor"), "actor")
    consent = request.get("consent")
    strict_fields(consent, {"allow_external", "reading_scopes", "fields"}, "consent")
    if type(consent.get("allow_external")) is not bool:
        raise CaseError("Explicit Boolean allow_external consent is required.")
    scopes = text_list(consent.get("reading_scopes"), "reading_scopes")
    if set(scopes) - SCOPES:
        raise CaseError("This slice supports metadata and abstracts only.")
    text_list(consent.get("fields"), "consent.fields")
    if len(consent["fields"]) > 40:
        raise CaseError("At most 40 field labels are supported.")
    queries = request.get("queries")
    if not isinstance(queries, list) or not 1 <= len(queries) <= 40:
        raise CaseError("Provide 1 to 40 explicit query groups.")
    for query in queries:
        strict_fields(query, {"text", "field", "purpose"}, "query")
        require_text(query.get("text"), "query.text")
        require_text(query.get("field"), "query.field")
        if len(query["text"]) > 500 or query.get("purpose") not in {"baseline", "transfer", "counterevidence"}:
            raise CaseError("Query needs a supported purpose and at most 500 characters.")
        if not any(same_field(query["field"], field) for field in consent["fields"]):
            raise CaseError("Every query must be inside the consented field scope.")
    catalog = request.get("catalog")
    if catalog is None:
        catalog = {"version": f"frame-{version}", "sources": [entry["source"] for entry in frame_sources]}
    strict_fields(catalog, {"version", "sources"}, "catalog")
    require_text(catalog.get("version"), "catalog.version")
    sources = index_records(catalog.get("sources"), "catalog.sources")
    if len(sources) > 120:
        raise CaseError("An offline catalog can contain at most 120 source records.")
    replay = normalize_replay(request.get("replay"), set(sources))
    visible = [record for source in sources.values() if (record := scoped_source(source, consent)) is not None]
    return {"frame_version": version, "actor": request["actor"], "consent": deepcopy(consent),
            "budget": normalize_caps(request.get("budget", {})), "queries": deepcopy(queries),
            "catalog": {"version": catalog["version"], "sources": visible}, "replay": replay,
            "omitted_scope_records": len(sources) - len(visible), "mode": "offline_replay" if replay else "local_snapshot"}


def replay_attempt(observation, transport=None):
    """The injectable callback exercises interruption/failure, never claims live I/O."""
    receipt = {"provider": observation["provider"], "operation": observation["operation"],
               "mode": "offline_replay", "observed_at": datetime.now(timezone.utc).isoformat(),
               "input_sha256": digest(observation)}
    try:
        reply = deepcopy(observation) if transport is None else transport(deepcopy(observation))
        validate_observation(reply, observation["operation"])
        if reply["provider"] != observation["provider"]:
            raise CaseError("A replay response cannot change its provider identity.")
        status = reply["http_status"]
        receipt.update(http_status=status, retry_after_seconds=reply.get("retry_after_seconds", 0),
                       status="completed" if 200 <= status < 300 else "rate_limited" if status == 429 else "failed",
                       source_ids=reply.get("source_ids", []))
    except (TimeoutError, OSError) as error:
        receipt.update(http_status=None, status="timed_out" if isinstance(error, TimeoutError) else "failed",
                       retry_after_seconds=0, source_ids=[], error_kind=type(error).__name__)
    except Exception as error:
        receipt.update(http_status=None, status="failed", retry_after_seconds=0,
                       source_ids=[], error_kind=type(error).__name__, fatal=True)
    return receipt


def retrieve(catalog, replay, allow_external, *, query=None, limit=120, active=lambda: True, transport=None, catalog_mode=None):
    """Replay catalog failure then bounded fallback, or search the local snapshot."""
    attempts, selected = [], catalog["sources"]
    mode, fallback = catalog_mode or "snapshot", "local_snapshot"
    def failed(receipt):
        return {"sources": [], "provider_attempts": attempts, "catalog_mode": mode,
                "fallback": fallback, "discarded_after_cancel": False, "matched_count": 0,
                "truncated_count": 0, "error_kind": receipt["error_kind"]}
    if replay and allow_external and active():
        if catalog_mode is None:
            primary = replay_attempt(replay["primary"], transport)
            attempts.append(primary)
            if primary.get("fatal"):
                return failed(primary)
            if primary["status"] == "completed":
                mode = "replay"
        if mode == "snapshot" and "fallback" in replay and active():
            response = replay_attempt(replay["fallback"], transport)
            attempts.append(response)
            if response.get("fatal"):
                return failed(response)
            if response["status"] == "completed":
                identifiers = set(response["source_ids"])
                available = {s["id"] for s in selected}
                known = available | {s for observation in replay.values() for s in observation.get("source_ids", [])}
                if identifiers - known:
                    response.update(status="failed", fatal=True, error_kind="UnregisteredReplaySource")
                    return failed(response)
                response["outside_catalog_scope_ids"] = [s for s in response["source_ids"] if s not in available]
                selected = [source for source in selected if source["id"] in identifiers]
                fallback = "replayed_search"
    if not active():
        return {"sources": [], "provider_attempts": attempts, "catalog_mode": mode,
                "fallback": fallback, "discarded_after_cancel": True, "matched_count": 0, "truncated_count": 0}
    if query:
        tokens = query["text"].casefold().split()
        selected = [source for source in selected if same_field(source["field"], query["field"])
                    and all(token in (source["title"] + " " + (source.get("abstract") or "")).casefold() for token in tokens)]
    matched = len(selected)
    return {"sources": deepcopy(selected[:limit]), "provider_attempts": attempts, "catalog_mode": mode,
            "fallback": fallback, "discarded_after_cancel": False, "matched_count": matched,
            "truncated_count": max(0, matched - limit)}


def replay_retrieval(value, sources):
    """Evaluate supplied receipts; never perform the fixture's claimed HTTP calls."""
    strict_fields(value, {"allow_external", "primary", "local_catalog", "fallback"}, "retrieval")
    if type(value.get("allow_external")) is not bool:
        raise CaseError("retrieval.allow_external must be Boolean.")
    catalog = value.get("local_catalog")
    strict_fields(catalog, {"version", "fields"}, "local_catalog")
    require_text(catalog.get("version"), "local_catalog.version")
    fields = text_list(catalog.get("fields"), "local_catalog.fields")
    replay = normalize_replay({key: value[key] for key in ("primary", "fallback") if key in value}, set(sources))
    selected = [source for source in sources.values() if any(same_field(source["field"], field) for field in fields)]
    result = retrieve({"version": catalog["version"], "sources": selected}, replay, value["allow_external"])
    result.update(retrieval_mode="offline_replay", catalog_version=catalog["version"], query_scope="not_supplied")
    return result
