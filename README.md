# Hyper Science

A local research workbench for tracing ideas across disciplines, from a research question to evidence, mechanism mappings, validation plans, and independently verifiable research packages.

This repository reconstructs the workflow described in the **Hyper Science Student Guide EN** and **Hyper Science Development Retrospective EN**, reference `0.5.4-prototype` / `17dbc9349485d3eb9c4294e9294b40a425fb1e78`. The reference application's source archive was not supplied. This is a new implementation; visual and source-code equivalence with that application has not been established.

## Current milestone

**P0: requirements and offline contracts.** The repository contains all 12 supplied synthetic cases, the unchanged independent checker, a validated case loader, and a command-line case inspector. Discovery, a browser interface, persistence, and export are planned; they are not implemented yet. No scientific result is claimed by passing a software fixture.

Python 3.11 or newer is sufficient for the current slice. It has no third-party runtime dependencies.

```sh
python3 -m hyperscience inspect fixtures/01-baseline.json
python3 -m hyperscience inspect fixtures/11-two-exports.json --json
python3 tools/check.py --self-test
python3 -m unittest discover -s tests -v
```

The checker self-test verifies the **checker**, not the application's 12 acceptance outcomes. `examples/baseline.expected.json` is the documented expected baseline, not an application-generated result.

## Workflow being built

1. Preserve a question, review suggestions, and confirm a versioned problem frame.
2. Search and extract source mechanisms within an explicit data scope and budget.
3. Compare native roles and relationships with the target, keeping evidence gaps visible.
4. Review prior work, controls, falsifiers, and a discriminating prediction.
5. Save a decision, revisit historical and negative findings, and export a round or candidate.

The implementation plan is in [docs/development-plan.md](docs/development-plan.md); the scope and acceptance mapping are in [docs/requirements.md](docs/requirements.md). [docs/architecture.md](docs/architecture.md) assigns responsibilities across judgment, function, and asset layers. [docs/progress.md](docs/progress.md) records observed progress.

All fixture literature is synthetic classroom material. Runtime data, original attachments, credentials, and local settings stay outside Git. Future live integrations will distinguish public metadata, abstracts, authorized files, model suggestions, and observed measurements.
