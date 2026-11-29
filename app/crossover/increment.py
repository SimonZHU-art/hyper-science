"""Recompute the documented difference within a frozen literature and prediction scope."""

from app.evidence import normalized_text


MODES = ('direct', 'synonym', 'prediction', 'adjacent', 'recent')

def contrast_keys(evidence):
    keys={evidence['source_key'],evidence['publication_key']}
    if identity:=evidence.get('publication_identity'):
        keys.add(identity['edition_key'])
    return keys

def assess_increment(prior, comparisons, predictions, exclusions):
    publications = {row['source_id']: row for row in prior.get('matrix', [])}
    covered = {row['mode'] for row in prior.get('coverage', []) if row['status'] == 'completed'}
    missing = [mode for mode in MODES if mode not in covered]
    overlaps = {source for source, row in publications.items() if row['assessment'] == 'overlap_to_verify'}
    active = set()
    outcome = 'needs_evidence'
    rows = []
    for comparison in comparisons:
        source = comparison['prior_source_id']
        anchor = comparison['evidence']
        position = comparison['prediction_index']
        prediction = predictions[position] if position is not None and position < len(predictions) else None
        if source not in publications or contrast_keys(anchor).intersection(exclusions):
            status = 'evidence_unavailable'
        elif comparison['relation'] == 'same_method':
            status = 'same_method'
            active.add(source)
        elif (not prediction or prediction['issues'] or
              normalized_text(prediction['control']) != normalized_text(comparison['prior_method'])):
            status = 'baseline_not_tested'
        else:
            status = 'testable_difference'
            active.add(source)
        rows.append({'source_id': source, 'status': status, 'prediction_index': position})
    if any(row['status'] == 'same_method' for row in rows):
        outcome = 'documented_overlap'
    elif not missing and overlaps <= active and any(row['status'] == 'testable_difference' for row in rows):
        outcome = 'documented_difference'
    return {'state': outcome, 'rows': rows, 'missing_routes': missing,
            'unresolved_overlaps': sorted(overlaps - active), 'originality': 'not_assessed'}


def increment_verdict(study, review):
    state = (study.get('increment_comparison') or {}).get('state')
    if review.get('status') == 'not_met' or state == 'documented_overlap':
        return 'not_met'
    plan = study.get('plan') or {}
    if (state == 'documented_difference' and review.get('status') == 'met' and
        review.get('study_sha256') and review['study_sha256'] == plan.get('sha256')):
        return 'met'
    return 'unknown'
