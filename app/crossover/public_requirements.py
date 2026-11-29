"""Conservative, traceable checks of explicitly worded public prerequisites."""

import re
from unicodedata import normalize

from app.crossover.judgment import compact
from app.serialization import digest


POLICY = 'explicit_public_prerequisites_v1'
TERMS = {
    'randomized_assignment': ('randomized assignment', 'randomised assignment', '随机分组', '随机分配'),
    'repeatable_observation': ('repeatable observations', 'repeatable observation', '可重复观测'),
    'controlled_intervention': ('controlled interventions', 'controlled intervention', '可控干预'),
    'full_system_visibility': ('full system visibility', 'full observability', '全系统可观测', '完整观测'),
    'calibrated_measurements': ('calibrated measurements', 'calibrated measurement', '校准测量'),
    'steady_state': ('steady-state conditions', 'steady state conditions', 'steady state', '稳态条件', '稳态'),
}
TERM_KEYS = {term: key for key, terms in TERMS.items() for term in terms}
OPERATORS = (
    ('requires the absence of ', 'absent'), ('require the absence of ', 'absent'), ('only works without ', 'absent'),
    ('requires ', 'present'), ('require ', 'present'), ('only works with ', 'present'),
    ('does not require ', 'unknown'), ('do not require ', 'unknown'),
    ('必须在没有', 'absent'), ('仅适用于没有', 'absent'), ('必须具备', 'present'), ('仅在具备', 'present'),
    ('不必具备', 'unknown'),
)


def assess_public_requirements(native, source, frame):
    """Only an explicit requirement of the named object may exclude a direction."""
    abstract = source.get('abstract') or ''
    subject = compact(normalize('NFKC', native['source_object']))
    subjects = sorted({subject, 'the '+subject, 'our '+subject}, key=len, reverse=True)
    declarations = {}
    for sentence in re.split(r'(?<=[.!?])\s+|(?<=[。！？])|[\r\n]+', abstract):
        quote = sentence.strip()
        text = compact(normalize('NFKC', quote)).rstrip('.。').strip()
        for name in subjects:
            if not text.startswith(name):
                continue
            predicate = text[len(name):].lstrip()
            matched = next(((prefix, value) for prefix, value in OPERATORS if predicate.startswith(prefix)), None)
            if matched is None:
                continue
            prefix, value = matched
            if prefix.isascii() and text[len(name):len(name)+1] != ' ':
                continue
            clause = predicate.removeprefix(prefix).removesuffix('的条件下').removesuffix('的场景').removesuffix(' to operate').strip()
            terms = re.split(r'\s+and\s+|与|和|、', clause)
            if all(term in TERM_KEYS for term in terms):
                for term in terms:
                    declarations.setdefault(TERM_KEYS[term], {}).setdefault(value, set()).add(quote)
            break
    available = {item['key']: item for item in frame.get('applicability', [])}
    checks = []
    for key, options in sorted(declarations.items()):
        required = next(iter(options)) if len(options) == 1 else 'unknown'
        target = available.get(key, {})
        actual = target.get('value', 'unknown')
        status = 'unknown' if 'unknown' in (required, actual) else 'met' if required == actual else 'not_met'
        checks.append({'key': key, 'required': required, 'available': actual, 'status': status, 'basis': POLICY,
                       'evidence': {'source_id': source['id'], 'locator': 'abstract', 'text_sha256': digest(abstract),
                                    'quotes': sorted({quote for clauses in options.values() for quote in clauses})},
                       'target_reason': target.get('reason', '')})
    return checks
