# Development plan

Start: **2026-11-26**. Target completion: **2026-12-05**, ten calendar days. Absolute cutoff: **2026-12-09**, fourteen calendar days inclusive. Dates and daily commit counts use **America/Los_Angeles**.

The user requested real incremental development and direct pushes to the public repository `SimonZHU-art/hyper-science`, with an explanation after every commit. Development sessions are scheduled twice daily, at 10:15 and 18:15. A commit happens when its coherent change and checks are ready, so actual commit times and intervals vary with the work. The setup commit is an additional first-day commit. There is a hard maximum of three project commits per calendar day.

Each morning session targets a push and report by **12:15**; each evening session targets **20:15**, in America/Los_Angeles. Record missed targets and recovery actions. S02 missed its Nov 26 morning target and was committed at 16:10. S03 missed its Nov 26 evening target and was recovered Nov 27 at 02:27. S04 began Nov 27 at 11:03 after a recorded 10:33 trigger; a later clock check observed 19:51, after its 12:15 target. The intervening execution gap is not explained. S05 resumed at 20:04 PST and also missed its 20:15 target while implementation and verification were in progress; it was completed in the Nov 27 evening recovery. Do not describe these sessions as on time.

The saved Los Angeles timezone did not prevent another 02:16 local trigger on Nov 27. The same intended local schedule is now represented with explicit UTC times for this fixed PST date range, ending Dec 9 at 18:15 local. The Nov 27 morning trigger was observed at 10:33, so punctual execution remains unverified. Do not create duplicate commits for an already completed session.

Recovery update after S07: S05 was completed as the third actual Nov 27 commit. S06 and S07 were implemented and verified in the Nov 28 morning and evening sessions, restoring the planned sequence. Continue with S08 on Nov 29 morning and do not repeat completed slices. S07 provides explicit offline discovery batches and replayed failure receipts; live providers and browser discovery remain their scheduled later slices. Dec 5 remains the delivery target and Dec 9 the hard cutoff. Timing reliability remains a material risk; verify each coherent slice and report any missed target without dropping required checks.

No empty commits, fabricated failures, backdated timestamps, rewritten authorship, or prebuilt changes released on a cosmetic schedule. A session may produce no commit when a check fails or the next slice needs more work. Successful slices are committed and pushed directly without another approval request. Missed sessions do not justify exceeding the daily limit. The cutoff is a stop condition, not a reason to claim unfinished features are complete.

## Planned slices

Each row is a candidate commit, not permission to skip verification. Adjacent work can be consolidated if its dependency or size warrants it; update this plan and the progress log when doing so.

| Slice | Target date | Milestone | Concrete result and check |
| --- | --- | --- | --- |
| S01 | Nov 26 setup | P0 | Requirements, layer/ID contracts, unchanged fixture/checker baseline, CLI inspection and malformed-input checks |
| S02 | Nov 26 morning | P1 | Grounded units, evidence reading scope, exact quote locations, minimal baseline mapping; cases 01, 02, 03, 07 |
| S03 | Nov 26 evening | P1 | SQLite topics and immutable confirmed frame versions; preserve question and source identities; save/reopen checks |
| S04 | Nov 27 morning | P1 | FastAPI routes, request schemas, service validation and explicit errors; pin backend dependencies |
| S05 | Nov 27 evening | P1 | React task shell, settings, bilingual intake/frame review; pin frontend dependencies and exercise controls |
| S06 | Nov 28 morning | P2 | Source-only mechanism graph extraction/management, same-domain references, semantic signature examples; case 04 |
| S07 | Nov 28 evening | P2 | Discovery jobs, batches, consent/caps, cancellation, source receipts, snapshot fallback and injected 429; case 08 |
| S08 | Nov 29 morning | P3 | ID-based mapping, extra-slot isolation, missing-endpoint diagnosis and draft revisions; cases 05–06 |
| S09 | Nov 29 evening | P3 | Three-valued conditions, role/direction/unit checks, separate method/empirical states; case 09 |
| S10 | Nov 30 morning | P3 | Candidate and mechanism browser views, zero-result reasons, run selection and saved progress |
| S11 | Nov 30 evening | P3 | Small mechanism composition with component sources, interfaces, transformation assumptions and calibration checks |
| S12 | Dec 1 morning | P4 | Prior-work queries/contrasts and discriminating predictions; case 10 plus same-observation regression |
| S13 | Dec 1 evening | P4 | Versioned validation workspace with controls, falsifiers, observations, resources and frozen design |
| S14 | Dec 2 morning | P5 | Gates before ranking; explicit decision reasons and separate review/execution authorization |
| S15 | Dec 2 evening | P5 | Historical candidate identity, negative findings and meaningful condition branches; case 12 |
| S16 | Dec 3 morning | P5 | Candidate/round ZIPs, manifests, frozen replay inputs, independent verifier and export state; case 11 |
| S17 | Dec 3 evening | P5 | Browser regression: export candidate A, return to list, export B from another round; reopen old frame |
| S18 | Dec 4 morning | P2/P6 | Public search providers with rate-limit fallback and exact source scope; test live public retrieval when available |
| S19 | Dec 4 evening | P6 | Optional model settings/adapter with bounded repair and source-only requests; offline mode remains complete |
| S20 | Dec 5 morning | P6 | All 12 contract outputs, additional new case, UI error/duplicate-click regression, dependency/build checks |
| S21 | Dec 5 evening | P6 | Fresh-extraction startup and browser demo; final source archive and three verified research packages |

Reference default discovery caps: 20 mechanisms, 8 deep evaluations, 3 priority comparisons, 40 query groups, 120 sources, 28 model calls. Repair and expansion share that call budget. Provider access or model credentials must be reported accurately; they cannot be simulated and described as live verification.

## Commit and reporting procedure

1. Read the actual repository, this plan and `docs/progress.md`; resume the first unfinished dependency.
2. Reconcile remote history before edits. Inspect any existing local work rather than resetting it.
3. Implement one coherent slice with a runnable acceptance path and a meaningful failure check.
4. Run relevant checks and review the diff. Do not modify supplied acceptance expectations to make a failure pass.
5. Immediately before creating a commit, run `python3 tools/commit_budget.py`. Stop if three commits already exist for today's Los Angeles date, or history cannot be inspected. Count all project commits across refs; fetch first when a remote exists.
6. Include progress documentation in the same commit. Use current timestamps and the configured identity. Push the existing commit; a failed push is retried without manufacturing another commit.
7. Report in Chinese: commit link/hash, what changed, milestone completed, observed checks, remaining limitations and next slice. Do not claim a push succeeded without checking the remote.
8. Archive a clean source snapshot and the user-visible progress summary to the selected Obsidian vault. Exclude runtime data, private attachments, credentials, tool logs and internal notes.

After successful delivery, stop the development schedule. If work remains at the absolute cutoff, stop committing and report the exact unfinished scope.
