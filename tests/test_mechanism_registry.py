from copy import deepcopy

from fastapi.testclient import TestClient

from app.crossover.engine import DiscoveryEngine
from app.main import create_app
from test_active_crossover import BRIEF, CATALOG, model, prepare, public_search


def test_discovered_cards_are_versioned_and_shared_only_after_explicit_review(tmp_path):
    store, project, run_id = prepare(tmp_path)
    try:
        run = DiscoveryEngine(store, project, run_id, model, public_search, lambda: CATALOG).run()
        native = run['result']['native_mechanisms'][0]
        other = store.create_project(BRIEF)['project']['id']
    finally:
        store.close()
    with TestClient(create_app(tmp_path / 'lab.db')) as client:
        client.headers['X-CSRF-Token'] = client.get('/api/session').json()['csrf']
        discovered = f'/api/projects/{project}/discoveries/{run_id}/mechanisms/{native["native_id"]}/card'
        card = client.post(discovered).raise_for_status().json()
        assert card['state'] == 'draft'
        assert client.post(discovered).json()['id'] == card['id']
        other_path = f'/api/projects/{other}/mechanism-cards'
        assert client.get(other_path).json() == []
        versions = f'/api/projects/{project}/mechanism-cards/{card["id"]}/versions'
        verified = client.post(versions, json={'action':'verify','expected_version':1,'reason':'已核对来源摘要','share_workspace':True})
        assert verified.raise_for_status().json()['state'] == 'verified'
        assert client.get(other_path).json()[0]['id'] == card['id']
        assert client.get(other_path + f'/{card["id"]}/versions').status_code == 404
        old = {'action':'withdraw','expected_version':1,'reason':'发现条件有变化'}
        assert client.post(versions,json=old).status_code == 422
        assert client.post(versions,json={**old,'expected_version':2}).json()['state'] == 'withdrawn'
        assert client.get(other_path).json() == []
        history = client.get(versions).json()
        assert [entry['state'] for entry in history] == ['withdrawn','verified','draft']
        assert history[-1]['sha256'] == card['sha256']


def test_merge_retains_both_source_anchors_and_rejects_same_name_different_mechanism(tmp_path):
    with TestClient(create_app(tmp_path / 'registry.db')) as client:
        client.headers['X-CSRF-Token'] = client.get('/api/session').json()['csrf']
        project = client.post('/api/projects',json=BRIEF).json()['project']['id']
        base = f'/api/projects/{project}'
        path = base + '/mechanism-cards'
        content = {'title':'同名机制','mechanism':'组件之间的冗余提供替代路径。','system_kind':'physical_engineering',
                   'entities':[{'entity_id':'E1','label':'备用组件'},{'entity_id':'E2','label':'系统输出'}],
                   'relations':[{'relation_id':'R1','from_entity_id':'E1','to_entity_id':'E2','direction':'promotes'}],
                   'conditions':['组件需要功能重叠'],'failures':['共同失效']}

        def create(index, body):
            quote = f'Fixture {index} documents interchangeable components under an isolated fault.'
            file = client.post(base+'/sources',files={'file':(f'source-{index}.txt',quote,'text/plain')},
                               data={'rights':'self-owned local fixture'}).raise_for_status().json()
            payload = {'source_id':file['id'],'locator':file['pages'][0]['locator'],'quote':quote,'content':body}
            assert client.post(path,json={**payload,'quote':'Fabricated statement'}).status_code == 422
            card = client.post(path,json=payload).raise_for_status().json()
            return client.post(path+f'/{card["id"]}/versions',json={
                'action':'verify','reason':'已核对原文','expected_version':card['version'],
            }).raise_for_status().json()

        target = create(1,content)
        distinct = deepcopy(content)
        distinct['relations'][0]['direction'] = 'inhibits'
        conflict = create(2,distinct)
        alternative = create(3,{**content,'title':'另一名称'})
        endpoint = f'{path}/{target["id"]}/merge'
        payload = {'source_card_id':conflict['id'],'source_version':conflict['version'],
                   'target_version':target['version'],'reason':'统一等价机制'}
        assert client.post(endpoint,json=payload).status_code == 422
        merged = client.post(endpoint,json={**payload,'source_card_id':alternative['id']}).raise_for_status().json()
        assert len(merged['sources']) == 2
        history = client.get(f'{path}/{alternative["id"]}/versions').json()
        assert history[0]['merged_into'] == target['id']
        assert history[1]['state'] == 'verified'


def test_failed_transfers_follow_the_frozen_mechanism_and_stay_project_scoped(tmp_path):
    store,project,run_id=prepare(tmp_path)
    try:
        run=DiscoveryEngine(store,project,run_id,model,public_search,lambda:CATALOG).run()
        candidate=store.candidates(project)[0]
        native=candidate['native_mechanism']['native_id']
        assert native in {item['native_id'] for item in run['result']['native_mechanisms']}
        card=store.capture_discovered_mechanism(project,run_id,native)
        other=store.create_project(BRIEF)['project']['id']
    finally:
        store.close()
    with TestClient(create_app(tmp_path/'lab.db')) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        path=f'/api/projects/{project}'
        card_path=path+f'/mechanism-cards/{card["id"]}'
        shared_path=f'/api/projects/{other}/mechanism-cards/{card["id"]}/failed-transfers'
        assert client.get(shared_path).status_code==404
        cid=candidate['id']
        client.post(path+f'/candidates/{cid}/decision',json={'action':'reject',
            'reason':'Do not begin this exploration yet'}).raise_for_status()
        assert client.get(card_path+'/failed-transfers').raise_for_status().json()==[]
        quote='A controlled comparison did not replicate the expected compensation.'
        proof=client.post(path+'/sources',files={'file':('measurement.txt',quote,'text/plain')},
                          data={'rights':'local validation fixture'}).raise_for_status().json()
        report={'candidate_id':cid,'source_id':proof['id'],'locator':proof['pages'][0]['locator'],'quote':quote,
                'reason':'The measured contrast did not replicate','conditions':'Control and intervention matched by baseline',
                'revisit_when':'A larger matched set is available','same_conditions':True}
        assert client.post(path+'/revisit/findings',json={**report,'quote':' '*12}).status_code==422
        stored=client.post(path+'/revisit/findings',json=report).raise_for_status().json()['findings']
        cards=client.get(card_path+'/failed-transfers').raise_for_status().json()
        assert len(cards)==1 and cards[0]['id']==stored[0]['id']
        assert cards[0]['mapping_version']==1 and cards[0]['source_id']==proof['id']
        client.post(card_path+'/versions',json={'action':'verify','expected_version':1,
            'reason':'Only the public mechanism is shared','share_workspace':True}).raise_for_status()
        assert client.get(shared_path).raise_for_status().json()==[]
        client.post(path+f'/sources/{proof["id"]}/review',json={'action':'exclude',
            'reason':'This experiment has incomplete measurement notes'}).raise_for_status()
        assert client.get(card_path+'/failed-transfers').raise_for_status().json()[0]['source_excluded']
