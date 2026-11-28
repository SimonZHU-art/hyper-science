# Browser workbench

S05 connects the existing local API and SQLite records to a React/TypeScript interface. It is a question and frame review workspace, not yet a literature discovery or experiment execution tool.

## Use

Build `frontend/` with `npm ci` and `npm run build`, then start `python -m hyperscience serve` from the repository with the API dependencies installed. Open `http://127.0.0.1:8820/`. The CLI server stays on loopback. It serves `frontend/dist` if that directory has an index file when the app is created. Python API-only use still works without a frontend build.

1. Create a topic with its exact original question and research field. Comparison and constraints are optional. The saved question is immutable; use a new topic for a different question.
2. Add named objects and choose their roles. Choosing an outcome adds an observable. Removing an object removes its draft observable and any connected draft relationships. Add relevant conditions; use `unknown` until they have been checked.
3. Save the draft before confirming. Confirmation requires at least one object and outcome. Proposed units are checked against the original question; unsupported or conflicting units remain unknown in the confirmed version, with the check visible. The current small unit vocabulary is documented in `evidence-checks.md`.
4. Confirm explicitly. The selected review signature is recorded, and current source versions are pinned. This records a review, not scientific proof or authorization to conduct an experiment.
5. Select an earlier confirmed version to inspect its read-only frame and sources. Return to the current draft to continue editing. Refresh restores the selected topic in its current draft; all confirmed versions remain in the selector.
6. Exclude or restore a current source. This creates a source version without changing old frames. If a draft was already confirmed, use **Save new revision** before confirming with updated sources. Trying to confirm the old revision returns a visible conflict.

The example button retrieves the unchanged synthetic baseline input through `GET /api/examples/baseline` and imports it as an unconfirmed topic. This route supplies sample input only. Evaluators do not use it or expected answers. Example literature is labeled synthetic and retains `abstract_only` or `metadata_only` scope. New topic source editing/discovery is not part of this slice.

## Settings and recoverability

Chinese/English interface language, review signature and the selected topic ID are browser-local preferences. Language switching never rewrites the question, labels, source text or saved conditions. The signature is user-provided record text, not authentication. Browser preferences are best effort when local storage is disabled; the current session remains usable. Research records themselves live in SQLite, not browser storage.

During a request, controls that could duplicate a write are disabled and a synchronous in-flight guard rejects repeated actions. Unsaved frame/intake changes prevent switching topics or history. A pending condition must be added or cleared before saving. An explicit discard/reload control is available; request errors preserve the editor. Stale revisions return a conflict rather than overwriting newer data. No request timeout silently retries a write.

## Development and verification

For hot reload, run the API on port 8820 and run `npm run dev` in `frontend/`; open the Vite URL on port 5173. The development server binds `127.0.0.1` and proxies `/api` to the local API. Production uses one origin and does not require permissive CORS. The lockfile includes transitive versions and integrity hashes; installation needs network access, while built UI operation has no remote fonts or assets.

Observed checks on macOS, Python 3.12.6 and official Node 24.22.3: 56 Python tests; strict TypeScript check and Vite production build; real browser topic creation with a new multiline Unicode question, object/outcome and condition editing, separate save/confirm, three baseline versions, historical unit/source/condition reads, a source-change conflict and recovery, bilingual navigation, refresh persistence, and desktop/390px mobile visual inspection. Test records use a separate ignored database. No warning/error entries were returned by the browser console check. This is focused workflow verification, not an all-browser accessibility audit or completed 12-case acceptance run.

The app-bundled Node executable on this machine could not load Vite's native binding because of library signing restrictions. A checksum-verified official Node distribution completed the build; no OS security setting was changed. npm reported zero known dependency vulnerabilities at installation. Its default policy skipped the optional `fsevents` install script; the tested build does not depend on that script.

API tests also verify that an empty draft can be saved but not confirmed, the synthetic input endpoint does not create records, and static assets do not shadow API validation or missing-route errors. At S05, cases 01, 02, 03 and 07 were the four verified application acceptance cases; subsequent backend coverage is tracked in [progress.md](progress.md).
