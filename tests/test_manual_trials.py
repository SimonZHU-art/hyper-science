import io
import hashlib
import json
import subprocess
import sys
import zipfile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from app.main import create_app
from app.crossover.trial_result import trial_maturity
from test_authority import prepare_review, proof_and_plan, register
from test_study_workspace import build


SPECIFICATION={'prediction_index':0,'unit':'score','minimum_effect':0.5,'minimum_samples':2,
               'max_compute_hours':0.35,'max_equipment_hours':0.2}


def authorize(client,pid,candidate):
    base,proof=proof_and_plan(client,pid,candidate,trial_specification=SPECIFICATION)
    project=f'/api/projects/{pid}'
    expert_key=Ed25519PrivateKey.generate()
    expert=register(client,project,expert_key,'Domain Reviewer')
    entry=prepare_review(client,base,expert,proof).raise_for_status().json()['reviews'][0]
    signature=expert_key.sign(entry['canonical_payload'].encode()).hex()
    client.post(base+'/authority/signatures',json={'request_id':entry['id'],'signature':signature}).raise_for_status()
    client.post(base+'/decision',json={'action':'adopt','reason':'Reviewers accepted the frozen fixture scope'}).raise_for_status()
    scope=client.get(base+'/authority').raise_for_status().json()['summary']['scope_sha256']
    grant=client.post(base+'/authority/grants',json={'expected_scope':scope,'maximum_hours':2,'valid_for_days':1,
        'reason':'Reserve time for the minimal trial and independent comparison','confirm_manual_validation':True}).raise_for_status().json()
    return base,project,expert,grant['summary']['authorization_id']


def admit(client,path,grant,batch='batch-A',hours=0.5,**kwargs):
    return client.post(path,json={'authorization_id':grant,'batch':batch,'reserved_hours':hours,'scenario':'pilot',**kwargs})


def log_for(row,values,**kwargs):
    return {'protocol':'hyper-science-manual-trial-v1','trial_id':row['id'],
            'study_sha256':row['admission']['setup']['study_sha256'],'unit':'score',
            'groups':{'intervention':values,'baseline':[2,2.2]},'elapsed_hours':0.25,
            'compute_hours':0.1,'equipment_hours':0.1,
            'target_context':'Held-out set A from the approved population.',
            'conditions':'Matched within the randomized reference design.',**kwargs}


def source_log(client,project,log):
    return client.post(project+'/sources',files={'file':('instrument.txt',json.dumps(log),'text/plain')},
                       data={'rights':'scoped trial fixture'}).raise_for_status().json()


def record_trial(client,path,project,row,log):
    material=source_log(client,project,log)
    response=client.post(path+f'/{row["id"]}/observations',json={'source_id':material['id']})
    return response,material


def current_grades(client,project,cid):
    results=client.get(project+'/comparison').raise_for_status().json()['items']
    return next(entry['assessment'] for entry in results if entry['id']==cid)


def test_planned_manual_observations_grant_budget_repetition_and_export(tmp_path):
    store,pid,discovery=build(tmp_path)
    candidate=store.candidates(pid)[0]
    cid=candidate['id']
    store.close()
    with TestClient(create_app(tmp_path/'study.db')) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        root=f'/api/projects/{pid}/candidates/{cid}'
        assert admit(client,root+'/trials','f'*32).status_code==422
        root,project,expert,grant=authorize(client,pid,candidate)
        path=root+'/trials'
        initial=client.get(path).raise_for_status().json()
        assert initial['setup']['specification']==SPECIFICATION
        assert initial['remaining_hours']==2
        released=admit(client,path,grant,batch='cancelled-batch').raise_for_status().json()['records'][0]
        cancelled=client.post(path+f'/{released["id"]}/cancel',json={'reason':'The equipment booking changed'}).raise_for_status().json()
        assert cancelled['remaining_hours']==2
        primary=admit(client,path,grant).raise_for_status().json()['records'][0]
        assert admit(client,path,grant,hours=1.6).status_code==422
        invalid,_=record_trial(client,path,project,primary,log_for(primary,[0.4,0.6],unit='second'))
        assert invalid.status_code==422
        invalid,_=record_trial(client,path,project,primary,log_for(primary,[0.4,0.6],unit='SCORE'))
        assert invalid.status_code==422
        recorded,evidence=record_trial(client,path,project,primary,log_for(primary,[0.4,0.6]))
        first=recorded.raise_for_status().json()['records'][0]
        assert first['validated'] and first['result']['analysis']['outcome']=='supports_main'
        levels=current_grades(client,project,cid)
        assert levels['anchors']['testability']['level']==levels['anchors']['cost']['level']==3
        assert levels['anchors']['increment']['level']==1
        assert admit(client,path,grant,scenario='replication',operator_id=expert,reference_trial_id=first['id']).status_code==422
        pressure=admit(client,path,grant,batch='batch-pressure',scenario='pressure').raise_for_status().json()['records'][0]
        record_trial(client,path,project,pressure,log_for(pressure,[0.6,0.8],
            boundary_or_constraint='Under the full specified input load.'))[0].raise_for_status()
        assert current_grades(client,project,cid)['anchors']['cost']['level']==4
        key=Ed25519PrivateKey.generate()
        independent=register(client,project,key,'Independent Operator')
        args={'scenario':'replication','operator_id':independent,'reference_trial_id':first['id']}
        replication=admit(client,path,grant,batch='batch-independent',**args).raise_for_status().json()['records'][0]
        staged,source=record_trial(client,path,project,replication,log_for(replication,[0.7,0.9],
            target_context='Held-out set B acquired by the independent operator.'))
        pending=staged.raise_for_status().json()['records'][0]
        assert not pending['validated']
        signature_path=path+f'/{pending["id"]}/signature'
        assert client.post(signature_path,json={'signature':'00'*64}).status_code==422
        assert current_grades(client,project,cid)['anchors']['testability']['level']==3
        signed=key.sign(pending['statement'].encode()).hex()
        client.post(signature_path,json={'signature':signed}).raise_for_status()
        graded=current_grades(client,project,cid)
        assert graded['anchors']['testability']['level']==graded['anchors']['structure']['level']==4
        assert set(graded['anchors']['testability']['trial_ids'])=={first['id'],pending['id']}
        duplicate=admit(client,path,grant,batch='repeat-with-same-inputs',**args).raise_for_status().json()['records'][0]
        copied=record_trial(client,path,project,duplicate,log_for(duplicate,[0.6,0.4]))[0].raise_for_status().json()['records'][0]
        assert copied['result']['reuses_observations']
        copied_signature=key.sign(copied['statement'].encode()).hex()
        client.post(path+f'/{copied["id"]}/signature',json={'signature':copied_signature}).raise_for_status()
        assert set(current_grades(client,project,cid)['anchors']['testability']['trial_ids'])=={first['id'],pending['id']}
        export_path=project+f'/discoveries/{discovery["id"]}/assets'
        asset=client.post(export_path,json={'candidate_id':cid,'title':'Measured comparison fixture','note':''}).raise_for_status().json()
        assert len(asset['trials'])==5 and asset['experiment_status']=='manual_observations_recorded'
        bundle=client.get(project+f'/assets/{asset["id"]}/export').raise_for_status().content
        extraction=tmp_path/'research'
        with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
            original=archive.read('trials/'+first['id']+'.txt')
            assert hashlib.sha256(original).hexdigest()==evidence['sha256']
            archive.extractall(extraction)
        checked=subprocess.run([sys.executable,'recheck.py'],cwd=extraction,capture_output=True,timeout=30)
        assert checked.returncode==0,checked.stderr.decode(errors='replace')
        assert json.loads(checked.stdout)['trial_observations_replayed']==4
        client.post(project+f'/sources/{source["id"]}/review',json={'action':'exclude','reason':'The independent observation is unavailable'}).raise_for_status()
        assert current_grades(client,project,cid)['anchors']['structure']['level']==3
        assert client.get(project+f'/assets/{asset["id"]}').raise_for_status().json()['sha256']==asset['sha256']
        assert client.post(project+f'/sources/{evidence["id"]}/review',json={
            'action':'exclude','reason':'Pilot records are undergoing review'}).status_code==200


def test_increment_levels_require_reviewed_prior_work_and_a_separate_boundary_record():
    def evidence(identifier,scenario,outcome,context,conditions,reference=None):
        return {'id':identifier,'scope_sha256':'frozen','signature':'valid-test-fixture' if reference else None,
                'validated':True,'source_eligible':True,
                'admission':{'scenario':scenario,'batch':identifier,'reference_trial_id':reference,
                             'setup':{'specification':{'prediction_index':0}}},
                'result':{'within_authorization':True,'within_resource_limits':True,'analysis':{'outcome':outcome,
                    'comparisons':[{'group':'baseline','direction':'higher' if outcome=='supports_main' else 'unchanged'}]},
                          'log':{'target_context':context,'conditions':conditions}}}

    anchors={'increment':{'level':2},'structure':{'level':3}}
    first=evidence('initial','pilot','supports_main','original target','fixed conditions')
    repeated=evidence('independent','replication','supports_main','independent target','fixed conditions','initial')
    contrary=evidence('boundary','boundary','refutes_main','out-of-range target','changed conditions')
    assert 'increment' not in trial_maturity([first,repeated,contrary],'frozen',anchors,{'DN06':'unknown'})
    before=trial_maturity([first,repeated],'frozen',anchors,{'DN06':'met'})
    assert before['increment']['level']==3
    after=trial_maturity([first,repeated,contrary],'frozen',anchors,{'DN06':'met'})
    assert after['increment']['level']==4 and after['increment']['trial_ids']==['initial','independent','boundary']
    different_prediction=trial_maturity([first,repeated,contrary],'frozen',anchors,{'DN06':'met'},increment_predictions={1})
    assert 'increment' not in different_prediction and different_prediction['testability']['level']==4
    assert trial_maturity([first,repeated,contrary],'changed',anchors,{'DN06':'met'})=={}


def test_signed_trial_counterevidence_becomes_a_scoped_finding_and_replays(tmp_path):
    store,pid,discovery=build(tmp_path)
    candidate=store.candidates(pid)[0]
    cid=candidate['id']
    store.close()
    with TestClient(create_app(tmp_path/'study.db')) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        root,project,_,grant=authorize(client,pid,candidate)
        key=Ed25519PrivateKey.generate()
        operator=register(client,project,key,'Independent observer')
        path=root+'/trials'
        row=admit(client,path,grant,operator_id=operator).raise_for_status().json()['records'][0]
        recorded,source=record_trial(client,path,project,row,log_for(row,[2,2.2]))
        pending=recorded.raise_for_status().json()['records'][0]
        assert pending['result']['analysis']['outcome']=='supports_competing' and not pending['validated']
        assert client.get(project+'/revisit').json()['findings']==[]
        signature=key.sign(pending['statement'].encode()).hex()
        signed=client.post(path+f'/{row["id"]}/signature',json={'signature':signature}).raise_for_status().json()['records'][0]
        findings=client.get(project+'/revisit').raise_for_status().json()['findings']
        assert len(findings)==1
        finding=findings[0]
        assert finding['kind']=='trial' and finding['trial_id']==row['id'] and finding['evidence_eligible']
        assert finding['evidence']['result_sha256']==signed['record_sha256']
        assert finding['conditions']['target_context']==pending['result']['log']['target_context']
        assert finding['same_conditions'] is False
        assert current_grades(client,project,cid)['gate']=='manual_authorized'

        export=project+f'/discoveries/{discovery["id"]}/assets'
        contents={'candidate_id':cid,'title':'Frozen trial counterevidence','note':''}
        saved=client.post(export,json=contents).raise_for_status().json()
        assert saved['negative_findings'][0]['sha256']==finding['sha256']
        destination=tmp_path/'portable-finding'
        bundle=client.get(project+f'/assets/{saved["id"]}/export').raise_for_status().content
        with zipfile.ZipFile(io.BytesIO(bundle)) as archive:
            archive.extractall(destination)
        checked=subprocess.run([sys.executable,'recheck.py'],cwd=destination,capture_output=True,timeout=25)
        assert checked.returncode==0,checked.stderr.decode(errors='replace')
        assert json.loads(checked.stdout)['negative_findings_verified']==1

        client.post(project+f'/sources/{source["id"]}/review',json={'action':'exclude','reason':'Raw observation withdrawn.'}).raise_for_status()
        snapshot=client.get(project+'/revisit').raise_for_status().json()['findings'][0]
        assert snapshot['sha256']==finding['sha256'] and not snapshot['evidence_eligible']
        newer=client.post(export,json=contents).raise_for_status().json()
        assert newer['id']!=saved['id'] and not newer['negative_findings'][0]['evidence_eligible']
        assert client.get(project+f'/assets/{saved["id"]}').json()['negative_findings'][0]['evidence_eligible']
