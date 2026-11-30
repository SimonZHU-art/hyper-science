import json

import pytest
from fastapi.testclient import TestClient

from app.crossover.decision_memory import mapping_signature, structural_scope_signature, with_failure_origin
from app.crossover.engine import DiscoveryEngine
from app.main import create_app
from app.serialization import canonical, digest
from app.store import ResearchStore
from test_active_crossover import CATALOG, CONFIG, model, prepare, public_search
from test_joint_design import combine, seed


def record(store,project,candidate):
    quote='The controlled comparison did not show the predicted change.'
    evidence=store.ingest(project,'contrast.txt',quote.encode(),'local evaluation fixture')
    board=store.record_manual_negative(project,{'candidate_id':candidate['id'],'source_id':evidence['id'],
       'locator':evidence['pages'][0]['locator'],'quote':quote,'reason':'The planned contrast did not recur.',
       'conditions':'Same frozen comparison conditions recorded in the plan.',
       'revisit_when':'Independent measurements become available.','same_conditions':True,'useful_example':True})
    return board['findings'][0],evidence


def test_combination_negative_scope_does_not_block_a_single_component(tmp_path):
    db=tmp_path/'combination.db'
    pid,_,primary,secondary=seed(db)
    root=f'/api/projects/{pid}/candidates/{primary["id"]}'
    with TestClient(create_app(db)) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        combine(client,root,primary,secondary)
    store=ResearchStore(db)
    try:
        combined=store.candidate(pid,primary['id'])
        frame=store.frame(pid)
        original=mapping_signature(primary)
        identifier=mapping_signature(combined)
        assert original!=identifier and structural_scope_signature(primary)!=structural_scope_signature(combined)
        finding,_=record(store,pid,combined)
        assert set(store.negative_signatures(pid,frame))=={identifier}

        # Recreate the previous stored schema and collision using only fixture data.
        row=store.db.execute('SELECT payload FROM research_negative_findings WHERE id=?',(finding['id'],)).fetchone()
        legacy=json.loads(row['payload'])
        legacy.pop('signature_version')
        legacy.pop('related_profile')
        legacy.update(signature=original,structural_scope=structural_scope_signature(primary))
        with store.lab.tx():
            store.db.execute('UPDATE research_negative_findings SET payload=?,sha256=? WHERE id=?',
                             (canonical(legacy),digest(legacy),finding['id']))
        assert set(store.negative_signatures(pid,frame))=={identifier}
        assert store.revisit_workspace(pid)['findings'][0]['sha256']==digest(legacy)
    finally:
        store.close()
    with TestClient(create_app(db)) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        assert client.post(root+'/decision',json={'action':'adopt','reason':'Try the same joint scope'}).status_code==422
        client.post(root+'/transfer/versions',json={'expected_version':2,'reason':'Evaluate the component by itself',
                   'clear_composition':True}).raise_for_status()
        client.post(root+'/decision',json={'action':'adopt','reason':'Observe the isolated component'}).raise_for_status()


@pytest.mark.parametrize('linked',[False,True])
def test_cross_language_negative_recall_is_auditable_and_source_exclusion_reopens_gate(tmp_path,monkeypatch,linked):
    store,project,run_id=prepare(tmp_path)
    received=[]
    try:
        DiscoveryEngine(store,project,run_id,model,public_search,lambda:CATALOG).run()
        previous=store.candidates(project)[0]
        finding,evidence=record(store,project,previous)
        origin=store._frozen_public_sources(project,run_id)[previous['native_mechanism']['source_id']]

        def search(query,limit,field_id=None):
            rows,attempts=public_search(query,limit,field_id)
            if linked:
                for item in rows:
                    if item['doi']==origin['doi']:
                        item.update(doi='10.5555/linked-publication',
                                    version_links=[{'relation':'is-version-of','doi':origin['doi']}])
            return rows,attempts

        def vector(query,documents):
            received.extend(documents)
            return [0.91]*len(documents),{'status':'completed','model':'controlled-multilingual-fixture','revision':'fixture'}

        monkeypatch.setattr('app.crossover.assets.semantic_scores',vector)

        def translated(schema,prompt,payload,tokens):
            assert 'related_profile' not in json.dumps(payload)
            output=model(schema,prompt,payload,tokens)
            if schema.__name__=='Synthesis':
                item=output['data']['candidates'][0]
                item.update(title='Testing redundancy under fixed conditions',
                    hypothesis='Joint and separate component perturbations may distinguish redundancy from compensation.',
                    conditions=['Observability is held fixed and interventions have comparison groups.'])
            return output

        def repeat(key):
            run=store.start_discovery(project,CONFIG,key)
            return DiscoveryEngine(store,project,run['id'],translated,search,lambda:CATALOG).run()

        translated_run=repeat('translation')
        item=store.candidate(project,translated_run['result']['published_candidate_ids'][0])
        assert received and item['possible_negative_repeat']['finding_id']==finding['id']
        assert item['possible_negative_repeat']['match']=='semantic_review'
        assert item['possible_negative_repeat']['source_relation']==('linked_publication_versions' if linked else 'same_publication')
        assert item['possible_negative_repeat']['condition_similarity']==0.91
        assert store.selection_assessment(project,item)['gate']!='blocked'

        store.review_evidence(project,evidence['id'],None,{'action':'exclude','reason':'The recorded trial cannot be checked'})
        assert mapping_signature(previous) not in store.negative_signatures(project,store.frame(project))
        assert store.semantic_failure_history(project)==[]
        assert not store.candidate(project,item['id']).get('possible_negative_repeat')
        assert store.revisit_workspace(project)['findings'][0]['sha256']==finding['sha256']
    finally:
        store.close()


def test_legacy_failure_cannot_be_recommended_after_native_title_changes(tmp_path):
    store,project,run_id=prepare(tmp_path)
    try:
        DiscoveryEngine(store,project,run_id,model,public_search,lambda:CATALOG).run()
        previous=store.candidates(project)[0]
        finding,_=record(store,project,previous)
        legacy={key:value for key,value in finding.items() if key not in ('id','sha256','created','evidence_eligible')}
        decoded=store.db.execute('SELECT payload FROM research_candidates WHERE id=?',(previous['id'],)).fetchone()
        old=json.loads(decoded['payload'])
        old['native_mechanism'].pop('origin_fingerprint')
        indexed=with_failure_origin(old,{'provider':'OpenAlex','url':'https://openalex.org/W5000000000'})
        assert indexed['native_mechanism']['origin_fingerprint']
        assert with_failure_origin(old,{'provider':'OpenAlex','url':'https://openalex.org/'}) is old
        legacy.update(signature_version=2,signature=mapping_signature(old),structural_scope=structural_scope_signature(old))
        sha=digest(legacy)
        with store.lab.tx():
            store.db.execute('UPDATE research_candidates SET payload=? WHERE id=?',(canonical(old),previous['id']))
            store.db.execute('UPDATE research_negative_findings SET payload=?,sha256=? WHERE id=?',
                             (canonical(legacy),sha,finding['id']))

        def renamed(schema,prompt,payload,tokens):
            output=model(schema,prompt,payload,tokens)
            if schema.__name__=='NativeSet':
                output['data']['mechanisms'][0]['title']='Renamed but unchanged source mechanism'
            return output

        rerun=store.start_discovery(project,CONFIG,'same-anchor-new-title')
        finished=DiscoveryEngine(store,project,rerun['id'],renamed,public_search,lambda:CATALOG).run()['result']
        assert finished['native_mechanisms'][0]['native_id']!=previous['native_mechanism']['native_id']
        assert finished['published_candidate_ids']==[]
        assert finished['rejected'][0]['prior_decision']['finding_id']==finding['id']
        assert store.revisit_workspace(project)['findings'][0]['sha256']==sha
    finally:
        store.close()
