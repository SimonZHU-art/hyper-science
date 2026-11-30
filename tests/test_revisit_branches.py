import io
import json
import subprocess
import sys
import zipfile

import httpx
import pytest
from fastapi.testclient import TestClient

from app.crossover.engine import DiscoveryEngine
from app.exporting import export_asset
from app.main import create_app
from app.serialization import canonical
from app.store import ResearchStore
from test_active_crossover import BRIEF, CATALOG, CONFIG, FRAME, model, prepare, public_search


QUOTE='Private trial notes establish that synchronized sensors were available.'
CHANGED={**FRAME,'assumptions':'Synchronized component measurements are available for the intervention window.'}
REASON='The changed observation window permits a synchronized control.'


def prepare_revisit(store,project,run_id):
    first=DiscoveryEngine(store,project,run_id,model,public_search,lambda:CATALOG).run()
    candidate=store.candidates(project)[0]
    store.decide(project,candidate['id'],{'action':'reject','reason':'Observations were not synchronized',
                                         'revisit_when':'Repeat with synchronized sensors'})
    source=store.ingest(project,'local-observation.txt',QUOTE.encode(),rights='Internal research record')
    task=next(task for task in store.revisit_workspace(project)['tasks'] if task.get('source_id')==source['id'])
    return first,candidate,source,task


def test_revisit_branch_round_binds_history_and_exports_replayable_receipt(tmp_path,monkeypatch):
    store,project,run_id=prepare(tmp_path)
    first,candidate,source,task=prepare_revisit(store,project,run_id)
    try:
        with pytest.raises(ValueError,match='登记新分支'):
            store.start_discovery(project,CONFIG,'unresolved',revisit_task_id=task['id'])
        store.confirm_frame(project,{**FRAME,'domain':'Renamed heading'},True)
        with pytest.raises(ValueError,match='修改有效研究条件'):
            store.resolve_revisit(project,task['id'],{'outcome':'new_branch','reason':REASON})
        store.confirm_frame(project,CHANGED,True)
        resolved=store.resolve_revisit(project,task['id'],{'outcome':'new_branch','reason':REASON})
        task=next(row for row in resolved['tasks'] if row['id']==task['id'])
        assert store.candidate(project,candidate['id'])['decision']=='reject'
        assert store.discovery(project,run_id)['sha256']==first['sha256']
        other=store.create_project(BRIEF)['project']['id']
        store.confirm_frame(other,FRAME,True)
        with pytest.raises(KeyError,match='复核任务不存在'):
            store.start_discovery(other,CONFIG,'other-project',revisit_task_id=task['id'])
    finally:
        store.close()

    def guarded_model(schema,prompt,payload,tokens):
        assert QUOTE not in canonical(payload) and task['id'] not in canonical(payload)
        return model(schema,prompt,payload,tokens)

    monkeypatch.setattr('app.main.DiscoveryEngine',lambda store,pid,rid,**kwargs:
        DiscoveryEngine(store,pid,rid,guarded_model,public_search,lambda:CATALOG))
    monkeypatch.setenv('HYPER_SCIENCE_MODEL_BASE_URL','http://127.0.0.1:8989/v1')
    monkeypatch.setenv('HYPER_SCIENCE_MODEL','branch-fixture')
    monkeypatch.setenv('HYPER_SCIENCE_MODEL_API_KEY','fixture-key')
    with TestClient(create_app(tmp_path/'lab.db')) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        endpoint=f'/api/projects/{project}/discoveries'
        headers={'Idempotency-Key':'branch-request'}
        body={**CONFIG,'revisit_task_id':task['id']}
        assert client.post(endpoint,headers=headers,json={**body,'consent_to_external_discovery':False}).status_code==422
        branch_run=client.post(endpoint,headers=headers,json=body).raise_for_status().json()
        receipt=branch_run['input']['revisit_branch']
        assert receipt['original_candidate_id']==candidate['id']
        assert receipt['original_discovery_id']==run_id and receipt['original_decision']=='reject'
        assert receipt['frame_id']==task['resolution']['branch_frame_id'] and receipt['reason']==REASON
        assert receipt['evidence']['source_id']==source['id'] and receipt['evidence']['source_sha256']==source['sha256']
        assert QUOTE not in canonical(receipt)
        assert receipt['changes']['fields']==['assumptions']
        assert client.post(endpoint,headers=headers,json=body).raise_for_status().json()['id']==branch_run['id']
        assert client.post(endpoint,headers=headers,json=CONFIG).status_code==422

    with_store=ResearchStore(tmp_path/'lab.db')
    try:
        result=with_store.discovery(project,branch_run['id'])
        assert result['state']=='completed' and result['result']['counts']['candidates']==1
        assert result['input']['revisit_branch']==receipt
        assert with_store.discovery_history(project)[0]['revisit_task_id']==task['id']
        asset=with_store.save_discovery_asset(project,result['id'],{
            'title':'Branch workflow fixture','note':'','candidate_id':result['result']['published_candidate_ids'][0]})
        path=tmp_path/'branch-package'
        with zipfile.ZipFile(io.BytesIO(export_asset(with_store,project,asset['id']))) as archive:
            archive.extractall(path)
        replay=subprocess.run([sys.executable,'recheck.py'],cwd=path,capture_output=True,timeout=25)
        assert replay.returncode==0,replay.stderr
        assert json.loads(replay.stdout)['revisit_branch_verified']
        with_store.confirm_frame(project,{**CHANGED,'assumptions':'A different observation window and control are required.'},True)
        with pytest.raises(ValueError,match='结构已换版'):
            with_store.start_discovery(project,CONFIG,'old-branch',revisit_task_id=task['id'])
        assert with_store.asset(project,asset['id'])['sha256']==asset['sha256']
    finally:
        with_store.close()


def test_branch_material_exclusion_checked_before_worker_publish_and_selection(tmp_path):
    store,project,run_id=prepare(tmp_path)
    try:
        _,original,source,task=prepare_revisit(store,project,run_id)
        store.confirm_frame(project,CHANGED,True)
        store.resolve_revisit(project,task['id'],{'outcome':'new_branch','reason':REASON})

        def start(key):
            return store.start_discovery(project,CONFIG,key,revisit_task_id=task['id'])['id']

        def review(action):
            current=store.evidence_review(project,source['id'])
            store.review_evidence(project,source['id'],None,{
                'action':action,'reason':'Review branch evidence access','expected_seq':current['seq']})

        queued=start('queued')
        review('exclude')
        assert not store.claim_discovery(project,queued)
        blocked=store.discovery(project,queued)
        assert blocked['state']=='failed' and '复核材料已排除' in blocked['error'] and not blocked['checkpoints']
        with pytest.raises(ValueError,match='复核材料已排除'):
            start('new-after-exclusion')

        review('include')
        running=start('running')

        def withdraw_in_flight(schema,prompt,payload,tokens):
            if schema.__name__=='Synthesis':
                review('exclude')
            return model(schema,prompt,payload,tokens)

        stale=DiscoveryEngine(store,project,running,withdraw_in_flight,public_search,lambda:CATALOG).run()
        assert stale['state']=='stale' and stale['result']['published_candidate_ids']==[]
        assert '复核材料已排除' in stale['error']
        review('include')
        completed=DiscoveryEngine(store,project,start('completed'),model,public_search,lambda:CATALOG).run()
        new=store.candidate(project,completed['result']['published_candidate_ids'][0])
        review('exclude')
        with pytest.raises(ValueError,match='分支引用的复核材料已排除'):
            store.decide(project,new['id'],{'action':'adopt','reason':'Explore the branch'})
        assert store.selection_assessment(project,new)['gate']=='blocked'
        assert any(row['kind']=='source_excluded' and row['candidate_id']==new['id']
                   for row in store.revisit_workspace(project)['tasks'])
        assert store.candidate(project,original['id'])['decision']=='reject'
    finally:
        store.close()


def test_continuing_partial_branch_keeps_its_receipt_and_budget(tmp_path):
    store,project,run_id=prepare(tmp_path)
    try:
        _,_,_,task=prepare_revisit(store,project,run_id)
        store.confirm_frame(project,CHANGED,True)
        store.resolve_revisit(project,task['id'],{'outcome':'new_branch','reason':REASON})
        first=store.start_discovery(project,CONFIG,'branch-original',revisit_task_id=task['id'])

        def interrupted(schema,prompt,payload,tokens):
            if schema.__name__=='Synthesis':
                raise httpx.ReadTimeout('Fixture interruption')
            return model(schema,prompt,payload,tokens)

        partial=DiscoveryEngine(store,project,first['id'],interrupted,public_search,lambda:CATALOG).run()
        assert partial['result']['stop_reason']=='external_or_contract_failure'
        config={**CONFIG,'continue_from':first['id']}
        with pytest.raises(ValueError,match='原轮次登记的复核分支'):
            store.start_discovery(project,config,'rebind',revisit_task_id='a'*32)
        next_round=store.start_discovery(project,config,'branch-resume')
        assert next_round['input']['revisit_branch']==first['input']['revisit_branch']
        assert store.discovery_history(project)[0]['revisit_task_id']==task['id']
        completed=DiscoveryEngine(store,project,next_round['id'],model,public_search,lambda:CATALOG).run()
        assert completed['state']=='completed' and completed['result']['counts']['candidates']==1
        assert completed['result']['continuation']['parent_id']==first['id']
        calls=completed['result']['model_calls']
        assert calls[:len(partial['result']['model_calls'])]==partial['result']['model_calls']
        assert len(calls)<=CONFIG['model_call_budget']
    finally:
        store.close()
