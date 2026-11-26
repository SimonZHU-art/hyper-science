# Development progress

## S01 · 2026-11-26 · P0 requirements and offline contracts

Implemented a validated input envelope and CLI inspector that preserve case data and accept new case IDs. Recorded the reconstruction boundary, requirements R01–R10, three-layer ownership, versioned identities, and the ten-day implementation sequence. Preserved all 12 supplied synthetic cases and the independent checker byte-for-byte. Added the daily Git commit-budget check.

Validation: seven tests passed, including a new Unicode question with unchanged whitespace, a malformed-JSON CLI failure without a traceback, and commit counting at Los Angeles midnight with duplicate Git refs. The independent checker's self-test passed for all 12 cases. These results validate the P0 infrastructure; no application-generated acceptance result or browser workbench exists yet.

Next: S02, evidence and unit grounding, plus the smallest real baseline mapping path for cases 01, 02, 03 and 07. The expected baseline file is an explicitly labeled contract example, not computed evidence.
