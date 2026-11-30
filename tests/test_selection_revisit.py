from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from app.crossover.engine import DiscoveryEngine
from app.crossover.selection import DEFAULT_WEIGHTS, rank_for_comparison, score_candidate
from app.main import create_app
from app.store import ResearchStore
from test_active_crossover import CATALOG, CONFIG, FRAME, model, prepare, public_search
from test_research_workflow import prepare as prepare_numeric, run_plan


def test_gate_precedes_score_and_missing_evidence_is_null():
    weights={'version':1,'weights':DEFAULT_WEIGHTS}
    formal={'origin':'active_discovery','judgment':{'mapping_closure':{'accepted':True}},
            'transfer_assessment':{'rules':{f'DN{i:02d}':'met' for i in (1,2,3,4,7,8)},
                                   'methods':{'increment_review':{'status':'met','study_sha256':'reviewed'}}},
            'study':{'state':'ready_for_comparison','plan':{'sha256':'reviewed'},'increment_comparison':{'state':'documented_difference'}}}
    good=score_candidate(formal,weights)
    assert good['gate']=='needs_review' and good['rules']['DN07']==good['rules']['DN08']=='unknown'
    assert good['anchors']['structure']['level'] is None and not good['auto_execute']
    blocked=deepcopy(formal)
    blocked['transfer_assessment']['rules']['DN03']='not_met'
    blocked['proposal']={'relations':[{}],'experiment':{'resources':'declared resources'}}
    blocked['mapping']=[{'role':'component'}]
    blocked['study']['plan']={'effort':{'hours':1}}
    decisions=rank_for_comparison([{'id':'cheap','assessment':score_candidate(blocked,weights)},
        {'id':'unknown','assessment':score_candidate({'origin':'active_discovery'},weights)},
        {'id':'formal','assessment':good}])
    assert [item['id'] for item in decisions]==['formal','unknown','cheap']
    assert decisions[-1]['assessment']['advice']=='reject'


def test_choice_records_weight_version_and_independent_gate(tmp_path):
    store,pid,rid=prepare(tmp_path)
    try:
        DiscoveryEngine(store,pid,rid,model,public_search,lambda:CATALOG).run()
        cid=store.candidates(pid)[0]['id']
    finally:
        store.close()
    with TestClient(create_app(tmp_path/'lab.db')) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        root=f'/api/projects/{pid}'
        edit={'expected_version':1,'structure':2,'increment':1,'testability':6,'cost':1,'reason':'Prioritize measurable contrasts'}
        assert client.put(root+'/comparison/weights',json=edit).raise_for_status().json()[0]['version']==2
        assert client.put(root+'/comparison/weights',json=edit).status_code==422
        rows=client.get(root+'/comparison',params={'discovery_id':rid}).raise_for_status().json()['items']
        assert rows[0]['decision']=='undecided' and rows[0]['assessment']['gate']=='needs_evidence'
        assert client.post(root+f'/candidates/{cid}/decision',json={'action':'adopt','reason':'Explore at own discretion','auto_execute':True}).status_code==422
        client.post(root+f'/candidates/{cid}/decision',json={'action':'adopt','reason':'Explore at own discretion'}).raise_for_status()
        client.put(root+'/comparison/weights',json={**edit,'expected_version':2,'structure':9}).raise_for_status()
        record=client.get(root+f'/candidates/{cid}/decision').raise_for_status().json()
        assert record['disagrees'] and record['assessment']['weight_version']==2
        assert record['scope']=='exploration_only' and not record['assessment']['auto_execute']


def test_new_material_creates_review_and_equivalent_frame_keeps_suppression(tmp_path):
    store,pid,rid=prepare(tmp_path)
    try:
        old=DiscoveryEngine(store,pid,rid,model,public_search,lambda:CATALOG).run()
        cid=store.candidates(pid)[0]['id']
        store.decide(pid,cid,{'action':'reject','reason':'The conditions fail','revisit_when':'Repeat with synchronized data'})
        item=store.ingest(pid,'retrieved.txt',b'New synchronized observations for scoped reconsideration.',rights='fixture')
        store.ingest(pid,'duplicate.txt',b'New synchronized observations for scoped reconsideration.',rights='fixture')
        board=store.revisit_workspace(pid)
        assert len(board['findings'])==len(board['tasks'])==1
        task=board['tasks'][0]
        assert task['source_id']==item['id'] and task['resolution'] is None
        assert store.candidate(pid,cid)['decision']=='reject'
        store.confirm_frame(pid,{**FRAME,'entities':list(reversed(FRAME['entities'])),
           'applicability':[{'key':'new_boundary','value':'unknown','reason':'The boundary is still unmeasured.'}]},True)
        with pytest.raises(ValueError,match='修改有效研究条件'):
            store.resolve_revisit(pid,task['id'],{'outcome':'new_branch','reason':'Review the synchronization'})
        same=store.start_discovery(pid,CONFIG,'same-condition')['id']
        assert DiscoveryEngine(store,pid,same,model,public_search,lambda:CATALOG).run()['result']['counts']['candidates']==0
        def similar(schema,prompt,payload,tokens):
            out=model(schema,prompt,payload,tokens)
            if schema.__name__=='Synthesis':
                out['data']['candidates'][0]['hypothesis']='Different phrasing for a structurally similar conditional explanation.'
            return out
        approximate=store.start_discovery(pid,CONFIG,'similar-condition')['id']
        rerun=DiscoveryEngine(store,pid,approximate,similar,public_search,lambda:CATALOG).run()
        assert rerun['result']['counts']['candidates']==1
        assert store.candidate(pid,rerun['result']['published_candidate_ids'][0])['possible_negative_repeat']['candidate_id']==cid
        store.confirm_frame(pid,{**FRAME,'assumptions':'A verified synchronized sensor is now available.'},True)
        reopened=store.resolve_revisit(pid,task['id'],{'outcome':'new_branch','reason':'Observed condition has changed'})
        reviewed=next(row for row in reopened['tasks'] if row['id']==task['id'])
        assert reviewed['resolution']['branch_frame_id']==store.frame(pid)['id']
        assert reviewed['resolution']['changes']['fields']==['assumptions']
        different=store.start_discovery(pid,CONFIG,'different-condition')['id']
        assert DiscoveryEngine(store,pid,different,model,public_search,lambda:CATALOG).run()['result']['counts']['candidates']==1
        assert store.candidate(pid,cid)['decision']=='reject' and store.discovery(pid,rid)['sha256']==old['sha256']
    finally:
        store.close()


def test_manual_negative_requires_the_original_material_location(tmp_path):
    store,pid,rid=prepare(tmp_path)
    try:
        DiscoveryEngine(store,pid,rid,model,public_search,lambda:CATALOG).run()
        cid=store.candidates(pid)[0]['id']
        quote='Matched observations show the expected direction did not reproduce.'
        item=store.ingest(pid,'experiment.txt',quote.encode(),rights='local fixture')
        spec={'candidate_id':cid,'source_id':item['id'],'quote':quote,'locator':'unknown-page',
              'reason':'The expected direction did not reproduce in matched observations.',
              'conditions':'Same frozen matched-control design.', 'revisit_when':'Acquire independently repeated observations.',
              'useful_example':True,'same_conditions':True}
        with pytest.raises(ValueError,match='准确位置'):
            store.record_manual_negative(pid,spec)
        result=store.record_manual_negative(pid,{**spec,'locator':item['pages'][0]['locator']})
        assert result['findings'][0]['kind']=='manual' and result['findings'][0]['evidence']['quote']==quote
        assert result['findings'][0]['same_conditions']
        with pytest.raises(ValueError,match='已有负例'):
            store.decide(pid,cid,{'action':'adopt','reason':'Attempt to pick the same scope'})
    finally:
        store.close()


def test_actual_negative_run_has_provenance_tag_and_withdrawal_task(tmp_path):
    with TestClient(create_app(tmp_path/'numeric.db')) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        pid,plan,source=prepare_numeric(client,'drive,flow\n'+'\n'.join(f'{x},{x*x}' for x in range(1,31)))
        run=run_plan(client,pid,plan)
        root=f'/api/projects/{pid}'
        report=client.get(root+'/revisit').raise_for_status().json()
        finding=report['findings'][0]
        assert finding['kind']=='run' and finding['run_id']==run['id']
        assert finding['evidence']['dataset_sha256']==source['sha256'] and not finding['fixture']
        saved=client.post(root+'/assets',json={'run_id':run['id'],'title':'Personal numerical record','note':''}).raise_for_status().json()
        assert saved['negative_finding_id']==finding['id']
        modified=client.post(root+f'/revisit/findings/{finding["id"]}/tag',
            json={'useful_example':True,'reason':'Example of a violated model assumption'}).raise_for_status().json()
        assert modified['findings'][0]['tag']['useful_example'] and modified['findings'][0]['sha256']==finding['sha256']
        client.post(root+f'/sources/{source["id"]}/review',json={'action':'exclude','reason':'Source withdrawn'}).raise_for_status()
        board=client.get(root+'/revisit').raise_for_status().json()
        assert any(task['kind']=='source_excluded' and task['candidate_id']==finding['candidate_id'] for task in board['tasks'])
        assert client.get(root+f'/assets/{saved["id"]}').json()['sha256']==saved['sha256']


def test_queued_exploratory_check_loses_admission_after_choice_is_withdrawn(tmp_path):
    path=tmp_path/'admission.db'
    with TestClient(create_app(path)) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        pid,plan,_=prepare_numeric(client)
    store=ResearchStore(path)
    try:
        run=store.start_run(pid,plan['id'],'queued-before-park')
        assert run['state']=='queued'
        store.decide(pid,plan['candidate_id'],{'action':'park','reason':'Withdraw the exploratory selection'})
        assert store.execute(run['id'])=='failed'
        assert store.run(pid,run['id'])['result'] is None
        assert store.revisit_workspace(pid)['findings']==[]
    finally:
        store.close()
