# Hyper Science

A local research workbench for tracing ideas across disciplines, from a research question to evidence, mechanism mappings, validation plans, and independently verifiable research packages.

This repository reconstructs the workflow described in the **Hyper Science Student Guide EN** and **Hyper Science Development Retrospective EN**, reference `0.5.4-prototype` / `17dbc9349485d3eb9c4294e9294b40a425fb1e78`. The reference application's source archive was not supplied. This is a new implementation; visual and source-code equivalence with that application has not been established.

## Current milestone

**P1, evidence and versioned records.** The command line can ground explicitly stated units in the original question, locate quotes in designated abstracts, preserve metadata-only references, and check graph endpoint IDs. Local SQLite records now preserve topics, editable frame drafts, immutable confirmed frames and pinned source versions across restarts. Four application-generated cases (01, 02, 03 and 07) pass the unchanged supplied checker. All 12 supplied cases are preserved, but complete application coverage is still in progress. API routes, discovery, a browser interface and export remain planned. No scientific result is claimed by passing a software fixture.

Python 3.11 or newer is sufficient for the current slice. It has no third-party runtime dependencies.

```sh
python3 -m hyperscience inspect fixtures/01-baseline.json
python3 -m hyperscience solve fixtures/01-baseline.json --output outputs/01-baseline.json
python3 tools/check.py outputs --case 01-baseline
python3 -m unittest discover -s tests -v
```

Omit `--output` to print the computed JSON. The baseline stays `needs_evidence`: locating a quote and connecting graph IDs cannot establish that its mechanism transfers successfully to the target problem. See [docs/evidence-checks.md](docs/evidence-checks.md) for the implemented checks and their limits.

`python3 tools/check.py --self-test` verifies the **checker**, not the application's 12 acceptance outcomes. `examples/baseline.expected.json` is the documented expected baseline, not an application-generated result. Actual CLI results go to the ignored `outputs/` directory.

To start a saved topic, run `python3 -m hyperscience topic-create fixtures/01-baseline.json`. This imports an **unconfirmed draft** into `data/hyperscience.sqlite3`. Review it before explicitly confirming it. [docs/persistence.md](docs/persistence.md) explains editing, confirming and reopening exact historical versions. Local databases are excluded from Git and source archives.

## Workflow being built

1. Preserve a question, review suggestions, and confirm a versioned problem frame.
2. Search and extract source mechanisms within an explicit data scope and budget.
3. Compare native roles and relationships with the target, keeping evidence gaps visible.
4. Review prior work, controls, falsifiers, and a discriminating prediction.
5. Save a decision, revisit historical and negative findings, and export a round or candidate.

The implementation plan is in [docs/development-plan.md](docs/development-plan.md); the scope and acceptance mapping are in [docs/requirements.md](docs/requirements.md). [docs/architecture.md](docs/architecture.md) assigns responsibilities across judgment, function, and asset layers. [docs/progress.md](docs/progress.md) records observed progress.

All fixture literature is synthetic classroom material. Runtime data, original attachments, credentials, and local settings stay outside Git. Future live integrations will distinguish public metadata, abstracts, authorized files, model suggestions, and observed measurements.
