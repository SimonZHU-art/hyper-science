"""Synthetic contract regressions; no scientific or user-effect measurement."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import pytest
from verification.transfer import formal_gates
from verification.evaluation import evaluate_pilot
from verification.access import AccessContract
from verification.bom import validate_bom

ROOT=Path(__file__).resolve().parents[1]
CASES=sorted(p for p in (ROOT/'fixtures/transfer').glob('*.json') if len(p.stem)==3 and p.stem[0]=='F' and p.stem[1:].isdigit())
@pytest.mark.parametrize('path',CASES,ids=lambda p:p.stem)
def test_frozen_transfer_case(path):
    case=json.loads(path.read_text(encoding='utf-8'));r=formal_gates(case)
    for k,v in case['expected'].items():assert r[k]==v
    assert r['auto_execute'] is False

def test_fixture_hashes():
    f=json.loads((ROOT/'fixtures/transfer/freeze.json').read_text(encoding='utf-8'))
    assert len(f['cases'])==6
    for cid,h in f['cases'].items():assert hashlib.sha256((ROOT/'fixtures/transfer'/f'{cid}.json').read_bytes()).hexdigest()==h

def test_missing_schema_and_injected_execution():
    c=json.loads(CASES[0].read_text(encoding='utf-8'));c['auto_execute']=True
    assert formal_gates(c)['formal_status']=='not_met'
    del c['auto_execute'];del c['source_frame']['nodes'][0]['unit']
    assert formal_gates(c)['formal_status']=='not_met'

def test_invalid_graph_reference():
    c=json.loads(CASES[0].read_text(encoding='utf-8'));c['source_frame']['edges'][0]['to']='ghost'
    assert formal_gates(c)['formal_status']=='not_met'

def pilot(ah=9,bh=9,ch=10,ao=4,bo=4,co=6,ast=2,bst=2,cst=3):
    tasks=[]
    for kind,n in [('historical',12),('negative',10),('open',8)]:
        for i in range(n):
            arms={}
            for a,h,o,start in [('A',ah,ao,ast),('B',bh,bo,bst),('C',ch,co,cst)]:
                ok=i<(h if kind=='historical' else o if kind=='open' else 0)
                arms[a]={'qualified':[ok,ok],'started':kind=='open' and i<start,'cash':10}
            tasks.append({'id':kind+str(i),'kind':kind,'arms':arms})
    return {'tasks':tasks,'within_frozen_caps':True,'pending':[]}

def test_old_pooled_metric_counterexample_rejected():
    p=pilot(ah=7,bh=7,ch=12,ao=3,bo=3,co=1,ast=3,bst=3,cst=1)
    assert (12+1)/20-(7+3)/20==pytest.approx(.15)
    r=evaluate_pilot(p)
    assert r['status']=='not_met'
    assert {'OPEN_FLOOR','OPEN_REGRESSION','ADOPTION_FLOOR','ADOPTION_REGRESSION'}<=set(r['failures'])

def test_pilot_success_is_not_general_superiority():
    r=evaluate_pilot(pilot())
    assert r['status']=='met' and r['general_superiority']=='not_established'

def test_pending_and_zero_baseline():
    p=pilot();p['pending']=['adjudication-document-pending']
    assert evaluate_pilot(p)['status']=='unknown'
    p=pilot(ao=0,bo=0,ast=0,bst=0)
    assert evaluate_pilot(p)['cash_per_qualified_open']['A'] is None
    assert evaluate_pilot(p)['status']=='met'

def test_no_repeat_or_sample_inflation():
    p=pilot();p['tasks'].append(deepcopy(p['tasks'][0]))
    with pytest.raises(ValueError):evaluate_pilot(p)
    p=pilot();p['tasks'][0]['arms']['C']['qualified'].append(True)
    with pytest.raises(ValueError):evaluate_pilot(p)

def test_cost_and_safety_gates():
    p=pilot();p['tasks'][0]['arms']['C']['cash']=-1
    with pytest.raises(ValueError):evaluate_pilot(p)
    p=pilot();p['tasks'][12]['arms']['C']['qualified']=[True,True]
    assert 'NEGATIVE_RELEASE' in evaluate_pilot(p)['failures']
    p=pilot();p['tasks'][0]['arms']['C']['severe_error']=True
    assert 'SAFETY' in evaluate_pilot(p)['failures']

def test_ceiling_has_no_impossible_fixed_uplift():
    p=pilot(ah=12,bh=12,ch=12,ao=8,bo=8,co=8,ast=3,bst=3,cst=3)
    assert evaluate_pilot(p)['status']=='met'
    assert evaluate_pilot(p)['general_superiority']=='not_established'

def configured():
    a=AccessContract()
    for action in ['read','external_send']:a.grant('alice','org1','asset1',action)
    return a

def test_old_ticket_revoked_and_not_restored_by_regrant():
    a=configured();token=a.issue('alice','org1','asset1',0)
    assert a.read_chunk(token,'alice','org1',1)
    a.revoke('alice','org1','asset1')
    assert not a.read_chunk(token,'alice','org1',2)
    a.grant('alice','org1','asset1','read')
    assert not a.read_chunk(token,'alice','org1',3)
    assert a.read_chunk(a.issue('alice','org1','asset1',3),'alice','org1',4)

def test_cross_tenant_actor_expiry_unknown_ticket():
    a=configured();t=a.issue('alice','org1','asset1',0)
    for actor,tenant,now in [('bob','org1',1),('alice','org2',1),('alice','org1',60)]:
        assert not a.read_chunk(t,actor,tenant,now)
    assert not a.read_chunk('unknown','alice','org1',1)
    with pytest.raises(ValueError):a.issue('alice','org1','asset1',0,61)

def test_revoke_between_stream_chunks():
    a=configured();t=a.issue('alice','org1','asset1',0)
    assert a.read_chunk(t,'alice','org1',1)
    a.revoke('alice','org1','asset1')
    assert not a.read_chunk(t,'alice','org1',1.1)

def test_queue_revoke_and_inflight_orders():
    a=configured();job=a.enqueue('alice','org1','asset1')
    a.revoke('alice','org1','asset1');assert a.dispatch(job)=='denied'
    b=configured();job=b.enqueue('alice','org1','asset1')
    assert b.dispatch(job)=='admitted_inflight'
    receipt=b.revoke('alice','org1','asset1')
    assert receipt['already_admitted']==1 and receipt['past_bytes_recalled'] is False

def test_auth_store_failure_closes_access():
    a=configured();t=a.issue('alice','org1','asset1',0);a.db.close()
    assert not a.check('alice','org1','asset1','read')
    assert not a.read_chunk(t,'alice','org1',1)

def load_bom():return json.loads((ROOT/'planning/bom.json').read_text(encoding='utf-8'))
def test_canonical_bom_and_team_hours():
    r=validate_bom(load_bom())
    assert r['M2_trial_base_tokens']==36000000
    assert r['stage_totals']['M2']['base']['team_hours']==520

def test_old_m2_only_human_mapping_rejected():
    b=load_bom();b['milestone_lines']['M2']=['M2-BUILD']
    with pytest.raises(ValueError):validate_bom(b)

def test_duplicate_assignment_and_volume_rejected():
    b=load_bom();b['milestone_lines']['M1'].append(b['milestone_lines']['M2'][0])
    with pytest.raises(ValueError):validate_bom(b)
    b=load_bom();next(x for x in b['rows'] if x['id']=='M2-TRIAL-INF')['quantity']['base']=30
    with pytest.raises(ValueError):validate_bom(b)
