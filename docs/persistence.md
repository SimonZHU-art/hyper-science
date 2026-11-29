# Local research records

S03 adds a SQLite store using Python's standard library. It separates an editable proposal from a confirmed historical snapshot. Saving a frame does not confirm it, and confirmation never authorizes an experiment.

## Save, review and confirm

```sh
python3 -m hyperscience topic-create fixtures/01-baseline.json
python3 -m hyperscience topic-list
```

The first command returns a generated `topic_id`, a stable `frame_id`, draft revision 1 and source references. It creates no confirmed frame. All storage commands accept `--db PATH`; the default is the ignored local file `data/hyperscience.sqlite3`.

Use the returned topic ID below. Reviewer text is an audit label supplied by the caller, not an authenticated identity. For a synthetic demonstration, label it accordingly.

```sh
python3 -m hyperscience topic-show TOPIC_ID
python3 -m hyperscience frame-confirm TOPIC_ID --expected-revision 1 --reviewer synthetic-demo
python3 -m hyperscience topic-show TOPIC_ID --frame-version 1
```

To edit, save a JSON file containing the frame object, then run:

```sh
python3 -m hyperscience frame-save TOPIC_ID edited-frame.json --expected-revision 1
python3 -m hyperscience frame-confirm TOPIC_ID --expected-revision 2 --reviewer synthetic-demo
python3 -m hyperscience topic-show TOPIC_ID --frame-version 1
python3 -m hyperscience topic-show TOPIC_ID --frame-version 2
```

Every save increments the draft revision, while confirmation allocates the next confirmed version. The two numbers can differ if several drafts were saved before confirmation. `--expected-revision` rejects a stale edit or confirmation. Repeating confirmation of the same unchanged draft and sources returns the existing snapshot. If sources have changed since that confirmation, save a new draft revision before explicitly confirming the changed evidence set.

## What remains tied to a version

| Record | Preserved behavior |
| --- | --- |
| Topic | Generated ID and exact original question, including Unicode and whitespace |
| Draft | Editable frame and revision; replacing a draft leaves confirmed frames intact |
| Confirmed frame | Stable frame ID, increasing version, brief, question-grounded units, reviewer label and timestamp |
| Source | Generated ID plus its original external ID, scoped to the topic |
| Source version | Complete supplied source JSON, digest and timestamp; identical repeated saves reuse the latest version |
| Frame/source link | Exact source version at confirmation, so historical reads do not substitute newer content |

`source-save TOPIC_ID source.json` appends a changed source version. `source-show TOPIC_ID SOURCE_ID --version N` reads the exact saved version. The outer version identifies the local snapshot; publication-version information supplied inside the source remains part of its preserved content. The source digest covers the complete serialized source record, whereas an evidence anchor's digest covers its abstract text.

Confirmation applies the unit-grounding check to each observable. A proposed unit without adequate original-question support becomes null in the confirmed frame, and `unit_check` records the proposal, evidence and reason. The original editable draft remains available separately.

SQLite transactions write a frame and all its source links together. Foreign keys enforce ownership and valid references; update/delete guards protect confirmed frame and source history. Known schema 1 databases upgrade to schema 2 for the [mechanism library](mechanisms.md), then schema 2 upgrades to schema 3 for [discovery history](discovery.md). Each migration runs in its own transaction, preserves existing records and rolls back its partial changes on failure. Unknown database schemas are refused. These are local consistency controls, not protection against someone deliberately rewriting the database file.

## Research meaning and current limits

In the synthetic road-closure example, frame 1 can leave independence of failures unknown. A revised frame 2 can mark it absent. Reading frame 1 must still recover its original assumptions and sources; the current version cannot silently change the basis of an earlier result. Tests replay both versions through the evaluator and observe their distinct `needs_evidence` and `blocked` states.

This slice provides local persistence, not a browser confirmation workflow, authentication, candidate/run storage, global publication deduplication or package export. Those capabilities remain in the development plan. A saved and replayable result still needs appropriate evidence before it can support a scientific conclusion.
