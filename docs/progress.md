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
