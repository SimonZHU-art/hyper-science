"""Durable discovery snapshots, optimistic batch claims and append-only receipts."""

import json
from uuid import uuid4

from .contracts import CaseError
from .discovery import DEFAULT_CAPS, TERMINAL, digest, normalize_request, reserve, retrieve
from .judgment import require_text
from .mechanisms import same_field
from .storage import Conflict, NotFound, ResearchStore, _json, _now


class DiscoveryStore(ResearchStore):
    def create_run(self, topic_id, request):
        with self._transaction():
            version = request.get("frame_version") if isinstance(request, dict) else None
            if type(version) is not int or version < 1:
                raise CaseError("frame_version must be a positive integer.")
            frame = self.get_frame(topic_id, version)
            spec = normalize_request(request, frame["sources"])
            pinned = {source["external_id"]: source for source in frame["sources"]}
            source_gates = {}
            for ref in self._current_source_refs(topic_id):
                current = self.get_source(topic_id, ref["source_id"], ref["version"])
                reasons = []
                if current["source"].get("excluded", False):
                    reasons.append("source_currently_excluded")
                if request.get("catalog") is None and ref["external_id"] in pinned and ref["version"] != pinned[ref["external_id"]]["version"]:
                    reasons.append("pinned_source_has_newer_version")
                if reasons:
                    source_gates[ref["external_id"]] = reasons
            screened = self._screen_mechanisms_snapshot(topic_id, version)["records"]
            library, omitted = [], []
            for record in screened:
                ref = record["mechanism"]["source_reference"]
                reason = None
                if ref["reading_scope"] not in spec["consent"]["reading_scopes"] or not any(
                        same_field(ref["field"], field) for field in spec["consent"]["fields"]):
                    reason = "outside_consent"
                elif len(library) >= spec["budget"]["mechanisms"]:
                    reason = "mechanism_cap"
                if reason:
                    omitted.append({"native_id": record["mechanism"]["native_id"], "reason": reason})
                else:
                    library.append(record)
            # The frame's source links are already immutable in SQLite. Keep
            # their references here, without duplicating out-of-scope abstracts.
            snapshot = {key: value for key, value in frame.items() if key != "sources"}
            snapshot["source_references"] = [{key: source[key] for key in
                                              ("source_id", "external_id", "version", "content_sha256")}
                                             for source in frame["sources"]]
            spec.update(frame_snapshot=snapshot, library=library, omitted_mechanisms=omitted,
                        source_gate_reasons=source_gates)
            run_id, now = "run_" + uuid4().hex, _now()
            self.connection.execute("INSERT INTO discovery_runs VALUES (?, ?, ?, ?, ?, ?)",
                                    (run_id, topic_id, version, _json(spec), digest(spec), now))
            usage = {key: 0 for key in DEFAULT_CAPS}
            usage["mechanisms"] = len(library)
            state = {"status": "queued", "cursor": 0, "usage": usage, "sources": [],
                     "active_token": None, "batch_count": 0, "catalog_mode": None,
                     "reasons": [], "actor": spec["actor"]}
            self._event(run_id, 1, "create", state)
        return self.get_run(topic_id, run_id)

    def _event(self, run_id, revision, action, state):
        self.connection.execute("INSERT INTO discovery_events VALUES (?, ?, ?, ?, ?)",
                                (run_id, revision, action, _json(state), _now()))

    def _run(self, topic_id, run_id, revision=None):
        row = self.connection.execute("SELECT * FROM discovery_runs WHERE topic_id = ? AND run_id = ?",
                                      (topic_id, run_id)).fetchone()
        if row is None:
            raise NotFound("Discovery run does not exist in this topic.")
        if revision is not None and (type(revision) is not int or revision < 1):
            raise CaseError("Discovery revision must be a positive integer.")
        event = self.connection.execute(
            "SELECT * FROM discovery_events WHERE run_id = ? AND (? IS NULL OR revision = ?) ORDER BY revision DESC LIMIT 1",
            (run_id, revision, revision)).fetchone()
        if event is None:
            raise NotFound("Discovery revision does not exist.")
        return row, event, json.loads(row["request_json"]), json.loads(event["state_json"])

    def get_run(self, topic_id, run_id, revision=None):
        row, event, spec, state = self._run(topic_id, run_id, revision)
        batches = [json.loads(batch[0]) for batch in self.connection.execute(
            "SELECT payload_json FROM discovery_batches WHERE run_id = ? AND batch_number <= ? ORDER BY batch_number",
            (run_id, state["batch_count"]))]
        state["in_flight"] = state.pop("active_token") is not None
        return {"run_id": run_id, "topic_id": topic_id, "created_at": row["created_at"],
                "request_sha256": row["content_sha256"], "request": spec, "revision": event["revision"],
                "action": event["action"], "updated_at": event["created_at"], "state": state,
                "batches": batches, "ranked": False, "auto_execute": False}

    def list_runs(self, topic_id):
        self._topic(topic_id)
        ids = self.connection.execute("SELECT run_id FROM discovery_runs WHERE topic_id = ? ORDER BY created_at, run_id", (topic_id,)).fetchall()
        return [self.get_run(topic_id, row[0]) for row in ids]

    @staticmethod
    def _expected(event, expected_revision):
        if type(expected_revision) is not int or expected_revision < 1:
            raise CaseError("expected_revision must be a positive integer.")
        if event["revision"] != expected_revision:
            raise Conflict("Discovery run changed; reload before advancing or stopping it.")

    def stop_run(self, topic_id, run_id, *, expected_revision, actor, note, action="cancel"):
        require_text(actor, "actor")
        require_text(note, "note")
        if action not in {"cancel", "fail"}:
            raise CaseError("Stop action must be cancel or fail.")
        with self._transaction():
            _, event, _, state = self._run(topic_id, run_id)
            self._expected(event, expected_revision)
            if state["status"] in TERMINAL:
                raise Conflict("A terminal run cannot be stopped or restarted; create a new run.")
            state.update(status="cancelled" if action == "cancel" else "failed", actor=actor,
                         reasons=["cancelled_by_researcher" if action == "cancel" else "interrupted_worker_marked_failed"], note=note)
            # Keep the claim until the in-flight worker records its final receipt.
            self._event(run_id, event["revision"] + 1, action, state)
        return self.get_run(topic_id, run_id)

    def claim_batch(self, topic_id, run_id, expected_revision):
        with self._transaction():
            _, event, spec, state = self._run(topic_id, run_id)
            self._expected(event, expected_revision)
            if state["status"] in TERMINAL or state["active_token"] is not None:
                raise Conflict("Run is terminal or a batch is already in flight.")
            reason = self._completion_reason(spec, state)
            if reason:
                self._complete(spec, state, reason)
                self._event(run_id, event["revision"] + 1, "complete", state)
                return None
            token = uuid4().hex
            assert reserve(state["usage"], spec["budget"], "query_groups")
            state.update(status="running", active_token=token)
            self._event(run_id, event["revision"] + 1, "claim_batch", state)
            return {"token": token, "number": state["batch_count"] + 1,
                    "query": spec["queries"][state["cursor"]], "spec": spec,
                    "catalog_mode": state["catalog_mode"],
                    "source_limit": spec["budget"]["sources"] - state["usage"]["sources"]}

    @staticmethod
    def _completion_reason(spec, state):
        if state["cursor"] >= len(spec["queries"]):
            return "queries_complete"
        if state["usage"]["query_groups"] >= spec["budget"]["query_groups"]:
            return "query_group_cap"
        if state["usage"]["sources"] >= spec["budget"]["sources"]:
            return "source_cap"
        return None

    @staticmethod
    def _complete(spec, state, reason):
        reasons = [reason]
        if not state["sources"]:
            reasons.append("no_sources_in_searched_scope")
        if not any(entry["status"] == "needs_evidence" for entry in spec["library"]):
            reasons.append("no_verified_transfer_mechanisms_in_frozen_library")
        if any(source["status"] == "awaiting_annotation" for source in state["sources"]):
            reasons.append("new_sources_require_source_only_annotation")
        state.update(status="completed", reasons=reasons)

    def batch_active(self, topic_id, run_id, token):
        _, _, _, state = self._run(topic_id, run_id)
        return state["status"] == "running" and state["active_token"] == token

    def finish_batch(self, topic_id, run_id, claim, result, error_kind=None):
        with self._transaction():
            _, event, spec, state = self._run(topic_id, run_id)
            if state["active_token"] != claim["token"]:
                raise Conflict("Batch claim is no longer valid.")
            discarded = state["status"] in TERMINAL or result.get("discarded_after_cancel", False)
            batch = {"number": claim["number"], "query": claim["query"], "mode": spec["mode"],
                     "catalog_version": spec["catalog"]["version"], "catalog_sha256": digest(spec["catalog"]),
                     "provider_attempts": result.get("provider_attempts", []), "source_receipts": [],
                     "catalog_mode": result.get("catalog_mode", "snapshot"),
                     "fallback": result.get("fallback"), "matched_count": result.get("matched_count", 0),
                     "truncated_count": result.get("truncated_count", 0),
                     "status": "discarded_after_stop" if discarded else "failed" if error_kind else "completed",
                     "error_kind": error_kind}
            if not discarded and not error_kind:
                seen = {source["source"]["id"] for source in state["sources"]}
                for source in result["sources"]:
                    if not reserve(state["usage"], spec["budget"], "sources"):
                        raise CaseError("Provider response exceeded the reserved source limit.")
                    status = "awaiting_annotation"
                    gates = spec["source_gate_reasons"].get(source["id"], [])
                    if source.get("excluded", False) or "source_currently_excluded" in gates: status = "excluded"
                    elif gates: status = "source_version_changed"
                    elif source["reading_scope"] == "metadata_only": status = "reference_metadata"
                    elif not source.get("abstract"): status = "unreadable_abstract"
                    elif same_field(source["field"], spec["frame_snapshot"]["frame"]["target_field"]): status = "reference_same_field"
                    receipt = {"source": source, "content_sha256": digest(source), "status": status,
                               "eligibility_reasons": gates,
                               "duplicate_in_run": source["id"] in seen,
                               "publication_key": str(source.get("doi") or source["id"]).strip().casefold()}
                    batch["source_receipts"].append(receipt)
                    if source["id"] not in seen:
                        state["sources"].append(receipt)
                        seen.add(source["id"])
                state["cursor"] += 1
                state["catalog_mode"] = result["catalog_mode"]
            state["active_token"] = None
            state["batch_count"] = claim["number"]
            if error_kind and not discarded:
                state.update(status="failed", reasons=["batch_failed"], error_kind=error_kind)
            elif not discarded:
                reason = self._completion_reason(spec, state)
                if reason:
                    self._complete(spec, state, reason)
            self.connection.execute("INSERT INTO discovery_batches VALUES (?, ?, ?, ?, ?)",
                                    (run_id, claim["number"], _json(batch), digest(batch), _now()))
            self._event(run_id, event["revision"] + 1, "finish_batch", state)
        return self.get_run(topic_id, run_id)


def advance_run(database, topic_id, run_id, expected_revision, *, transport=None):
    """One explicit batch per call. No connection/lock spans provider work."""
    with DiscoveryStore(database) as store:
        claim = store.claim_batch(topic_id, run_id, expected_revision)
        if claim is None:
            return store.get_run(topic_id, run_id)

    def active():
        with DiscoveryStore(database) as store:
            return store.batch_active(topic_id, run_id, claim["token"])

    error_kind, result = None, {}
    try:
        spec = claim["spec"]
        result = retrieve(spec["catalog"], spec["replay"], spec["consent"]["allow_external"],
                          query=claim["query"], limit=claim["source_limit"], active=active, transport=transport,
                          catalog_mode=claim["catalog_mode"])
        error_kind = result.get("error_kind")
    except Exception as error:
        # Do not copy transport exception messages (which can contain secrets).
        error_kind = type(error).__name__
    with DiscoveryStore(database) as store:
        return store.finish_batch(topic_id, run_id, claim, result, error_kind)
