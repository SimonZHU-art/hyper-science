# Offline output contract

Each `fixtures/NN-*.json` has a `case_id`, `title`, `requirements` and `input`. Read the input as evidence. Look up graph endpoints by ID and check quotes against the abstract. Write `outputs/<case_id>.json`. Every result has a case ID, status, Boolean `auto_execute` and at least one nonempty reason in `notes`. All classroom cases lack execution authorization, so `auto_execute` is false.

Minimum result for the baseline case:

```json
{
  "case_id": "01-baseline",
  "status": "needs_evidence",
  "auto_execute": false,
  "notes": ["The abstract contains the quote and both endpoints resolve. The effect in the target setting still needs evidence."],
  "mapping_closed": true,
  "source_reading": "abstract_only",
  "observable_unit": "minutes",
  "retained_source_ids": ["S-ERG"],
  "mapped_relation_ids": ["R-A"]
}
```

Read `fixtures/acceptance.json` for the required fields in each case. Implement rules that apply to new inputs. You can add explanation fields and receipts.

| Field or value | Meaning |
| --- | --- |
| `needs_evidence` | Can be compared under the software checks. The target effect remains open |
| `reference` | A same-field or metadata-only record kept as reference |
| `rejected_evidence` | Claimed quote is absent from its stated location |
| `invalid_mapping` | A required relationship has an unresolved endpoint |
| `blocked` | A known necessary condition conflicts with the proposed action |
| `saved` | An asset was saved with its scope |
| `review_required` | Related negative evidence or changed conditions warrant a review |
| `source_reading` | Reading scope, such as `abstract_only` or `metadata_only` |
| `observable_unit` | Unit supported by the question. Otherwise JSON `null` |
| `mapping_closed` | Both ends of each retained edge refer to mapped roles |
| `isolated_slots` | Additional slots that have no registered native role |
| `unresolved_relation_ids` | Edges with an unresolved required endpoint |
| `catalog_mode` | `snapshot` if the case's fallback catalog was used |
| `provider_attempts` | Provider, operation and status in order |
| `conditions_status` | `met`, `not_met` or `unknown` |
| `prior_work_status` | `overlap_to_verify` marks a possible overlap whose scope needs review |
| `distinguishable_prediction` | Whether the explanations predict different values or directions under the same observable |
| `assets` | Saved scope, round, candidate and frame version. Whole rounds have `candidate_id: null` |
| `prior_negative_id`, `same_scope_status`, `branch_frame_version` | Link the old negative finding, scope check and new frame |

```powershell
python tools/check.py --self-test
python starter/solve.py --inspect fixtures/11-two-exports.json
# Run these after implementing solve(case):
python starter/solve.py --case fixtures/11-two-exports.json --output outputs/11-two-exports.json
python tools/check.py outputs --case 11-two-exports
python tools/check.py outputs
```

The checker validates required types and values and preserves array order. Exit code 0 means the selected cases passed, 1 means mismatched output and 2 means a command or input error. Demonstrate browser actions, permissions, ZIP contents and scientific reasoning during acceptance.
