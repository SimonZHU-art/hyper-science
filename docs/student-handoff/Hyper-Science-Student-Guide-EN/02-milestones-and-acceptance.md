# Milestones and acceptance

For each milestone write an acceptance case, implement the behavior, run it, record the failure path and check the result. The front end and back end can proceed in parallel after agreeing on fields, IDs, states and examples.

## P0 Requirements and contracts

Write a one-page requirement explaining the one-question input, shortest path to export and how users will see source location, structural closure and pending scientific review. Freeze one target question and one source fixture.

Assign IDs to topics, entities, edges, sources, runs, drafts, candidates and packages. Define states such as `queued / running / completed / failed / cancelled`. Record who can suggest or confirm each field.

**Accept when** a diagram or table shows ownership, version and dependencies for all three layers. Inspect a sample with `starter/solve.py --inspect` and save the expected result with the initial commit.

## P1 Topic framing and evidence

Keep the exact question, separate editable suggestions and saved frame versions. Every edge needs two registered IDs. The question's phrase “delivery time (minutes)” supports an automatic unit. Missing units remain null.

Give each source a title, field, reading scope, locator and exclusion state. Start with a JSON adapter for target baselines, external fields and counterevidence. Add public APIs or authorized local sources later. Group DOI and publication versions. Record rate limits and fall back to material still available within scope.

**Accept when** cases 01, 02, 03 and 07 pass. Demo accepting a suggestion and viewing two frame versions. Show a valid quote, a metadata-only source and an exclusion.

## P2 Source mechanisms and active discovery

Give the extraction step only the source material. Record the original problem, source IDs, native roles, edges, directions and conditions. Save the draft with its version and review state. Compare with the target in a later step.

Start with keyword and graph signatures. Screen permissions and known prerequisites before ranking. Limit the mechanism pool, deep evaluations and priority comparisons. Keep same-domain work available as a reference. Handle catalog rate limits with recorded fallbacks and show why a round has no candidates.

**Accept when** cases 04 and 08 pass. Add a same-name pair with distinct mechanisms and a different-name pair with equivalent structures. Save receipts for an injected 429 and fallback.

## P3 Mapping and boundary checks

Generate slots from the native graph. Have the draft fill proposed meanings, directions and rationale. Resolve references by ID. Preserve useful mappings when an extra slot can be isolated. Leave required missing endpoints visible.

Track closure, structural correspondence, method applicability and empirical evidence separately. A cross-type mapping can be a hypothesis when it states a transformation, condition and possible falsifier. A combination also needs component sources and compatible interfaces. Start with three-valued conditions and add Pint-based unit checks or paired calibration where useful.

**Accept when** cases 05, 06 and 09 pass. Show an extra slot isolated, a required missing endpoint diagnosed and a known condition conflict blocking adoption.

## P4 Prior work and discriminating predictions

Search by topic, mechanism and outcome. Preserve the query scope, version and excerpt. Explain potential method overlap and where a difference could change observations.

Bind observable, expected direction, baseline and data requirements to the current mapping. Record two explanations with different expectations under the same measurement. Include a falsifier and component-level controls for combined mechanisms.

**Accept when** case 10 passes. Demonstrate one discriminating prediction and one pair that yields the same observation. Save a contrast table and a versioned plan.

## P5 Decisions, history and exports

Apply gates before weights and rankings. Keep decision reasons, weights and receipts. Record review and execution authorization separately. Trials, when included, bind to a frozen design, units, resource cap and observations.

Save whole rounds and single candidates under distinct scopes. Bind each asset to its round, candidate and frame version. Track negative evidence, prior conditions and reopening criteria. A changed title alone should retain a same-scope warning. A material change in conditions can open a branch.

**Accept when** cases 11 and 12 pass. Export a candidate from each of two rounds. Change the current frame and reopen the first package. Show a new condition and explain the basis for revisiting a prior result.

## P6 Release and peer handoff

1. Check all 12 fixed cases and one peer-created case. Record inputs and expected results.
2. Extract the source into a fresh directory. Exercise startup, settings, manual intake, progress, older rounds and downloads in the browser.
3. Save one regression for an unresponsive click, duplicate action, timeout or incorrect route. Include the repair and before/after output.
4. Deliver a source ZIP with prerequisites, startup steps and data scope. Deliver two single-candidate packages and one whole-round package. Ask a peer to find the same cited source using your instructions.

The JSON checker verifies the offline contract. Demonstrate clickable controls, saved data, export files, access boundaries and scientific reasoning alongside those results.
