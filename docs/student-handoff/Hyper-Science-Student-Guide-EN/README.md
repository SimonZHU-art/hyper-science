# Hyper Science student reproduction guide

Reference version `0.5.4-prototype` · Commit `17dbc9349485d3eb9c4294e9294b40a425fb1e78`

Build a local workbench that explains why it found a cross-domain candidate. Start with a single research question about emergency deliveries after road closures. Carry it through framing, active discovery, comparison, validation planning and export. A second person should be able to trace a candidate back to its source, frame version and recorded decision.

## Start here

1. Read the [project brief](01-project-brief.md). Write the target question, inputs and observable acceptance criteria in your own words.
2. From this guide's root, run these commands with Python 3.11 or later. They require only the standard library and work offline.

   ```powershell
   python starter/solve.py --inspect fixtures/01-baseline.json
   python tools/check.py --self-test
   ```

   Look for case ID `01-baseline` and a passing checker self-test. Build the first slice using the [milestones](02-milestones-and-acceptance.md). You can implement `solve(case)` in the starter or have your own application write the result.
3. Use the [output contract](05-output-contract.md) to produce the first result. The checker reports missing fields or mismatches.

   ```powershell
   python starter/solve.py --case fixtures/01-baseline.json --output outputs/01-baseline.json
   python tools/check.py outputs --case 01-baseline
   ```

The body of `solve(case)` is your assignment. After the offline workflow passes, you can run discovery with public literature and your own model connection.

## Materials in this guide

| Material | Purpose |
| --- | --- |
| [Project brief](01-project-brief.md) | User workflow, layer responsibilities and deliverables |
| [Milestones and acceptance](02-milestones-and-acceptance.md) | Seven milestones covering R01–R10, with positive and failing examples |
| [Working with a coding agent](03-working-with-a-coding-agent.md) | Prompts for implementation, diagnosis and release |
| [Submission and defense template](04-submission-and-defense.md) | Report form, demo order and scoring criteria |
| [Output contract](05-output-contract.md) | Input, output and executable checks |
| `fixtures/` | 12 synthetic classroom cases for missing evidence, fallback, historical navigation and export |
| `starter/solve.py` and `tools/check.py` | Command-line starter and independent result checker |

## Run the reference implementation

Extract the separate source ZIP into a regular folder and open `Hyper-Science-0.5.4-17dbc93`. On Windows use Python 3.11 or `uv` to create that environment. Use Node.js 22.12 or later and npm. Choose a free local port. This example uses 8820.

```powershell
.\Start-HyperScience.ps1 -Setup -Port 8820
```

Open [the local workbench](http://127.0.0.1:8820/). First-time dependency installation requires internet access. Choose **English** under **Settings → Interface language**. You can frame a topic manually without a model. For live discovery, connect your own supported model under **Settings**, review the data scope and budget, then start a run.

| Feature | Source entry point |
| --- | --- |
| Startup and front end | `Start-HyperScience.ps1`, `app/main.py`, `web/` |
| Topic intake and framing | `app/topic_intake.py`, `app/frame_structure.py` |
| Retrieval, mapping and recovery | `app/crossover/exploration.py`, `recall.py`, `mapping.py` |
| Scope, study plan and selection | `app/crossover/boundaries.py`, `study_workspace.py`, `selection.py` |
| Export and offline verification | `app/exporting.py`, `app/crossover/recheck_template.py` |

The reference implementation's R01–R10 notes live in `changes/implementation-r01-r10.md`. The classroom fixtures here are synthetic. The separate English screenshot walkthrough uses a new topic and a live discovery run.
