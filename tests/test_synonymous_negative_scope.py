from copy import deepcopy
import io
import json
import subprocess
import sys
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.crossover.decision_memory import FAILURE_SIGNATURE_VERSION, mapping_signature
from app.crossover.engine import DiscoveryEngine
from app.crossover.revisit import effective_frame
from app.exporting import export_asset
from app.main import create_app
from app.serialization import canonical, digest
from app.store import ResearchStore
from test_active_crossover import BRIEF, CATALOG, CONFIG, model, public_search
from test_composition_roles import synonymous_frame
from test_failure_scope import record


def role_frame():
    frame=synonymous_frame()
    frame['observables'].append('校准预测输出')
    frame['review_items'].append({'id':'alternative','kind':'observable','label':'校准预测输出','basis':'unknown',
                                 'target_term':'校准预测输出','target_type':'observable','unit':'dimensionless'})
    return frame


def discover(store,project,key,*,aliases=False):
    run=store.start_discovery(project,CONFIG,key)

    def adapter(schema,prompt,payload,tokens):
        output=model(schema,prompt,payload,tokens)
        assert 'PRIVATE_ROLE_SYNONYM' not in json.dumps(payload)
        if aliases and schema.__name__=='Synthesis':
            proposal=output['data']['candidates'][0]
            proposal['entity_choices']['E1']['target_label']='ATTENTION HEAD'
            proposal['entity_choices']['E2']['target_label']='prediction score'
            proposal['title']='Translated title with the same conditional proposal'
        return output

    return DiscoveryEngine(store,project,run['id'],adapter,public_search,lambda:CATALOG).run()


@pytest.mark.parametrize('legacy',[False,True])
def test_same_study_roles_recover_negative_across_runs_and_keep_frozen_evidence(tmp_path,legacy):
    db=tmp_path/'study.db'
    store=ResearchStore(db)
    try:
        project=store.create_project(BRIEF)['project']['id']
        frame=role_frame()
        store.confirm_frame(project,frame,True)
        original_frame=store.frame(project)
        first=discover(store,project,'canonical')
        second=discover(store,project,'alternate-labels',aliases=True)
        canonical_candidate,alias_candidate=[
            store.candidate(project,run['result']['published_candidate_ids'][0]) for run in (first,second)]
        assert mapping_signature(canonical_candidate)!=mapping_signature(alias_candidate)
        assert mapping_signature(canonical_candidate,original_frame)==mapping_signature(alias_candidate,original_frame)
        finding,evidence=record(store,project,alias_candidate)
        assert finding['signature_version']==FAILURE_SIGNATURE_VERSION
        finding_hash=finding['sha256']
        if legacy:
            row=store.db.execute('SELECT payload FROM research_negative_findings WHERE id=?',(finding['id'],)).fetchone()
            old=json.loads(row['payload'])
            old.update(signature_version=3,signature=mapping_signature(alias_candidate))
            finding_hash=digest(old)
            with store.lab.tx():
                store.db.execute('UPDATE research_negative_findings SET payload=?,sha256=? WHERE id=?',
                                 (canonical(old),finding_hash,finding['id']))
        asset=store.save_discovery_asset(project,second['id'],{'title':'Original finding and exact scope',
            'note':'Preserve the original evidence and role labels','candidate_id':alias_candidate['id']})
        assert store.selection_assessment(project,canonical_candidate)['negative_match']['finding_id']==finding['id']
        assert all(row['negative_match']['finding_id']==finding['id'] for row in store.detail(project)['candidates'])

        same=discover(store,project,'repeat-in-same-scope',aliases=True)
        assert same['result']['published_candidate_ids']==[]
        assert same['result']['rejected'][0]['prior_decision']['finding_id']==finding['id']
        assert same['result']['recommendations']['candidate_ids']==[]

        # The glossary is re-confirmed, but adding another spelling alone does
        # not change the experiment or give the rejected candidate a new scope.
        extra=deepcopy(frame)
        extra['review_items'][0]['target_aliases'].append('attention sublayer')
        store.confirm_frame(project,extra,True)
        assert effective_frame(store.frame(project))==effective_frame(original_frame)
        equivalent=discover(store,project,'equivalent-frame')
        assert equivalent['result']['published_candidate_ids']==[]

        # The same words permitted by a later glossary can refer to a genuinely
        # different previously registered observable. Use the archived binding.
        reassigned=deepcopy(frame)
        reassigned['review_items'][1]['target_aliases']=[]
        reassigned['review_items'][2]['target_aliases']=['prediction score']
        store.confirm_frame(project,reassigned,True)
        assert effective_frame(store.frame(project))==effective_frame(original_frame)
        distinct=discover(store,project,'different-role',aliases=True)
        distinct_candidate=store.candidate(project,distinct['result']['published_candidate_ids'][0])
        assert not store.matching_negative(project,distinct_candidate)
        assert distinct_candidate['transfer_assessment']['frame_binding']['roles']['T2']['item_id']=='alternative'

        edited={**frame,'assumptions':'The comparison is now conducted on an independent held-out task distribution.'}
        store.confirm_frame(project,edited,True)
        board=store.revisit_workspace(project)
        task=next(item for item in board['tasks'] if item['candidate_id']==alias_candidate['id'] and item['kind']=='conditions_changed')
        result=store.resolve_revisit(project,task['id'],{'outcome':'new_branch','reason':'Test a different target distribution'})
        registered=next(item['resolution'] for item in result['tasks'] if item['id']==task['id'])
        assert registered['branch_frame_id']==store.frame(project)['id']
        assert registered['changes']['fields']==['assumptions']
        branch=discover(store,project,'different-boundary',aliases=True)
        assert branch['result']['published_candidate_ids']

        store.review_evidence(project,evidence['id'],None,{'action':'exclude','reason':'The original trial log needs rechecking'})
        assert not store.matching_negative(project,canonical_candidate,original_frame)
        assert store.revisit_workspace(project)['findings'][0]['sha256']==finding_hash
        assert store.asset(project,asset['id'])['sha256']==asset['sha256']
        assert store.asset(project,asset['id'])['negative_findings'][0]['evidence_eligible']
        if not legacy:
            target=tmp_path/'archived'
            with zipfile.ZipFile(io.BytesIO(export_asset(store,project,asset['id']))) as bundle:
                bundle.extractall(target)
            checked=subprocess.run([sys.executable,'recheck.py'],cwd=target,capture_output=True,timeout=25)
            assert checked.returncode==0,checked.stderr.decode(errors='replace')
            assert json.loads(checked.stdout)['negative_findings_verified']==1
    finally:
        store.close()


def test_published_synonymous_candidate_decision_remains_blocked_until_evidence_is_excluded(tmp_path):
    db=tmp_path/'visible.db'
    store=ResearchStore(db)
    try:
        project=store.create_project(BRIEF)['project']['id']
        store.confirm_frame(project,role_frame(),True)
        original=discover(store,project,'original')['result']['published_candidate_ids'][0]
        twin=discover(store,project,'alternative-spelling',aliases=True)['result']['published_candidate_ids'][0]
        finding,evidence=record(store,project,store.candidate(project,original))
    finally:
        store.close()

    with TestClient(create_app(db)) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        base=f'/api/projects/{project}'
        decision=base+f'/candidates/{twin}/decision'
        body={'action':'adopt','reason':'Review a proposed experiment for exploration'}
        detail=client.get(base).raise_for_status().json()
        assert next(row for row in detail['candidates'] if row['id']==twin)['negative_match']['finding_id']==finding['id']
        assert client.post(decision,json=body).status_code==422
        client.post(base+f'/sources/{evidence["id"]}/review',json={
            'action':'exclude','reason':'This observation must be checked again'}).raise_for_status()
        detail=client.get(base).raise_for_status().json()
        assert not any(row.get('negative_match') for row in detail['candidates'])
        assert any(task['candidate_id']==original for task in client.get(base+'/revisit').json()['tasks'])
        client.post(decision,json=body).raise_for_status()
