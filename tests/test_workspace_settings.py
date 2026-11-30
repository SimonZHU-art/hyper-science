import json
import os

import httpx
import pytest
from fastapi.testclient import TestClient

from app.crossover.contracts import DiscoveryRequest
from app.main import create_app
from app.settings import WorkspaceSettings


def open_session(client):
    client.headers['X-CSRF-Token'] = client.get('/api/session').json()['csrf']


def test_only_pre_action_session_rejections_are_marked_for_reconnect(tmp_path):
    path = '/api/settings/discovery'
    with TestClient(create_app(tmp_path / 'reconnect.db')) as client:
        open_session(client)
        original = client.get('/api/settings').json()['discovery_defaults']
        payload = {'model_call_budget': original['model_call_budget'] + 1}
        client.cookies.clear()
        expired = client.put(path, json=payload)
        assert expired.status_code == 401
        assert expired.json()['code'] == 'workspace_session_required'
        assert expired.headers['Cache-Control'] == 'no-store'

        new_token = client.get('/api/session').json()['csrf']
        stale = client.put(path, json=payload)
        assert stale.status_code == 403 and stale.json()['code'] == 'workspace_csrf_stale'
        assert stale.headers['Cache-Control'] == 'no-store'
        assert client.get('/api/settings').json()['discovery_defaults'] == original

        token_header = {'X-CSRF-Token': new_token}
        foreign = client.put(path, json=payload, headers={**token_header, 'Origin': 'https://foreign.example.test'})
        assert foreign.status_code == 403 and 'code' not in foreign.json()
        saved = client.put(path, json=payload, headers=token_header)
        assert saved.status_code == 200
        assert saved.json()['discovery_defaults']['model_call_budget'] == payload['model_call_budget']


@pytest.mark.skipif(os.name != 'nt', reason='Windows uses current-user DPAPI for UI secrets')
def test_saved_profiles_switch_without_exposing_keys_and_keep_bindings(tmp_path, monkeypatch):
    monkeypatch.setenv('HYPER_SCIENCE_MODEL_BASE_URL', 'https://fallback.example.test/v1')
    monkeypatch.setenv('HYPER_SCIENCE_MODEL', 'fallback')
    monkeypatch.setenv('HYPER_SCIENCE_MODEL_API_KEY', 'test-env-key')
    database = tmp_path / 'settings-test.db'
    payload = {'label': 'First', 'base_url': 'https://first.example.test/v1', 'model': 'first', 'api_key': 'test-first-key'}
    with TestClient(create_app(database)) as client:
        assert client.get('/api/settings').status_code == 401
        open_session(client)
        path = '/api/settings/model'
        rejected = client.put(path, json=payload, headers={'Origin':'https://foreign.example.test'})
        assert rejected.status_code == 403
        response = client.put(path, json=payload)
        assert response.status_code == 200, response.text
        first = response.json()['saved_model']
        response = client.put(path, json={**payload, 'label': 'Second', 'model': 'second', 'api_key': 'test-second-key'})
        second = response.json()['saved_model']
        assert response.json()['active_model'] is None and response.json()['model']['model'] == 'fallback'
        assert {profile['id'] for profile in response.json()['models']} == {first, second}
        response = client.put(path + '/active', json={'id': first})
        assert response.json()['model']['model'] == 'first'
        assert WorkspaceSettings(database).connection()[2] == 'test-first-key'
        edit = {'id': first, 'label': 'First edited', 'base_url': payload['base_url'], 'model': 'first-two'}
        assert client.put(path, json=edit).status_code == 200
        assert client.put(path, json={**edit, 'base_url': 'https://another.example.test'}).status_code == 422
        bad = client.put(path, json={**edit, 'api_key': {'password': 'do-not-echo'}})
        assert bad.status_code == 422 and 'do-not-echo' not in bad.text
        for secret in ('test-first-key','test-second-key','test-env-key','encrypted_key'):
            assert secret not in client.get('/api/settings').text
            assert secret not in client.get('/api/session').text
        assert all(key not in WorkspaceSettings(database).path.read_text() for key in ('test-first-key','test-second-key'))
        removed = client.delete(f'{path}/{first}').json()
        assert removed['model']['model'] == 'fallback' and [m['id'] for m in removed['models']] == [second]
    with TestClient(create_app(database)) as reopened:
        open_session(reopened)
        assert reopened.put(path + '/active', json={'id': second}).json()['model']['model'] == 'second'
        assert WorkspaceSettings(database).connection()[2] == 'test-second-key'


def test_probe_only_sends_fixed_test_and_keeps_unsaved_key_out_of_storage(tmp_path, monkeypatch):
    database = tmp_path / 'probe.db'
    received = []
    def reply(request):
        received.append(request)
        return httpx.Response(200, json={'choices': [{'message': {'content':'OK'}}]})
    original_client = httpx.Client
    with TestClient(create_app(database)) as client:
        open_session(client)
        monkeypatch.setattr('app.settings.httpx.Client',
                            lambda **kwargs: original_client(transport=httpx.MockTransport(reply), **kwargs))
        result = client.post('/api/settings/model/test', json={
            'base_url':'https://api.moonshot.cn/v1/chat/completions', 'model':'kimi-k3.1-pro', 'api_key':'probe-test-key'})
        assert result.json() == {'connected':True}
        assert len(received) == 1 and received[0].url.path == '/v1/chat/completions'
        body = json.loads(received[0].content)
        assert body['messages'] == [{'role':'user','content':'Reply with OK.'}] and body['reasoning_effort'] == 'low'
        assert 'probe-test-key' not in result.text and not WorkspaceSettings(database).path.exists()
        forbidden = client.post('/api/settings/model/test', json={
            'base_url':'http://models.example.test/v1', 'model':'sample', 'api_key':'probe-test-key'})
        assert forbidden.status_code == 422 and len(received) == 1


def test_discovery_defaults_persist_and_allow_explicit_overrides(tmp_path):
    database = tmp_path / 'defaults.db'
    with TestClient(create_app(database), base_url='http://127.0.0.1:8766') as client:
        open_session(client)
        saved = client.put('/api/settings/discovery', json={'model_call_budget':18, 'candidate_budget':8},
                           headers={'Origin':'http://127.0.0.1:8766'})
        assert saved.status_code == 200 and saved.json()['discovery_defaults']['candidate_budget'] == 8
        assert client.get('/api/session').json()['discovery_defaults']['model_call_budget'] == 18
    settings = WorkspaceSettings(database)
    new = settings.discovery_request(DiscoveryRequest(candidate_budget=3))
    assert new['model_call_budget'] == 18 and new['candidate_budget'] == 3
    continued = settings.discovery_request(DiscoveryRequest(continue_from='a'*32))
    assert continued['model_call_budget'] == 28


def test_settings_view_reads_the_effective_fallback_only_once(tmp_path, monkeypatch):
    reads = []
    def fallback():
        reads.append(True)
        return 'https://fallback.example.test/v1', 'fallback', 'test-env-key'

    monkeypatch.setattr('app.settings.credentials', fallback)
    with TestClient(create_app(tmp_path / 'status.db')) as client:
        open_session(client)
        assert len(reads) == 1
        response = client.get('/api/settings')
        assert response.status_code == 200 and len(reads) == 2
        assert response.json()['model']['model'] == response.json()['fallback']['model'] == 'fallback'
