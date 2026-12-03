# Hyper Science project brief

## User and challenge

The user has one research question and limited time. The workbench should look for mechanisms in other disciplines, explain how they operate in their original setting and identify what might transfer. Each hypothesis needs evidence, conditions and a way to test it. A reviewer must be able to reconstruct the input and decision from the saved package.

Use this classroom question for the common offline baseline.

> When heavy rain closes some roads and fleet size is fixed, compare on-demand dispatch with pre-positioning reserve resources. How do the two strategies affect delivery time (minutes) and the fraction of demand left unserved?

Start from this text. Draft the problem, outcome variables, comparison and constraints, then have the researcher confirm them. Keep the road network scope, observation window and any unspecified units open for review.

## Workflow

| User action | Required behavior |
| --- | --- |
| Create a topic | Preserve the exact question and provide independently editable brief and frame suggestions |
| Confirm the frame | Record entities, relationships, variables and constraints. Show question excerpts, assumptions, unknowns and units |
| Start discovery | Record consent and budget. Show queue, retrieval, extraction, mapping and completion states |
| Inspect candidates | Open the source discipline, quote, role-by-role mapping, scope and counterevidence. Preserve earlier rounds and explain zero results |
| Open validation | Record the selection reason. Show controls, predictions, measurements, falsifiers and resources |
| Save and export | Save a round or a single candidate. Return to the list and save a second candidate independently |
| Revisit an earlier negative | Show the original decision and scope. Record a branch and rationale when conditions change |

Start with a CLI if helpful. The final demo needs a clickable workflow and an independently verifiable export. A zero-result run should retain enough information to explain it.

## Layer responsibilities

- **Judgment layer.** Locate evidence, screen sources, check role and direction correspondence, resolve unit and condition conflicts, and determine permitted actions. Record `met / not_met / unknown` with reasons. Apply ranking only among eligible, comparable candidates.
- **Function layer.** Connect model and literature services. Manage batches, budgets, repair, progress, cancellation and interactions. Validate model suggestions against service-side schemas and rules.
- **Asset layer.** Store original questions, frames, evidence locations, mechanism graphs, mapping revisions, decisions, plans and negative findings. Stable IDs let a reviewer find a round and candidate. Export freezes the state and includes offline checks.

Use layers to assign code responsibility. Use research task names in the interface.

## What to submit

1. A source archive with pinned dependencies and startup instructions. Include example inputs and instructions for configuring a student's own credentials.
2. A repeatable offline case with traceable sources and at least one candidate whose scientific status is pending.
3. One reproduced bug or injected failure, with the symptom, root cause, repaired output and regression case.
4. One whole-round package and two independent single-candidate packages. Explain the source, reading scope and scientific gap using the [submission template](04-submission-and-defense.md).

The milestones cover R01–R10. Establish the offline loop first. Expand mechanism management, evidence, authorizations and history in stages. General-purpose experiment execution, organization-wide collaboration and scientific validation belong to advanced work or follow-on testing.

All classroom fixtures use synthetic source text. Use material you have permission to share when connecting live services. Record scope, attempts and budget. Credentials, private third-party data and personal information stay in each workspace.
