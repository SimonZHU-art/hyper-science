# Development progress

## S01 · 2026-11-26 · P0 requirements and offline contracts

Implemented a validated input envelope and CLI inspector that preserve case data and accept new case IDs. Recorded the reconstruction boundary, requirements R01–R10, three-layer ownership, versioned identities, and the ten-day implementation sequence. Preserved all 12 supplied synthetic cases and the independent checker byte-for-byte. Added the daily Git commit-budget check.

Validation: seven tests passed, including a new Unicode question with unchanged whitespace, a malformed-JSON CLI failure without a traceback, and commit counting at Los Angeles midnight with duplicate Git refs. The independent checker's self-test passed for all 12 cases. These results validate the P0 infrastructure; no application-generated acceptance result or browser workbench exists yet.

Next: S02, evidence and unit grounding, plus the smallest real baseline mapping path for cases 01, 02, 03 and 07. The expected baseline file is an explicitly labeled contract example, not computed evidence.

## S02 · 2026-11-26 · P1 offline evidence and baseline mapping

Added a real `solve` CLI and pure judgment functions. Units are grounded in exact question spans rather than guessed from the frame. A source quote must occur in the designated abstract, with a content digest and character offsets for replay. Metadata-only records remain references, excluded sources and unlocated quotes are rejected, and mapping checks expose missing IDs/endpoints. Known prerequisite conflicts block a proposal; structural closure still leaves method and empirical support unknown, with automatic execution disabled.

Validation: 25 tests passed, including renamed IDs, unchanged inputs, Unicode quote offsets, conflicting or missing units, wrong-source/locator citations, metadata scope, missing endpoints and CLI errors. The CLI produced actual results for cases 01, 02, 03 and 07; all four passed the supplied independent checker. All 13 supplied fixture/acceptance JSON files and the checker remain byte-for-byte unchanged. This is four verified application cases, not a claim that all 12 pass.

Boundaries: current unit recognition handles a small vocabulary in explicit `observable label (unit)` phrases. Quote location is not semantic entailment. Role/direction compatibility, dimensional analysis, extra-slot repair, retrieval, persistence, UI and later workflow sections remain unfinished. Same-field references and minimal prerequisite checks are conservative guards already present; they do not complete the later mechanism/discovery and scientific-scope slices.

Schedule: the Nov 26 morning 12:15 target was missed. The recorded trigger was 10:24 PST, while work was first observed at 15:59 PST; the reason for that gap is not established. This slice is the afternoon recovery. Next is S03 at the evening session: SQLite topics and immutable confirmed frame versions, with save/reopen checks. The Dec 5 target, Dec 9 cutoff and three-commit daily cap remain unchanged.

## S03 · 2026-11-27 · P1 local records and confirmed versions

Added a SQLite store and CLI commands to create/list/read topics, save drafts, explicitly confirm frames and save/read source versions. Original question text is preserved. Draft revision checks prevent a stale editor from replacing newer work. Confirmation freezes the frame, its brief and exact current source-version references in one transaction; new drafts and sources do not rewrite earlier confirmations. Units in confirmed frames use the existing question-grounding checks while preserving the editable proposal separately. Stable generated IDs coexist with the original source IDs.

Validation: all 40 tests passed, including CLI calls in separate processes, two historical frames, source updates, stale-edit rejection, duplicate-confirmation handling, database immutability guards and rollback after an injected write failure. Replaying the first saved frame still produces `needs_evidence` after a second frame records a conflicting prerequisite and produces `blocked`. The four S02 contract cases remain covered; all 14 supplied fixture/checker files remain unchanged. These are software checks with synthetic classroom inputs, not observed research outcomes.

Boundaries: this is a local CLI/store, with no browser/API yet. Reviewer labels are self-reported audit text, not authentication or experiment authorization. Source identity is currently scoped to a topic; cross-topic publication grouping, discovery runs, candidate history, full text and export remain later slices. Historical frame/source storage does not complete the later candidate/negative-finding workflows.

Schedule: S03 was due Nov 26 at 20:15; no S03 commit existed when execution resumed Nov 27 at 02:16. This is a late recovery and counts toward Nov 27. A repeated 02:16 local trigger was observed despite the saved Los Angeles timezone. The existing schedule has been updated to equivalent explicit UTC times; nominal conversion is verified, actual future trigger timing is pending. Next are S04 in the Nov 27 morning slot and S05 in the evening slot, within the remaining two daily commits. No required acceptance scope or final deadline has been removed.

## S04 · 2026-11-27 · P1 local HTTP interface

Added FastAPI routes, typed request/response schemas, a service layer and a loopback-only CLI server. Clients can create/import/list topics, update drafts, confirm frames, read exact frame/source versions, and evaluate offline inputs or a saved frame. Saved-frame evaluation takes its question, conditions and sources from the selected snapshot, rejecting client replacements. Strict command bodies reject unknown fields and coercions such as a Boolean or string revision number. Explicit 404/409/422/503 responses distinguish missing records, stale edits, invalid requests and unavailable storage from scientific outcomes returned in a successful response. Each service call owns its SQLite connection in one worker thread.

Validation: 53 tests passed with the pinned API/test dependencies. Tests include simultaneous competing edits, malformed JSON, input preservation, historical source updates, immutable-frame evaluation and an injected storage failure. A real Uvicorn process on localhost also handled topic import, two confirmations, old-frame reads, distinct historical evaluation outcomes and a stale-revision 409. Four results generated over real HTTP passed the unchanged independent checker (01, 02, 03 and 07). `pip check` reported no broken requirements. The test client uses HTTPX2 as supported by the installed Starlette version. Supplied fixtures and checker remain unchanged.

Boundaries: the service is local and offline, with no browser workbench, account authentication, live provider/model integration, discovery jobs or export. OpenAPI JSON documents the protocol; it is not the research interface. The current exact dependency pins were exercised on macOS with Python 3.12.6; other operating systems/interpreters have not been verified in this slice.

Schedule: the morning trigger was recorded at 10:33 PST and work was first observed at 11:03. A later clock check showed 19:51, so the 12:15 target was missed; the execution gap is unexplained. S05 remains incomplete and has priority next. The recovery allocation permits S05 then S06 in the Nov 28 morning session if both can be verified within the daily cap, with S07 in the evening. No acceptance requirement is removed or reported as complete merely to fit the dates.
