from fastapi.testclient import TestClient

from app.crossover.engine import DiscoveryEngine
from app.main import create_app
from app.serialization import digest
from app.store import ResearchStore
from test_active_crossover import BRIEF, CATALOG, CONFIG, FRAME, model
from test_batched_exploration import rich_model
from test_prior_contrasts import import_article, indexed_search


def test_new_material_only_creates_a_located_task_for_relevant_candidates(tmp_path):
    db=tmp_path/'material.db'
    store=ResearchStore(db)
    try:
        project=store.create_project(BRIEF)['project']['id']
        store.confirm_frame(project,FRAME,True)
        run=store.start_discovery(project,CONFIG,'material-test')
        discovery=DiscoveryEngine(store,project,run['id'],rich_model,indexed_search,lambda:CATALOG).run()
        first,other=store.candidates(project)
        store.decide(project,first['id'],{'action':'park','reason':'Wait for better synchronized measurements',
                      'revisit_when':'Repeat with synchronized data'})
        store.decide(project,other['id'],{'action':'reject','reason':'Calibration at the boundary is missing',
                      'revisit_when':'Add evidence about "热漂移测试" in the next cycle'})
        relevant=store.ingest(project,'new-observation.txt',b'New synchronized observations from the comparison.',rights='test record')
        unused=store.ingest(project,'other.txt',b'The library shelf now contains three manuals.',rights='test record')
        store.ingest(project,'duplicate.txt',b'New synchronized observations from the comparison.',rights='test record')
        listed=store.revisit_workspace(project)['tasks']
        assert len(listed)==1 and listed[0]['candidate_id']==first['id']
        task=listed[0]
        assert task['decision_at_creation']=='park' and task['mapping_version']==1
        assert task['material']['source_id']==relevant['id'] and task['material']['terms']==['synchronized']
        assert task['material']['page_sha256']==digest(relevant['pages'][0]['text']) and task['material_eligible']

        linked=discovery['result']['sources']
        origin=next(row for row in linked if row['id']==other['native_mechanism']['source_id'])
        paper=import_article(store,project,origin['doi'])
        publication_task=next(row for row in store.revisit_workspace(project)['tasks'] if row['source_id']==paper['id'])
        assert publication_task['candidate_id']==other['id'] and publication_task['material']['basis']=='same_publication'
        assert store.candidate(project,first['id'])['decision']=='park'
        assert store.candidate(project,other['id'])['decision']=='reject'
    finally:
        store.close()

    root=f'/api/projects/{project}'
    with TestClient(create_app(db)) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        link={'candidate_id':other['id'],'source_id':unused['id'],'locator':unused['pages'][0]['locator'],
              'quote':unused['pages'][0]['text'],'reason':'The third manual contains the calibration certificate we requested.'}
        assert client.post(root+'/revisit/materials',json={**link,'quote':'A sentence that is absent.'}).status_code==422
        board=client.post(root+'/revisit/materials',json=link).raise_for_status().json()
        task=next(row for row in board['tasks'] if row['source_id']==unused['id'])
        assert task['material']['basis']=='researcher_link' and task['material']['reason']==link['reason']
        duplicate=client.post(root+'/revisit/materials',json=link).raise_for_status().json()
        assert len(duplicate['tasks'])==len(board['tasks'])
        client.post(root+f'/sources/{unused["id"]}/review',json={'action':'exclude','reason':'This document was withdrawn.'}).raise_for_status()
        active=client.get(root+'/revisit').raise_for_status().json()
        assert not next(row for row in active['tasks'] if row['id']==task['id'])['material_eligible']
        assert client.post(root+f'/revisit/tasks/{task["id"]}',json={'outcome':'new_branch','reason':'The evidence was reviewed.'}).status_code==422
        client.post(root+f'/revisit/tasks/{task["id"]}',json={'outcome':'retain','reason':'Keep the original research decision.'}).raise_for_status()
