"""Reference formal gates only; does not certify scientific transfer."""
import json
from pathlib import Path
import networkx as nx
import pint
from jsonschema import Draft202012Validator, FormatChecker

ROOT=Path(__file__).resolve().parents[1]
UREG=pint.UnitRegistry()

def formal_gates(case,require_fixture_expectation=True):
    schema=json.loads((ROOT/'specs/transfer-case.schema.json').read_text(encoding='utf-8'))
    if not require_fixture_expectation:
        schema['required']=[k for k in schema['required'] if k!='expected']
        schema['properties']['nature']={'const':'research_mapping_proposal'}
    errors=list(Draft202012Validator(schema,format_checker=FormatChecker()).iter_errors(case))
    if errors:
        return {'formal_status':'not_met','judgment_status':'does_not_meet','auto_execute':False,
                'results':{'DN00':'not_met'},'gaps':[e.message for e in errors]}
    s,t=case['source_frame'],case['target_frame']
    for f in (s,t):
        ids=[n['id'] for n in f['nodes']];roles=[n['role'] for n in f['nodes']]
        if len(set(ids))!=len(ids) or len(set(roles))!=len(roles) or any(e['from'] not in ids or e['to'] not in ids for e in f['edges']):
            return {'formal_status':'not_met','judgment_status':'does_not_meet','auto_execute':False,'results':{'DN00':'not_met'},'gaps':['invalid graph references']}
    def graph(frame):
        g=nx.DiGraph()
        for n in frame['nodes']:g.add_node(n['id'],role=n['role'])
        for e in frame['edges']:g.add_edge(e['from'],e['to'],relation=e['relation'])
        return g
    result={'DN01':case['source_support']}
    result['DN02']='met' if nx.is_isomorphic(graph(s),graph(t),
        node_match=lambda a,b:a.get('role')==b.get('role'),
        edge_match=lambda a,b:a.get('relation')==b.get('relation')) else 'not_met'
    unit_state='met'
    try:
        sn={n['role']:n for n in s['nodes']};tn={n['role']:n for n in t['nodes']}
        for role in sn:
            if case['mapping_mode']=='same_dimension':
                if not UREG.Unit(sn[role]['unit']).is_compatible_with(UREG.Unit(tn[role]['unit'])):unit_state='not_met'
            else:
                for n in (sn[role],tn[role]):
                    scale=n.get('normalizer')
                    if scale is None:
                        if unit_state!='not_met':unit_state='unknown'
                    elif scale['value']<=0:unit_state='not_met'
                    elif not ((1*UREG(n['unit']))/(scale['value']*UREG(scale['unit']))).dimensionless:unit_state='not_met'
    except (pint.errors.PintError,ValueError,TypeError):unit_state='not_met'
    result['DN03']=unit_state
    cond=case['preconditions'].values()
    result['DN04']='not_met' if 'not_met' in cond else 'unknown' if 'unknown' in cond else 'met'
    plan=case.get('test_plan')
    result['DN05']='met' if plan and all(plan.get(k) for k in ('baseline_ref','prediction','refutation')) else 'unknown'
    result['DN06']=case['increment_review']
    state='not_met' if 'not_met' in result.values() else 'unknown' if 'unknown' in result.values() else 'met'
    return {'formal_status':state,'judgment_status':'does_not_meet' if state=='not_met' else 'needs_evidence' if state=='unknown' else 'needs_review',
            'auto_execute':False,'results':result,'domain_review':'not_run','gaps':[]}
