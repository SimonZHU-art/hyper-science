# Offline evidence checks

The `solve` command evaluates supplied data without a network or model call. It reads no expected answers and makes no decisions based on fixture IDs. It preserves the input and emits reasons and traceable checks, including when a proposal is rejected.

## What is checked

| Check | Current behavior | Limit |
| --- | --- | --- |
| Question units | Match each registered observable label followed by a parenthesized unit in the exact original question; retain quote and character offsets | Small vocabulary of common time, length, mass and fraction units; no inference from surrounding prose or conversion between units |
| Conflicts | Missing, unrecognized or conflicting units stay null; proposed frame units cannot override the question | Unit dimensions and measurement design remain to be checked |
| Source evidence | Match a nonempty quote exactly in its designated source abstract; retain source ID, supplied version, scope, offsets and SHA256 of the complete abstract | Verifies location in supplied content, not the truth of a publication or whether the quotation entails the proposed graph |
| Reading scope | An abstract-only source can support an abstract anchor; a metadata-only source remains a reference; excluded sources are rejected | Full text and page locators are not implemented |
| Mapping | Resolve native entity and relation IDs to registered target endpoints; diagnose missing endpoints and extra choices | ID closure is not a check of scientific roles, direction compatibility or successful transfer |
| Prerequisites | An explicit present/absent conflict blocks adoption; unobserved conditions remain unknown | Current checks use structured assertions, not independent measurements |

Word unit aliases are case-insensitive, but symbols are case-sensitive: `m` can mean meters here, while `M` remains unrecognized. All offsets use Python Unicode character indices in the original text, not UTF-8 bytes or JavaScript UTF-16 code units. The content digest identifies the exact supplied abstract. Offline inputs without a source version retain null instead of an invented version. The [local store](persistence.md) now assigns persistent source versions and exposes the exact snapshots pinned to a confirmed frame.

## Reading a result

`evidence_check` records the reading scope and quote anchor. `observables` records evidence for each measured variable; the top-level `observable_unit` is the first observable's unit for compatibility with the supplied acceptance contract. `mapping_check` records bindings, unresolved relations and issues. These diagnostic fields supplement the fixed contract.

A retained baseline candidate has `status: needs_evidence`, `method_status: unknown`, `empirical_status: unknown` and `auto_execute: false`. Source text can support a mechanism hypothesis while leaving its applicability to the target problem open. Even an input claiming automatic authorization cannot enable execution in this slice.

Only four fixed cases are included in this slice's acceptance claim: baseline (01), omitted unit (02), unlocated quote (03) and metadata-only reference (07). Extra draft choices are conservatively marked invalid until isolation is implemented. Inputs containing later workflow sections such as retrieval, predictions or exports produce an explicit unsupported-workflow error rather than a partial result presented as complete.
