import io
import json
import subprocess
import sys
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.crossover.boundaries import check_units
from app.crossover.engine import DiscoveryEngine
from app.crossover.transfer_contracts import TransferRevision
from app.exporting import export_asset
from app.main import create_app
from test_active_crossover import CATALOG, model, prepare, public_search
from test_batched_exploration import prepare as prepare_batch, rich_model, rich_search


def test_units_keep_known_conflicts_separate_from_unknown_scale():
    compatible={'mode':'same_dimension','source_unit':'volt','target_unit':'millivolt'}
    assert check_units(compatible)==('met','compatible_units')
    assert check_units({**compatible,'target_unit':'second'})==('not_met','incompatible_dimensions')
    normalized={'mode':'nondimensional','source_unit':'volt','target_unit':'pascal',
                'source_scale':{'unit':'volt','value':1},'target_scale':{'unit':'pascal','value':100}}
    assert check_units(normalized)==('met','valid_normalizers')
    assert check_units({**normalized,'target_scale':None})==('unknown','normalizer_missing')
    assert check_units({**normalized,'target_scale':{'unit':'second','value':100}})==('not_met','invalid_normalizer')
    assert check_units({**normalized,'source_scale':{'unit':'volt','value':0}})==('not_met','invalid_normalizer')


def test_revision_gate_and_candidate_package_keep_original_intact(tmp_path):
    store,pid,rid=prepare(tmp_path)
    try:
        run=DiscoveryEngine(store,pid,rid,model,public_search,lambda:CATALOG).run()
        candidate=store.candidates(pid)[0];cid=candidate['id']
        store.decide(pid,cid,{'action':'adopt','reason':'Prepare an exploratory design'})
        export={'title':'Independent candidate package','note':'Fixture','candidate_id':cid}
        before=store.save_discovery_asset(pid,rid,export)
        version=store.revise_transfer(pid,cid,TransferRevision(expected_version=1,reason='Recheck the direction',
            relation_changes={'R1':{'target_direction':'inhibits','rationale':'Competing signs must remain explicit'}}).model_dump())
        assert version['current']['version']==2 and version['history'][1]['version']==1
        assert version['assessment']['rules']['DN02']=='not_met' and not version['assessment']['auto_execute']
        assert store.candidate(pid,cid)['decision']=='undecided'
        with pytest.raises(ValueError,match='明确冲突'):
            store.decide(pid,cid,{'action':'adopt','reason':'This direction cannot be adopted'})
        after=store.save_discovery_asset(pid,rid,export)
        assert before['id']!=after['id'] and before['candidates'][0]['proposal']['relations'][0]['target_direction']=='promotes'
        assert after['transfer']['history'][0]['proposal']['relations'][0]['target_direction']=='inhibits'
        assert store.discovery(pid,rid)['sha256']==run['sha256']
        with zipfile.ZipFile(io.BytesIO(export_asset(store,pid,after['id']))) as bundle:
            path=tmp_path/'offline';bundle.extractall(path)
        result=subprocess.run([sys.executable,'recheck.py'],cwd=path,capture_output=True,timeout=25)
        assert result.returncode==0,result.stderr.decode(errors='replace')
        counts=json.loads(result.stdout)
        assert counts['judgments_replayed']==counts['transfer_assessments_replayed']==1
    finally:
        store.close()


def test_known_review_requires_anchor_and_survives_wording_only_revision(tmp_path):
    store,pid,rid=prepare(tmp_path)
    try:
        DiscoveryEngine(store,pid,rid,model,public_search,lambda:CATALOG).run()
        cid=store.candidates(pid)[0]['id']
        item=store.ingest(pid,'observation.txt',b'The target measurement cannot isolate the component effect.',rights='fixture')
        primary={'source_id':item['id'],'locator':item['pages'][0]['locator'],
                 'scope':'project_material','quote':'The target measurement cannot isolate the component effect.'}
        statement={'expected_version':1,'kind':'method','subject':'measurement','verdict':'not_met',
                   'reason':'The proposed measure confounds the two processes'}
    finally:
        store.close()
    with TestClient(create_app(tmp_path/'lab.db')) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        path=f'/api/projects/{pid}/candidates/{cid}/transfer'
        assert client.post(path+'/reviews',json=statement).status_code==422
        assert client.post(path+'/reviews',json={**statement,'evidence':{**primary,'locator':'page 900'}}).status_code==422
        current=client.post(path+'/reviews',json={**statement,'evidence':primary}).raise_for_status().json()
        assert current['assessment']['rules']['DN04']=='not_met'
        review=current['reviews'][0]
        revised=client.post(path+'/versions',json={'expected_version':1,'reason':'Clarify the rationale and retain the same conditions'}).raise_for_status().json()
        assert revised['assessment']['rules']['DN04']=='not_met' and review['id'] in revised['active_review_ids']
        assert client.post(path+'/reviews',json={**statement,'expected_version':2,'verdict':'met','evidence':primary,
            'supersedes':review['id']}).status_code==422
        proof=client.post(f'/api/projects/{pid}/sources',files={'file':('controlled.txt',
            'A synchronized observation now identifies the component effect.','text/plain')},
            data={'rights':'local research fixture'}).raise_for_status().json()
        renewed={**primary,'source_id':proof['id'],'locator':proof['pages'][0]['locator'],
                 'quote':'A synchronized observation now identifies the component effect.'}
        saved=client.post(path+'/reviews',json={**statement,'expected_version':2,'verdict':'met','evidence':renewed,
            'reason':'Synchronized measurements repair the issue','supersedes':review['id']}).raise_for_status().json()
        assert saved['assessment']['methods']['measurement']['status']=='met'
        assert not saved['assessment']['auto_execute'] and saved['assessment']['domain_review']=='not_run'


def test_combination_validates_roles_and_records_conflicting_directions(tmp_path):
    store,pid,rid=prepare_batch(tmp_path,candidate_budget=2)
    try:
        DiscoveryEngine(store,pid,rid,rich_model,rich_search,lambda:CATALOG).run()
        a,b=store.candidates(pid)
        link={'source':a['id'],'target':b['id'],'source_role':'T1','target_role':'T2','relationship':'The first component supplies a controlled input to the second.'}
        spec={'expected_version':1,'reason':'Compare interaction',
              'relation_changes':{'R1':{'target_direction':'inhibits','rationale':'Record an opposing direction for this interaction.'}},
              'composition':{'components':[{'candidate_id':b['id'],'version':1}],
                  'interfaces':[{**link,'target_role':'unknown-role'}],'assumptions':['Conditions apply on the same interval.'],
                  'conflict_notes':'Two mapped mechanisms make opposing directional claims.'}}
        with pytest.raises(ValueError,match='已登记的目标角色'):
            store.revise_transfer(pid,a['id'],TransferRevision.model_validate(spec).model_dump())
        spec['composition']['interfaces']=[link]
        revised=store.revise_transfer(pid,a['id'],TransferRevision.model_validate(spec).model_dump())
        combination=revised['current']['composition']
        assert len(combination['components'])==2 and combination['interfaces'][0]['target_label']
        assert combination['conflicts'][0]['directions']==['inhibits','promotes']
        assert revised['assessment']['methods']['mechanism_conflict']['status']=='not_met'
    finally:
        store.close()
