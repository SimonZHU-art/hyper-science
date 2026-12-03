# Hyper Science

A local research workbench for tracing ideas across disciplines, from a research question to evidence, mechanism mappings, validation plans, and independently verifiable research packages.

This repository is migrating to the complete user-supplied **Hyper-Science-Workbench-handoff-c7bc583.zip**, received on November 28, 2026. The final tracked tree will match all 236 files under that archive's `Hyper-Science-Workbench/` root, including file contents. Its archive SHA256 is `c3c7ac278bccb490be1c111ac871f30936c388d692da2cb827ec7805403ced58`.

The earlier S01–S07 work reconstructed the student-guide workflow before the full implementation was available. Its history remains intact. The new M01–M13 sequence integrates the supplied implementation by dependency, verifies each meaningful increment, then removes the superseded tree. The revised deadline is **December 2**, within seven calendar days of the November 26 start, with at most three real commits per Los Angeles day. See [the revised migration plan](docs/development-plan.md).

**M01–M12 integrated:** 230 reference files are present unchanged. All 66 frontend files are connected to the original backend; M11 adds 18 original planning, example and change-history files. Final source parity still requires three missing files, three root-file replacements and removal of 80 legacy-only tracked paths in M13. These file counts do not express functional completeness or certify the full-product roadmap.

M12 adds the 21-file original English student handoff with twelve synthetic classroom cases. Catalog consistency, local document links, Python parsing, starter inspection and checker self-test passed. The supplied solve(case) is intentionally unimplemented; its expected error and rejection of missing results were verified. These are teaching-tool checks, not twelve application acceptance passes. The afternoon slot was missed and recovered during the evening; the final Dec 2 deadline is unchanged.

M11 verified all 36 requirement IDs against the PRD and acceptance table, plus 58 inline relative Markdown file links. The two 30-row CSV examples match the application-generated demos after newline normalization and produce the expected supporting/negative numerical outcomes with the prior frozen thresholds. They remain synthetic demonstrations with domain review pending. Of 228 structured document references in requirements.json, 61 occurrences point to four historical evidence files absent from the supplied archive; these gaps are preserved and reported, not replaced with invented evidence. Another 22 references point to PROTOTYPE.md, scheduled for M13. The storm-network demonstration also describes a developer-local saved workspace that is not included as a database in this handoff. The planning documents and historical validation claims are source material, not results newly established by this migration.

M10 installed the exact npm lockfile in a fresh isolated frontend directory with Node 24.22.3/npm 12.2.3. All 30 installed package versions/integrities matched the lockfile and all 66 frontend inputs remained byte-identical. Full npm run build (TypeScript plus Vite) passed. Normal checkout lint and explicit isolated-source lint passed. The first lint attempt found no files because the parent verification directory was ignored; explicit paths resolved that verification setup issue without source edits.

The original Python server served the production build against a fresh temporary database with no model credentials. Ten actual browser workflow groups passed: manual topic/structure creation and rejection/recovery of an invalid unit; candidate decisions; frozen linear and nonlinear numerical validations; two saved versions and browser downloads; preservation of an earlier source/result snapshot; mobile navigation and keyboard focus; English switching and reload persistence; material provenance/locator preview; manual open-problem framing; and desktop layout/console inspection. At 390 px, inspected asset/settings/material views had no document-level horizontal overflow; desktop inspection used 1280 px. These are selected workflows, not exhaustive coverage of every page or accessibility behavior.

The two browser-downloaded research packages independently reproduced their synthetic supports_model and against_model outcomes with matching input fingerprints and metrics. Both retained synthetic_demo and needs_domain_review. The preview service was stopped and its temporary database removed. Real provider discovery, external model calls, real OCR/PDF table extraction and reviewer/trial-signature workflows were not exercised in this browser run.

The unchanged production JavaScript bundle is 653.71 kB minified (193.29 kB gzip), exceeding Vite's default 500 kB chunk warning. The existing npm policy blocked the optional fsevents install script; no override was made. Production build/browser checks passed, while dev-file watching remains unassessed.

The last full backend run remains M06: 210 original application/prototype/verification cases collected, **207 passed, 3 skipped, 0 failed**. Skips cover optional real OCR (Pillow absent), PDF-grid extraction (pdfplumber absent) and Windows-only DPAPI profiles on macOS. Five actual loopback HTTP groups also passed with synthetic numerical data, independent exports and server restart persistence. The full backend suite was not repeated in M07–M11; M10 added real browser workflows and independent exports. The earlier legacy implementation's 117 tests remain separate historical evidence from M02. Real model/literature services, optional inference engines, real reviewer identity and scientific experiments have not been validated. macOS uses server environment configuration for model credentials; the original Windows-protected key-saving path is unavailable here.

To run the original workbench locally (tested with Python 3.12.6 and Node 24.22.3/npm 12.2.3):

```sh
python3 -m venv .venv-prd
.venv-prd/bin/python -m pip install -r app/requirements-lock.txt
cd web
npm ci
npm run build
cd ..
.venv-prd/bin/python -m app.server
```

Open **http://127.0.0.1:8765/**. The same server serves the original browser interface and API. Manual topic entry and the clearly labeled numerical demonstration work without a model connection; active external discovery requires configuration. Local research records stay outside Git.

To exercise the migrated foundation separately:


```sh
python3 -m venv .venv-prd
.venv-prd/bin/python -m pip install -r app/requirements-lock.txt
.venv-prd/bin/python -m pytest -q verification prototype
.venv-prd/bin/python -m prototype.cli --help
```

For example, `app.domain.draft_frame` can create a provisional question frame and `app.topic_intake.review_topic` can check whether a suggested structure is grounded in the original question. These remain reviewable proposals; keyword recognition, valid graph IDs or matching dimensions do not establish scientific support.

The original backend and browser interface are now integrated. M12–M13 add the student handoff files and perform final source cutover and fresh-archive acceptance. The following describes the earlier S07 implementation retained during migration; its folders and temporary documentation leave the final tracked tree while Git history is preserved.

## Earlier S07 implementation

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

## Earlier S07 browser workbench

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
