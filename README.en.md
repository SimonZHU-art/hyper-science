# Hyper Science

[中文 README](README.md)

**Hyper Science is a local research workbench that turns questions into testable cross-domain hypotheses.** It starts from a structured problem, searches for mechanisms in other disciplines, and records sources, role mappings, conditions and objections. It produces proposed experiments and an auditable research package.

**Current version** `0.5.4-prototype` · **Live English case** Study seat reservation queues at a public library

This milestone covers R01–R10. The [engineering acceptance record](changes/implementation-r01-r10.md) links each requirement to its workflow and regression tests. Professional user trials follow delivery of the prototype.

## Student handoff

The [student reproduction guide](docs/student-handoff/Hyper-Science-Student-Guide-EN/README.md) includes starter code, a checker and 12 offline cases.

## Install and configure

On Windows, have Python 3.11 or `uv`, plus Node.js and npm. Run the following from the repository root:

```powershell
.\Start-HyperScience.ps1 -Setup
```

Open the [local workbench](http://127.0.0.1:8765/). For later launches, run `.\Start-HyperScience.ps1`. After changing the frontend, rebuild it with `npm run build --prefix web`.

If the default port is in use, run `.\Start-HyperScience.ps1 -Port 8791`. Add `-Embeddings` to install the pinned, checksum-verified multilingual model, a download of about 135 MB. It searches local evidence and mechanism cards without sending the searched material outside the workspace.

Open **Settings** in the sidebar:

- **Model connections.** Enter the API base URL, model ID and key. Test and save the connection, then select it under **Active model**. Save multiple connections and switch between them. Templates cover DeepSeek, Kimi, Qwen via Alibaba Cloud Model Studio, and local Ollama. Compatible chat completion endpoints can also be entered manually. The connection test sends a fixed short message.
- **Interface language.** Switch instantly between Simplified Chinese and English. The browser remembers your choice. Research records display their original text.
- **Default exploration budget.** Set caps for searches, model calls, evaluated directions and format repairs. You can adjust these for an individual run before starting it.

### Linux

With Python 3.11, uv, Node.js and npm installed, run these commands from the project root.

```bash
uv venv --python 3.11 .venv-prd
uv pip install --python .venv-prd/bin/python -r app/requirements-lock.txt
npm ci --prefix web
npm run build --prefix web
.venv-prd/bin/python -m app.server
```

Open the [local workbench](http://127.0.0.1:8765/). Model features read `HYPER_SCIENCE_MODEL_BASE_URL`, `HYPER_SCIENCE_MODEL`, `HYPER_SCIENCE_MODEL_API_KEY` from the server environment. You can create a research topic by hand before configuring a model.

## Workflow

Try this question:

> At a public library with a fixed number of study seats, how does pooling reservations in one shared queue versus retaining separate queues by room affect the 95th-percentile wait time (minutes) and the fraction of requests left unserved when demand spikes are synchronized versus staggered?

1. **Enter a research question.** In a new topic, enter just the question and select **Suggest a brief and frame**. You can also expand **Fill in the research brief manually**.
2. **Adopt and confirm the frame.** The app checks each draft independently for traceability and structural completeness. Select either suggestion on its own or choose **Use both and continue**. Review and edit the entities, relationships, observables and open questions, then confirm the frame.
3. **Start active discovery.** Open **Transfer candidates**, review the **Exploration budget**, confirm the data scope, and select **Start discovery**. If the topic already has a run, select **New exploration** first.
4. **Compare candidates.** Read the original problem, source mechanism, paper and role mappings. Review previous work, objections and evidence gaps. For cross-type mappings, look for a specific transformation, conditions and an observation that could refute the hypothesis.
5. **Review the proposed experiment.** Record your decision and choose **Select for exploration and view experiment**. Check the testable prediction, baseline, metrics and falsification criteria.
   For a past run, open the validation workbench from a candidate to view its read-only experiment under the original problem structure.
6. **Save and export.** Choose **Save candidate package** in the validation workbench, then export it from **Research assets**. Return to the candidate list to save and export additional candidates separately. Choose **Save full run package** in **Transfer candidates** to keep the whole run. Each package contains the frozen topic, sources, searches, mappings, decisions and an offline checker.

## Live discovery results

The library queue run retained 120 source records and 9 source mechanisms across computer science, engineering, mathematics, and physics and astronomy. It evaluated 8 directions and retained 6 candidate proposals. All 8 compiled drafts had resolvable references, and 6 filled all mapping slots.

The demo used the English interface and requested English research text in its model prompts. One candidate package was exported from the workbench and passed its offline checker. The proposed library experiment remains open.

## Interpret the results

A separate case on emergency deliveries after heavy rain closes roads retrieved 94 public source records and evaluated 12 directions. Eight retained drafts had complete references, and seven filled every entity and relation mapping. **Reference checks verify identifiers and endpoints. Scientific correspondence requires further evidence and testing.**

Discovery uses public abstracts or bibliographic metadata. With the consent shown in the interface, the app sends topic information to the selected model and search terms to public indexes. Uploaded files stay local. Providers may charge for calls. A run's budget caps calls and searches.

The existing linear transport validator fits and checks a model on held-out `drive,flow` CSV data. General crossover proposals open as proposed experiments in the validation workspace.

## Development and verification

The frontend uses React, TypeScript and Vite. The local service uses FastAPI, Pydantic and SQLite. NetworkX supports mapping and graph checks, and exports use RO-Crate. On Windows, model keys are encrypted with the current user's DPAPI.

```powershell
npm ci --prefix web
npm run build --prefix web
npm run lint --prefix web
.\.venv-prd\Scripts\python.exe -m pytest -q tests prototype verification
```

The R01–R10 milestone passed 210 automated tests in the [engineering acceptance run](changes/implementation-r01-r10.md). A clean source ZIP install with base dependencies passed 208 tests and skipped two that require optional OCR and table extraction components.
