import json

import pytest
from fastapi.testclient import TestClient

from app.crossover.engine import DiscoveryEngine
from app.main import create_app
from app.store import ResearchStore
from test_active_crossover import BRIEF, CATALOG, CONFIG, FRAME, model, public_search


def test_frame_item_requires_scoped_quote_and_versions_are_immutable(tmp_path):
    with TestClient(create_app(tmp_path/'project.db')) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        project=client.post('/api/projects',json=BRIEF).raise_for_status().json()['project']['id']
        other=client.post('/api/projects',json=BRIEF).raise_for_status().json()['project']['id']
        base=f'/api/projects/{project}'
        quote='Measured suppression persists under isolated perturbation.'
        source=client.post(base+'/sources',files={'file':('observation.txt',quote,'text/plain')},
                           data={'rights':'fixture'}).raise_for_status().json()
        item={'id':'measure1','kind':'observable','label':'干预后观测','basis':'material',
              'evidence':{'source_id':source['id'],'locator':'第99页','quote':quote}}
        body={'frame':{**FRAME,'review_items':[item]},'confirmed':True}
        assert client.post(base+'/frames',json=body).status_code==422
        item['evidence']['locator']=source['pages'][0]['locator']
        assert client.post(f'/api/projects/{other}/frames',json=body).status_code==404
        first=client.post(base+'/frames',json=body).raise_for_status().json()['frame']
        item['label']='修订后的观测'
        second=client.post(base+'/frames',json=body).raise_for_status().json()['frame']
        assert first['id']!=second['id'] and second['version']==first['version']+1
        client.post(base+f'/sources/{source["id"]}/review',json={'action':'exclude','reason':'记录不完整'}).raise_for_status()
        assert client.post(base+'/frames',json=body).status_code==422
    store=ResearchStore(tmp_path/'project.db')
    try:
        assert store.frame(project,first['id'])['review_items'][0]['label']=='干预后观测'
    finally:
        store.close()


def test_local_frame_items_are_not_sent_and_conflicts_block_adoption(tmp_path):
    store=ResearchStore(tmp_path/'local.db')
    try:
        project=store.create_project(BRIEF)['project']['id']
        local_marker='RESEARCHER_PRIVATE_96f393'
        items=[{'id':'goal1','kind':'goal','label':local_marker,'basis':'assumption','conflict_with':'limit1'},
               {'id':'limit1','kind':'constraint','label':'观测不可获得','basis':'unknown'}]
        store.confirm_frame(project,{**FRAME,'review_items':items},True)
        run=store.start_discovery(project,CONFIG,'with-private-frame')
        seen=[]

        def check_payload(schema,prompt,payload,max_tokens):
            assert local_marker not in json.dumps(payload,ensure_ascii=False)
            seen.append(schema.__name__)
            return model(schema,prompt,payload,max_tokens)

        result=DiscoveryEngine(store,project,run['id'],check_payload,public_search,lambda:CATALOG).run()
        assert result['state']=='completed' and {'Agenda','Synthesis'}<=set(seen)
        assert result['input']['frame']['review_items']==items
        candidate=store.candidates(project)[0]
        with pytest.raises(ValueError,match='目标或约束冲突'):
            store.decide(project,candidate['id'],{'action':'adopt','reason':'拟进入验证'})
        assert store.decide(project,candidate['id'],{'action':'park','reason':'先处理约束'})['decision']=='park'
        store.confirm_frame(project,FRAME,True)
        with pytest.raises(ValueError,match='结构已更新'):
            store.decide(project,candidate['id'],{'action':'adopt','reason':'旧版不应被采用'})
    finally:
        store.close()


def test_problem_history_keeps_original_brief_and_binds_frames_to_their_brief(tmp_path):
    with TestClient(create_app(tmp_path/'history.db')) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        pid=client.post('/api/projects',json=BRIEF).raise_for_status().json()['project']['id']
        path=f'/api/projects/{pid}'
        first=client.post(path+'/frames',json={'frame':FRAME,'confirmed':True}).raise_for_status().json()['frame']
        changed={**BRIEF,'question':'How do control measurements change this original comparison?'}
        new_frame=client.patch(path,json=changed).raise_for_status().json()['frame']
        history=client.get(path+'/frames').raise_for_status().json()
        assert history['original_brief']['question']==BRIEF['question']
        by_frame={item['id']:item for item in history['frames']}
        assert by_frame[first['id']]['brief_id']==history['briefs'][0]['id']
        assert by_frame[new_frame['id']]['brief_id']==history['briefs'][1]['id']
        assert by_frame[first['id']]['confirmed'] and not by_frame[new_frame['id']]['confirmed']
        assert history['briefs'][1]['question']==changed['question']
