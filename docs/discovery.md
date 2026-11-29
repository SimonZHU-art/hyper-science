# Durable offline discovery

S07 adds a runnable CLI/API discovery coordinator. A run freezes the confirmed frame, declared reading scopes and field labels, explicit query groups, budget, catalog content and a bounded mechanism-library snapshot. New sources remain annotation inputs; this slice does not invent mechanisms or candidates from their titles. The browser discovery workspace, public-provider adapters and model extraction remain later slices.

## Starting and advancing

First import the baseline with `topic-create`, inspect the draft and confirm it with `frame-confirm` (see [persistence.md](persistence.md)). Replace `TOPIC_ID` and `RUN_ID` below with the IDs actually returned. The sample request uses synthetic sources pinned to frame 1.

```sh
python3 -m hyperscience discovery-create TOPIC_ID examples/discovery-request.json
python3 -m hyperscience discovery-show TOPIC_ID RUN_ID
python3 -m hyperscience discovery-advance TOPIC_ID RUN_ID --expected-revision 1
```

Read the returned revision before each subsequent `discovery-advance`. One advance handles at most one query group; repeat until `state.status` is `completed`, `failed` or `cancelled`. Claiming and finishing a batch each create an event, so revisions are not batch numbers. All commands accept `--db`. A fresh process can continue between completed batches because the state is in SQLite, not worker memory.

```sh
python3 -m hyperscience discovery-stop TOPIC_ID RUN_ID --expected-revision CURRENT_REVISION --actor local-researcher --note 'Stop further exploration.'
python3 -m hyperscience discovery-show TOPIC_ID RUN_ID --revision 1
python3 -m hyperscience discovery-list TOPIC_ID
```

This is request-driven execution, not a background queue daemon. HTTP clients use the [discovery routes](api.md#discovery-routes) to create, inspect, advance or stop a run. State changes require an expected revision, preventing duplicate clicks from consuming the same batch twice. There is no account authentication; actor names are record labels.

## Scope and accounting

Consent explicitly states `allow_external`, allowed `reading_scopes` and field labels. Every query has a field, keyword text and purpose (`baseline`, `transfer` or `counterevidence`). A purpose records search intent; it does not establish that a retrieved record is actually counterevidence. Field matching normalizes case/spacing, without inferring disciplinary equivalence. Local search requires every whitespace-separated query token in the title or readable abstract; it has no stemming, semantic retrieval or ranking.

Metadata scope removes abstract text before searching, hashing or retaining a source receipt. Sources from other fields are omitted from the frozen catalog. Replay responses retain their original source IDs and identify IDs outside the catalog scope; these IDs cannot make excluded content readable. Excluded, metadata-only, same-field and unreadable records have distinct source statuses. At creation, a run also checks the topic's current source exclusions; an older frame cannot silently reenable withdrawn evidence. A default frame catalog whose source has a newer version is marked `source_version_changed`. These eligibility reasons are saved separately from the original content. Different identifiers with a common DOI can share a publication key, but their content/version records are not merged and independent publication is not asserted.

| Resource | Default/maximum in this slice | Accounting |
| --- | --- | --- |
| Mechanisms | 20 | Frozen library screening records; omitted records retain scope/cap reasons |
| Query groups | 40 | Reserved atomically before each batch, including a later failed/cancelled batch |
| Sources | 120 | Returned results inspected across batches, including repeated IDs; unique records are stored once in run progress |
| Deep evaluations | 8 | Saved cap; operation not implemented, actual usage stays zero |
| Priority comparisons | 3 | Saved cap; operation not implemented, actual usage stays zero |
| Model calls | 28 | Saved cap and shared reservation helper; no model client/repair calls in this slice |

Caps can be lowered to zero, but cannot be raised beyond these bounds. An input catalog itself may contain up to 120 local records; a lower source budget limits results inspected during discovery, not the size of an already supplied snapshot. Truncated result counts and cap completion reasons are retained. Query budget exhaustion leaves unprocessed query groups visible rather than marking them searched. Mechanism screening applies known source/condition gates, retains reference/review/blocked reasons, and never ranks or authorizes execution.

## Provider-response replay and fallback

The sample includes a supplied OpenAlex catalog 429 with a 90-second retry value followed by a supplied arXiv search 200. No request goes to either provider. Receipts are labelled `offline_replay`; this tests coordination, not public API availability or real literature retrieval. A callback used only by tests injects timeouts, malformed replies and a held operation for cancellation races.

A failed catalog uses the frozen local catalog. If consent permits and a fallback observation exists, the replayed search selects registered records from that catalog; failed/timed-out fallback uses the local snapshot instead. A successful empty search remains empty. The catalog operation runs once per run and is not repeatedly retried after a 429; later batches reuse its catalog mode. Retry values are preserved, with no automatic sleeping/retry. Live adapter cooldown and retry behavior will be implemented and verified with S18.

Each batch records its query, catalog version/hash, ordered provider receipts, source content hashes and reading scopes, matched/truncated counts and outcome. Source content always comes from a local frozen catalog in this slice, including when a provider response is replayed. An invalid second reply preserves the first receipt and fails the batch. Error messages from callback exceptions are not persisted; only their type is recorded.

## Cancellation, failure and history

The worker claims a batch under a short transaction, releases the database, and checks cancellation before provider-replay operations. A concurrent stop immediately records `cancelled`. An already dispatched operation may finish; its receipt is saved, its result is marked `discarded_after_stop`, and no new sources are adopted. Previously completed batches remain intact. Cancellation is cooperative and does not forcibly terminate an in-flight operation.

An interrupted process can leave a durable in-flight claim. There is deliberately no automatic lease expiry/retry that could duplicate a provider action. Inspect it, then use `discovery-stop --action fail` with a reason and create a new run. Failed/cancelled/completed runs cannot restart. If an old worker eventually returns, its late receipt cannot resurrect the run or replace accepted results.

Run requests, event revisions and batches have update/delete guards. Schema 2 upgrades to schema 3 in a transaction; failed migration DDL rolls back. Reading an old event shows only the batches available at that revision. Later frame edits and mechanism retirements do not rewrite a run's original snapshot. Such a historical snapshot is not a fresh endorsement of retired evidence: later adoption must recheck current evidence and authorization.

A completed run with no sources says `no_sources_in_searched_scope`. Absence of a verified transferable mechanism in this library is reported separately. Neither statement proves that no mechanism exists in the literature. New cross-field abstracts are marked `awaiting_annotation`, pending the source-only workflow from S06.

## Observed verification

117 tests pass, including the earlier suite and new consent/scope failures, metadata redaction, caps, duplicate result accounting, competing advances, cancellation during a held provider operation, partial receipt preservation, withdrawn/changed-source gates, durable failure/recovery, history isolation, database upgrade rollback and standard-library CLI subprocesses.

A real temporary Uvicorn service exercised three batches, 429 replay/fallback, stale-revision 409, cancellation, empty results, a source cap, frame changes and restart/reopening. It was stopped after verification. Six HTTP-generated cases (01, 02, 03, 04, 07, 08) pass the unchanged checker. The other six application outputs remain future work; checker self-tests are not counted as application acceptance. No new frontend, live provider or model validation is claimed.
