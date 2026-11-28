# Native mechanism records

S06 adds a source-only manual extraction path, immutable mechanism versions and source-faithfulness review. It is available through the CLI and local API. The browser mechanism library is a later slice; no live search or model extraction has been claimed.

## Keep the source and target separate

Extraction receives one saved source version and a researcher's annotations. Its context is an allowlist of source identity, title, field, reading scope, available abstract, exclusion and provenance digest. It does not receive the topic question, target entities, target conditions or a desired mapping. The HTTP annotation envelope rejects extra target fields at every level. Changing a topic frame cannot change the extraction context for an unchanged source version.

`examples/native-reserve.annotation.json` is a **synthetic manual annotation**, not model output. It identifies the original problem, native entities/roles, directed edges and prerequisites from the supplied maintenance abstract. The original-problem phrase and entity names must occur verbatim in the selected source excerpt. Every edge quote must contain both endpoint phrases; each prerequisite has its own source quote. The server records source version, exact quote, Unicode character offsets (end-exclusive) and text digest. A UI using UTF-16 indexes must account for this code-point convention when highlighting.

These checks establish location and graph closure. They cannot determine whether an interpretation is complete, whether a cited sentence supports causality, or whether a mechanism transfers. The role, effect direction and prerequisite keys are explicit human interpretations. Unrecorded conditions are not filled from the target or a fixture. Missing source conditions can still be a human annotation error; review must check completeness as well as wording.

Only readable, included abstracts support this extraction path. Metadata-only records remain references even if an unused abstract field happens to be present. Excluded sources, unavailable locators, absent phrases, unresolved edge endpoints and duplicate prerequisite keys are rejected. This slice bounds small graphs to eight entities, sixteen relations, sixteen conditions and a 12,000-character excerpt. It does not process full text or automatically parse arbitrary prose.

## Version and review lifecycle

Every mechanism has a stable generated `native_id` and belongs to one source identity within one topic. Creation produces version 1 in `proposed` state. Explicit verification appends a `verified` version with actor and note. Its scope is **source faithfulness**, not empirical validity or execution authorization. Retiring appends a `retired` version; it does not delete earlier evidence. A deliberate revision, including reopening a retired record, creates a new proposed version and requires review again.

Updates require `expected_version`. Two competing reviews cannot both replace the same current version. Source updates do not rewrite any mechanism. Verification against an outdated source returns a conflict; a researcher must select the current source version and re-extract. A record can be read historically without adopting it into current work. Identity/source ownership and append-only history are enforced with foreign keys and database triggers.

SQLite schema 1 upgrades transactionally to schema 2. Existing topics, drafts, frames and source references are retained. The migration rechecks its version after acquiring the lock, tolerates another connection having completed the same upgrade, and rolls back partial DDL and its version marker on failure. Unknown schema versions or missing required research tables are refused. Keep normal backups of research data before updating a deployed copy.

## Compare structures without merging claims

The signature stores keyword terms, a canonical directed role graph and its declared prerequisite scope. Canonicalization considers permutations only within role groups, so changing IDs, node order or labels cannot change the role-graph signature. Roles, topology, edge direction and edge multiplicity do matter. The scope signature also includes normalized prerequisite keys and their states. The eight-node bound caps exhaustive canonicalization at 8! permutations. Signature algorithm versions must agree before their digests are compared.

`examples/mechanism-pairs.json` contains three explicitly synthetic records:

| Pair | What is shared | What differs | Supported conclusion |
| --- | --- | --- | --- |
| Buffering A / Buffering B | Source title | A reduces waiting; B increases holding cost | A shared name is insufficient to identify a mechanism |
| Buffering A / Edge caching | Resource → outcome, inhibiting direction | Words, field and prerequisites | The declared role graph matches; applicability still needs review |

Comparison returns both source references and `review_required`, even for identical signatures. It never merges records or claims scientific equivalence. Distinct source records do not establish independent publications; publication identity/deduplication remains later work. Condition-key similarity is not a semantic proof, and a missing condition cannot be repaired by a matching graph.

## Screening against a confirmed frame

Extraction does not read a target. A separate screening operation compares saved mechanisms with a requested confirmed frame in one database snapshot. It does not rank them or create a discovery run.

- Retired mechanisms, currently excluded/updated sources, and source versions not pinned to that frame are unavailable for current comparison.
- Matching normalized field labels remain references. Field comparison handles whitespace, Unicode normalization and case, not a discipline ontology. A different field label does not establish a truly independent discipline.
- Unverified interpretations require review. Verified interpretations with a known conflicting prerequisite are blocked. Other cross-label comparisons still need evidence; method and empirical support are not established.

Historical mechanism reads are immutable. Screening is explicitly a **current-library operation** and may reflect subsequent retirement or source exclusion. Frozen discovery/decision replay is separate later work; do not mistake a current screen for an old run snapshot.

## CLI walkthrough

The CLI requires only Python's standard library. Create/import a topic and copy its generated topic ID and the source ID whose `external_id` is `S-ERG`. Replace the uppercase ID placeholders below with those returned values.

```sh
python3 -m hyperscience topic-create fixtures/01-baseline.json
python3 -m hyperscience mechanism-context TOPIC_ID SOURCE_ID --source-version 1
python3 -m hyperscience mechanism-extract TOPIC_ID SOURCE_ID examples/native-reserve.annotation.json --source-version 1 --actor local-researcher
python3 -m hyperscience mechanism-review TOPIC_ID NATIVE_ID --expected-version 1 --action verify --actor local-researcher --note 'Checked the source interpretation and prerequisites.'
python3 -m hyperscience mechanism-show TOPIC_ID NATIVE_ID --version 1
python3 -m hyperscience mechanism-list TOPIC_ID
```

All commands accept `--db`. `mechanism-revise` takes an annotation file, source version, expected current version, actor and reason. `mechanism-review --action retire` preserves the old versions. `mechanism-compare` takes two IDs and explicit `--left-version` / `--right-version`. After confirming a frame, `mechanism-screen TOPIC_ID --frame-version 1` checks its current library without ranking.

## Observed verification

88 tests cover source-only context, exact/Unicode anchors, malformed annotations, size bounds, ID/order invariance, distinct graph topology, same-name/different-name examples, review/retirement/history, source updates/exclusion, ownership, stale and concurrent writes, schema upgrade/rollback and HTTP command validation. CLI lifecycle tests run in separate Python processes with site packages disabled. A real temporary Uvicorn server also handled extraction, verification, stale-review rejection, same-field references, exclusion, historical reads, retirement and both signature comparisons. It was stopped after the checks.

Five application-generated outputs (01, 02, 03, **04**, 07) pass the unchanged supplied checker through domain and HTTP paths. Case 04 now has explicit application coverage; its conservative same-field guard existed earlier and has been shared with the mechanism library. This is not the complete P2 discovery milestone: budgets, jobs, provider receipts and the injected-429/fallback case 08 are S07 work. Browser mechanism management and model-assisted extraction remain later slices.
