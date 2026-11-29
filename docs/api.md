# Local API

Install `requirements.txt` in a virtual environment for the service, or `requirements-dev.txt` to run the HTTP tests as well. Both files pin exact versions. The exercised environment is macOS/Python 3.12.6; other platforms have not been tested in this slice.

```sh
.venv/bin/python -m hyperscience serve --db data/hyperscience.sqlite3 --port 8820
```

The CLI accepts only loopback hosts. It does not publish a site or provide account authentication. `confirmed_by` is a caller-supplied review label, not verified identity or execution permission. The ASGI factory `hyperscience.api:create_app` accepts a database path; its default uses `HYPERSCIENCE_DB` or `data/hyperscience.sqlite3`. Importing the module alone creates no database; startup initializes the schema before requests run.

## Routes

All routes below start with `/api`. Requests and responses use JSON.

| Method and path | Purpose |
| --- | --- |
| `GET /health` | Service liveness and offline mode; not a scientific-validity or continuous storage-readiness check |
| `GET /openapi.json` | Generated request/response contract; no CDN assets required |
| `GET /examples/baseline` | Unchanged synthetic teaching input; no record creation or expected result |
| `GET /topics` | List topic summaries |
| `POST /topics` | Create an unconfirmed topic from original question, frame and optional brief/sources |
| `POST /topics/import` | Import the topic/frame/source portion of a case envelope; does not save a candidate or confirm a frame |
| `GET /topics/{topic_id}` | Read current draft, confirmed-version list and current source references |
| `PUT /topics/{topic_id}/draft` | Save an edited frame with its expected draft revision |
| `POST /topics/{topic_id}/frames` | Explicitly confirm a draft and pin its current source versions |
| `GET /topics/{topic_id}/frames/{version}` | Read that exact immutable historical snapshot |
| `POST /topics/{topic_id}/sources` | Save a source version; identical content reuses the latest version |
| `GET /topics/{topic_id}/sources/{source_id}/versions/{version}` | Read an exact source version belonging to the topic |
| `GET /topics/{topic_id}/sources/{source_id}/versions/{version}/extraction-context` | Allowlisted source-only context, without a target question/frame |
| `POST /topics/{topic_id}/mechanisms` | Compile manual source annotations into a proposed mechanism version |
| `GET /topics/{topic_id}/mechanisms` | List current mechanism records, including retired ones |
| `GET /topics/{topic_id}/mechanisms/{native_id}` | Read the latest mechanism record |
| `GET /topics/{topic_id}/mechanisms/{native_id}/versions/{version}` | Read an exact immutable mechanism version |
| `PUT /topics/{topic_id}/mechanisms/{native_id}` | Append a proposed revision against a source version; require expected current version and reason |
| `POST /topics/{topic_id}/mechanisms/{native_id}/reviews` | Append source-faithfulness verification or retirement with actor and note |
| `POST /topics/{topic_id}/mechanisms/compare` | Compare two explicitly selected mechanism versions; return review required |
| `GET /topics/{topic_id}/frames/{version}/mechanisms` | Screen the current mechanism library against a confirmed frame; no ranking or frozen run creation |
| `POST /evaluations/offline` | Evaluate supplied case data without saving it |
| `POST /topics/{topic_id}/frames/{version}/evaluate` | Evaluate a proposed native mechanism/mapping against the specified saved frame |

For example, import the synthetic baseline:

```sh
curl -sS -H 'Content-Type: application/json' --data-binary @fixtures/01-baseline.json \
  http://127.0.0.1:8820/api/topics/import
```

Use the returned topic ID to confirm with `{"expected_revision": 1, "confirmed_by": "synthetic-demo"}`. Draft updates accept `{"expected_revision": 1, "frame": {...}}`. The expected revision is a JSON integer, not a string or Boolean. A stale revision returns a conflict instead of replacing another edit. Confirmation of an unchanged draft/source set is idempotent; changed sources require a new draft revision before another confirmation.

An intake draft may start without objects or outcomes. Confirmation requires at least one object and observable; an empty frame returns 422 without creating a confirmed version. When `frontend/dist/index.html` exists at app creation, `/` also serves the built browser workbench. API paths retain their JSON responses and errors.

A saved-frame evaluation accepts only `case_id` (optional), `native` and `draft`. It loads the question, frame and pinned sources itself. `native.source_id` refers to the source's original ID within that topic; the response also supplies persistent source IDs and local versions. The returned `frame_reference`, `source_references` and `evaluation` keep provenance separate from the scientific checks. This operation does not yet save a discovery run, candidate or validation plan.

Mechanism creation takes `source_id`, `source_version`, `actor` and `annotation` (see `examples/native-reserve.annotation.json`). It accepts no target question/frame or client-supplied verification state. Review takes `expected_version`, `action` (`verify` or `retire`), `actor` and `note`; both review and revision append immutable versions. Verification concerns source faithfulness and leaves empirical validity unknown. Updated sources require re-extraction before verification. Comparison takes `left` and `right`, each with `native_id` and `version`; different signature algorithm versions are not treated as equal graphs. [mechanisms.md](mechanisms.md) documents the source limits and current-library screening semantics.

## Errors and scientific outcomes

Errors have the form `{"error": {"code": "conflict", "message": "...", "details": []}}`.

| HTTP status | Meaning |
| --- | --- |
| 200 / 201 | The operation completed; read the evaluation's scientific status separately |
| 404 | Unknown route, topic or requested historical version |
| 409 | A stale draft or stored-record conflict; reload and review before retrying |
| 422 | Malformed JSON, invalid fields/types, bad graph references or an unsupported workflow |
| 503 | Storage unavailable; the request did not become a successful research result |
| 500 | Unexpected internal failure, without returning a traceback or internal data |

`needs_evidence`, `rejected_evidence` and `blocked` are meaningful evaluation results and can accompany HTTP 200. Locating a quote or successfully handling a request does not establish empirical support. Automatic execution remains false.

Command envelopes reject extra fields; typed research records preserve additional provenance/annotations. Original question text is not trimmed. Domain checks still run after type validation. Validation errors identify the field but omit the full input body; storage errors omit raw SQL and filesystem details. No permissive cross-origin access is enabled; the built UI shares the API origin and Vite development uses a local proxy.

The implementation follows the official [Pydantic strict-validation conventions](https://docs.pydantic.dev/latest/concepts/strict_mode/) and [FastAPI exception-handler interface](https://fastapi.tiangolo.com/tutorial/handling-errors/). Package versions and actual behavior are pinned and tested in this repository; the six implemented fixed-case expectations still come only from the unchanged independent test contract.

## Discovery routes

These routes also start with `/api`. See [discovery.md](discovery.md) for scope, budget accounting, cooperative cancellation and offline-replay limitations.

| Method and path | Purpose |
| --- | --- |
| `POST /topics/{topic_id}/discovery` | Create a queued run from an explicit confirmed frame, consent, query groups, optional budget/catalog/replay and actor |
| `GET /topics/{topic_id}/discovery` | List saved runs with their frozen requests and current progress |
| `GET /topics/{topic_id}/discovery/{run_id}` | Read progress, source receipts and batches |
| `GET /topics/{topic_id}/discovery/{run_id}/revisions/{revision}` | Read the state and available batches at that exact event revision |
| `POST /topics/{topic_id}/discovery/{run_id}/advance` | Execute at most one batch, with `expected_revision`; a concurrent/stale attempt receives 409 |
| `POST /topics/{topic_id}/discovery/{run_id}/stop` | Supply `expected_revision`, `actor`, `note` and optional `action` (`cancel` or `fail`) |

Creation returns 201. Advance returns 200 with the resulting run, including a durable `failed` state if a provider-replay batch failed. This status is separate from a scientific finding and from a request/storage error. A cancelled or failed run cannot restart. A client can read the current state after a timeout; it must not blindly repeat an old revision.

The example `examples/discovery-request.json` is a synthetic replay request. `catalog` defaults to the sources pinned to the chosen frame. `replay` may be omitted/null for local keyword search. `allow_external: true` is a recorded permission boundary; this slice still makes no public-provider/model requests. Explicit `false` skips all external replay operations. Command schemas reject Boolean/string revision and budget coercions, unknown command fields, unsupported scopes and unconsented query fields.
