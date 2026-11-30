# Hyper Science

A local research workbench for tracing ideas across disciplines, from a research question to evidence, mechanism mappings, validation plans, and independently verifiable research packages.

This repository is migrating to the complete user-supplied **Hyper-Science-Workbench-handoff-c7bc583.zip**, received on November 28, 2026. The final tracked tree will match all 236 files under that archive's `Hyper-Science-Workbench/` root, including file contents. Its archive SHA256 is `c3c7ac278bccb490be1c111ac871f30936c388d692da2cb827ec7805403ced58`.

The earlier S01–S07 work reconstructed the student-guide workflow before the full implementation was available. Its history remains intact. The new M01–M13 sequence integrates the supplied implementation by dependency, verifies each meaningful increment, then removes the superseded tree. The revised deadline is **December 2**, within seven calendar days of the November 26 start, with at most three real commits per Los Angeles day. See [the revised migration plan](docs/development-plan.md).

**M01–M06 integrated:** 125 reference files are present unchanged, including the complete original backend, loopback server entry point and all 36 original application test modules. The research workflow now has its supplied study, authority, signed observation, negative-finding and export acceptance cases available. M06 adds the remaining 29 files without editing the original implementation or tests.

The full original application/prototype/verification run collected 210 cases: **207 passed, 3 skipped, 0 failed**. The skips are the optional real OCR test (Pillow absent), optional PDF-grid extraction test (pdfplumber absent) and Windows-only DPAPI profile test on macOS. These are actual local results, not inherited reference counts. Source/target evidence, version-bound reviews and grants, generated-key signatures, synthetic trial observations, budget/continuation, negative findings and independent exports were exercised. The original application tests used temporary SQLite, simulated retrieval/model replies and isolated credential configuration; the parent test process recorded zero network connection attempts.

Five additional checks started the actual `python -m app.server` over loopback HTTP: session/CSRF/origin boundaries, synthetic linear and nonlinear numerical workflows with idempotent retries and independent export reproduction, stale-plan/cross-project rejection with preserved assets, and persistence across an actual server restart. The two synthetic datasets produced `supports_model` and `against_model`, both retaining `needs_domain_review`. The test server was stopped afterward. The original browser is not built yet and its root route returned the expected 503. Optional OCR/PDF-table engines, embedding inference, live providers and real scientific experiments remain unverified. Generated test signatures prove only that the software checks a signature for the frozen fixture, not a real reviewer's identity or scientific approval. On macOS, model credentials use server environment configuration; the supplied Windows-protected workspace key-saving path is unavailable.

Earlier milestone records remain in the progress log. M05's 68 selected original tests are included in this full run; the M01 foundation tests are also rerun here. The separate legacy implementation's 117 tests were last run in M02 and are not part of the 207 passed count.

To exercise the migrated foundation in an isolated environment:

```sh
python3 -m venv .venv-prd
.venv-prd/bin/python -m pip install -r app/requirements-lock.txt
.venv-prd/bin/python -m pytest -q verification prototype
.venv-prd/bin/python -m prototype.cli --help
```

For example, `app.domain.draft_frame` can create a provisional question frame and `app.topic_intake.review_topic` can check whether a suggested structure is grounded in the original question. These remain reviewable proposals; keyword recognition, valid graph IDs or matching dimensions do not establish scientific support.

The full reference backend, browser interface and final source parity are pending later migration slices. The following describes the still-available S07 workbench during this transition; the supplied root README and entry points replace it at final cutover.

## Current milestone

**P2 offline services: native mechanisms and durable discovery batches, with the P1 browser workbench available.** The bilingual React interface preserves a question, edits objects/outcomes/conditions, confirms versions and reopens historical frames with their original sources. The CLI/API compile source-only manual annotations into versioned mechanisms, support review/retirement and compare small role-graph signatures. Discovery runs now freeze a frame, consent, budget and local catalog, advance one query batch at a time, retain receipts and allow cancellation. Explicitly labelled offline provider-response replay exercises rate-limit fallback; it does not contact public providers. Mechanism and discovery operations are not yet exposed in the browser. Six application-generated cases (01, 02, 03, 04, 07 and 08) pass the unchanged supplied checker. Mapping/validation workspaces, live adapters and export remain planned. No scientific result is claimed by passing a software fixture or confirming a mechanism interpretation.

Use Python 3.11 or newer; this slice was validated on Python 3.12.6 on macOS. The CLI core still uses the standard library. The API uses the exact package versions in `requirements.txt`; `requirements-dev.txt` adds the supported HTTP test client. Initial installation needs network access; the implemented research operations run locally without literature or model services.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m hyperscience inspect fixtures/01-baseline.json
.venv/bin/python -m hyperscience solve fixtures/01-baseline.json --output outputs/01-baseline.json
.venv/bin/python tools/check.py outputs --case 01-baseline
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m hyperscience serve
```

Omit `--output` to print the computed JSON. The baseline stays `needs_evidence`: locating a quote and connecting graph IDs cannot establish that its mechanism transfers successfully to the target problem. See [docs/evidence-checks.md](docs/evidence-checks.md) for the implemented checks and their limits.

`python3 tools/check.py --self-test` verifies the **checker**, not the application's 12 acceptance outcomes. `examples/baseline.expected.json` is the documented expected baseline, not an application-generated result. Actual CLI results go to the ignored `outputs/` directory.

To start a saved topic, run `python3 -m hyperscience topic-create fixtures/01-baseline.json`. This imports an **unconfirmed draft** into `data/hyperscience.sqlite3`. Review it before explicitly confirming it. [docs/persistence.md](docs/persistence.md) explains editing, confirming and reopening exact historical versions. Local databases are excluded from Git and source archives.

The HTTP service listens on `127.0.0.1:8820` by default. [docs/api.md](docs/api.md) lists routes, request examples and error meanings. `/api/health` is a liveness endpoint and `/api/openapi.json` is the machine-readable contract. The service is not deployed to an external host.

[docs/mechanisms.md](docs/mechanisms.md) explains the offline source-only extraction, verification, versioning and retirement commands. The mechanism library keeps the source interpretation separate from a later comparison with a confirmed target frame. Schema 1 databases upgrade transactionally to schema 2 without replacing saved research history. Same-field records remain references; matching graph signatures prompt review and never automatically merge claims.

[docs/discovery.md](docs/discovery.md) explains creating, advancing, cancelling and reopening a discovery run. Schema 2 then upgrades to schema 3 for immutable run scope, event history and batch receipts. Runs are driven by explicit CLI/API advance requests, with no hidden background worker. Deep evaluations, priority comparisons and model calls remain unimplemented and their usage stays zero.

## Browser workbench

Install a supported Node runtime (the tested version is **24.22.3**) and npm **12.2.3**. In addition to the Python setup above, build the pinned frontend once:

```sh
cd frontend
npm ci
npm run build
cd ..
.venv/bin/python -m hyperscience serve
```

Open **http://127.0.0.1:8820/**. Build before starting or restart the server after the first build. The same local server serves the UI and API; no separate hosting account is needed. Choose Chinese or English, create a topic or load the clearly marked synthetic example, review its frame, then explicitly confirm it. Interface translation leaves the original research text untouched. [docs/workbench.md](docs/workbench.md) describes the workflow, development mode and verification limits.

## Workflow being built

1. Preserve a question, review suggestions, and confirm a versioned problem frame.
2. Search and extract source mechanisms within an explicit data scope and budget.
3. Compare native roles and relationships with the target, keeping evidence gaps visible.
4. Review prior work, controls, falsifiers, and a discriminating prediction.
5. Save a decision, revisit historical and negative findings, and export a round or candidate.

The implementation plan is in [docs/development-plan.md](docs/development-plan.md); the scope and acceptance mapping are in [docs/requirements.md](docs/requirements.md). [docs/architecture.md](docs/architecture.md) assigns responsibilities across judgment, function, and asset layers. [docs/progress.md](docs/progress.md) records observed progress.

All fixture literature is synthetic classroom material. Runtime data, original attachments, credentials, and local settings stay outside Git. Future live integrations will distinguish public metadata, abstracts, authorized files, model suggestions, and observed measurements.
