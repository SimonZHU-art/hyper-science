# Workbench architecture

The implementation uses three layers behind one task-oriented workflow. Rules remain independent of the browser and model provider so that the same case can be replayed offline.

| Layer | Owns | Inputs and version boundary | Planned implementation |
| --- | --- | --- | --- |
| Judgment | Evidence anchors, unit grounding, role/edge closure, prerequisites, overlap, prediction and authorization gates | Confirmed frame + source version + mapping revision; emits reasoned checks | Pure Python domain functions with focused regression tests |
| Function | Intake, adapters, source-only extraction, discovery queues/batches, caps, cancellation and export coordination | Explicit request scope and budget; pins each run to a frame version | FastAPI/Pydantic services and React/TypeScript/Vite task UI |
| Asset | Original questions, sources, frames, native graphs, mappings, rounds, decisions, plans, negatives and export manifests | Immutable version references; originals retained alongside drafts | SQLite/FTS5, append-only versions, portable ZIP/JSON exports |

The first P0 slice has no external dependencies. Later dependencies will be added only for implemented capabilities and pinned when introduced. The reference documents identify NetworkX, Pint, SciPy and pypdf as possible reusable components; their presence in the reference does not mean they are installed or necessary at P0.

## Identity and ownership

| Object | Identity | Version and dependency | Who may change or confirm it |
| --- | --- | --- | --- |
| Topic | `topic_id` | Exact original question; editable brief revision | Researcher owns the original and adopts suggestions |
| Frame | `frame_id`, `frame_version` | Entity, edge, observable and condition IDs; confirmed snapshot | Suggestions editable; researcher confirms a new version |
| Source | `source_id`, `source_version` | Provider identity/DOI, reading scope, content digest, locator | Retrieval records what was actually obtained; review records exclusions |
| Native mechanism | `native_id`, `native_version` | Source IDs and exact evidence; native entity/edge IDs | Source-only extraction proposes; researcher verifies or retires |
| Discovery run | `run_id` | Frozen frame, consent, budget and provider receipts | Researcher starts/cancels; service records progress |
| Mapping draft | `draft_id`, `revision` | Native graph version, target frame, proposed correspondences | Model/researcher proposes; service checks references and evidence |
| Candidate | `candidate_id` | Run, frame and mapping revision | Judgment computes gates; researcher chooses or parks |
| Plan and decision | `plan_id`, `decision_id` | Frozen candidate/mapping, reason, controls, resources and authorization | Researcher confirms; model text cannot grant authorization |
| Negative finding | `negative_id` | Original scope, decision, counterevidence and reopening condition | Researcher records observations and justifies a branch |
| Export package | `package_id` | Scope, run, candidate or null, frame version, manifest hashes | Service snapshots the chosen historical state |

Persistent application IDs will be stable generated identifiers. Fixture IDs remain unchanged for replay, and application behavior must not branch on known fixture IDs or titles.

## Independent states

- Run lifecycle: `queued`, `running`, `completed`, `failed`, `cancelled`.
- Scientific checks: `met`, `not_met`, `unknown`, each with evidence and reasons.
- Offline contract outcomes: `needs_evidence`, `reference`, `rejected_evidence`, `invalid_mapping`, `blocked`, `saved`, `review_required`.
- Structural closure, coverage, method applicability, empirical support and execution authorization are separate fields. A closed mapping does not imply permission to execute or scientific confirmation.

The dependency path is question → confirmed frame → run → source/native mechanism → mapping → candidate → decision/plan → package. Historical navigation resolves those saved references rather than substituting the topic's newest frame. A candidate export cannot disable another candidate's export control.
