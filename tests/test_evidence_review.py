import httpx
from fastapi.testclient import TestClient
import pytest

from app.crossover.engine import DiscoveryEngine
from app.evidence import public_source_key
from app.main import create_app
from test_active_crossover import BRIEF, CATALOG, CONFIG, model, prepare, public_search


def test_local_evidence_annotations_validate_location_and_exclusion_updates_search(tmp_path):
    with TestClient(create_app(tmp_path / 'evidence.db')) as client:
        client.headers['X-CSRF-Token'] = client.get('/api/session').json()['csrf']
        project = client.post('/api/projects', json=BRIEF).json()['project']['id']
        other = client.post('/api/projects', json=BRIEF).json()['project']['id']
        base = f'/api/projects/{project}'
        imported = client.post(base + '/sources', files={'file': ('evidence.txt',
            'Mechanism occurs under low noise.\n' + '\n' * 30 + 'Distinct baseline outcome.', 'text/plain')},
            data={'rights': 'private'})
        imported.raise_for_status()
        sid = imported.json()['id']
        path = f'{base}/sources/{sid}/review'
        assert client.get(f'/api/projects/{other}/sources/{sid}/review').status_code == 404
        record = client.get(path).json()
        first, second = record['locators']
        annotation = {'action': 'annotate', 'reason': '确认低噪声是限制条件',
                      'locator': second, 'quote': 'Mechanism occurs under low noise.'}
        assert client.post(path, json=annotation).status_code == 422
        saved = client.post(path, json={**annotation, 'locator': first}).json()
        assert saved['history'][0]['locator'] == first
        assert saved['state'] == 'included'
        review = {'action': 'exclude', 'reason': '此材料不再作为证据'}
        assert client.post(path, json=review).status_code == 422
        excluded = client.post(path, json={**review, 'expected_seq': saved['seq']}).json()
        assert excluded['state'] == 'excluded'
        assert client.post(base + '/search', json={'query': 'Mechanism'}).json() == []
        restored = client.post(path, json={'action': 'include', 'expected_seq': excluded['seq'],
                                           'reason': '已重新核对使用范围'}).json()
        assert [item['action'] for item in restored['history']] == ['include', 'exclude', 'annotate']
        assert client.post(base + '/search', json={'query': 'Mechanism'}).json()[0]['source_id'] == sid


def test_same_public_source_exclusion_survives_runs_and_late_changes_block_publication(tmp_path):
    store, project, first_id = prepare(tmp_path)
    try:
        def run(rid, adapter=model):
            return DiscoveryEngine(store, project, rid, adapter, public_search, lambda: CATALOG).run()

        original = run(first_id)
        accepted = store.candidates(project)[0]
        source_id = accepted['native_mechanism']['source_id']
        source = next(item for item in original['result']['sources'] if item['id'] == source_id)
        review = {'action': 'exclude', 'reason': '该材料不能作为当前课题的支持'}
        next_id = store.start_discovery(project, CONFIG, 'late-exclusion')['id']

        def exclude_before_finish(schema, prompt, payload, tokens):
            output = model(schema, prompt, payload, tokens)
            if schema.__name__ == 'Challenges':
                store.review_evidence(project, source_id, first_id, review)
            return output

        result = run(next_id, exclude_before_finish)['result']
        assert result['counts']['candidates'] == 0
        assert any(item['error_kind'] == 'source_excluded' for item in result['rejected'])
        assert store.discovery(project, first_id)['sha256'] == original['sha256']
        with pytest.raises(ValueError, match='已排除证据'):
            store.decide(project, accepted['id'], {'action': 'adopt', 'reason': '选择验证'})

        after_id = store.start_discovery(project, CONFIG, 'fresh-exclusion')['id']
        result = run(after_id)['result']
        assert public_source_key(source) not in {public_source_key(s) for s in result['sources']}
        assert any(log.get('excluded_sources') for log in result['search_log'])
    finally:
        store.close()


def test_hybrid_search_checks_permission_and_exclusion_before_vector_scoring(tmp_path,monkeypatch):
    observed=[]

    def local_encoder(query,segments):
        observed.extend(segments)
        return [1.0]*len(segments), {'status':'completed','external_calls':0}

    monkeypatch.setattr('app.store.semantic_scores',local_encoder)
    with TestClient(create_app(tmp_path/'search.db')) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        pid=client.post('/api/projects',json=BRIEF).json()['project']['id']
        other=client.post('/api/projects',json=BRIEF).json()['project']['id']

        def save(project,text):
            return client.post(f'/api/projects/{project}/sources',files={'file':('result.txt',text,'text/plain')},
                               data={'rights':'local fixture'}).raise_for_status().json()

        public=save(pid,'Standby dispatch prevents downtime.')
        excluded=save(pid,'Hidden repair note due to incomplete data.')
        save(other,'An unrelated project has a restricted note.')
        client.post(f'/api/projects/{pid}/sources/{excluded["id"]}/review',
                    json={'action':'exclude','reason':'Do not use this item'}).raise_for_status()
        result=client.post(f'/api/projects/{pid}/search/hybrid',json={'query':'redundancy'}).raise_for_status().json()
        assert observed==['Standby dispatch prevents downtime.']
        assert result['scope']['eligible_segments']==1
        assert result['results'][0]['source_id']==public['id'] and result['results'][0]['routes']==['semantic']


def test_network_unavailable_keeps_authorized_local_locations(tmp_path):
    store,project,run_id=prepare(tmp_path)
    try:
        item=store.ingest(project,'local.txt',BRIEF['question'].encode(),rights='private fixture')

        def offline():
            raise httpx.ConnectError('fixture has no internet')

        result=DiscoveryEngine(store,project,run_id,model,public_search,offline).run()['result']
        assert result['stop_reason']=='local_materials_only' and result['sources']==[]
        assert result['counts']['model_calls']==result['counts']['candidates']==0
        assert result['search_log'][0]['local_fallback']['results'][0]['source_id']==item['id']
        assert 'text' not in result['search_log'][0]['local_fallback']['results'][0]
    finally:
        store.close()
