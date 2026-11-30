import io
import json
import subprocess
import sys
import time
import zipfile

import httpx
import pytest
from fastapi.testclient import TestClient

from app import arxiv_search
from app.crossover import functions
from app.crossover.field_catalog import SNAPSHOT, field_catalog
from app.main import create_app
from app.serialization import digest
from test_active_crossover import BRIEF, CONFIG, FRAME, QUOTE, model


def use_provider(monkeypatch, reply):
    original=httpx.Client
    monkeypatch.setattr(httpx,'Client',lambda **options:original(transport=httpx.MockTransport(reply),**options))


@pytest.mark.parametrize(('response','mode','status'),[
    ('complete','live','completed'),('partial','snapshot','invalid_response'),('down','snapshot','unavailable'),
])
def test_catalog_records_selected_fields_and_origin(monkeypatch,response,mode,status):
    snapshot=json.loads(SNAPSHOT.read_text(encoding='utf-8'))
    rows=[{'id':f'https://openalex.org/fields/{item["field_id"]}',
           'display_name':item['name'],'domain':item['domain']} for item in snapshot['fields']]

    def reply(request):
        assert request.url.path=='/fields'
        if response=='down':
            raise httpx.ConnectError('catalog not reachable',request=request)
        return httpx.Response(200,json={'results':rows if response=='complete' else rows[:-1]})

    use_provider(monkeypatch,reply)
    fields,receipt=field_catalog()
    assert fields==snapshot['fields']
    assert receipt['fields_sha256']==digest(fields)
    assert receipt['mode']==mode and receipt['attempts'][-1]['status']==status
    if mode=='snapshot':
        assert receipt['version']==snapshot['version']


def test_catalog_429_still_runs_approved_arxiv_search_and_exports(tmp_path,monkeypatch):
    contacted=[]

    def reply(request):
        host=request.url.host
        contacted.append((host,request.url.path))
        if host=='api.openalex.org':
            return httpx.Response(429,headers={'Retry-After':'60'})
        if host=='export.arxiv.org':
            query=request.url.params['search_query']
            article=(f'<entry><id>https://arxiv.org/abs/2404.01234v2</id><title>Standby routes in engineering</title>'
                     f'<summary>{QUOTE}</summary><published>2024-04-12T00:00:00Z</published>'
                     '<arxiv:primary_category term="eess.SY"/></entry>') if 'cat:eess.*' in query else ''
            body=('<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">'
                  f'{article}</feed>')
            return httpx.Response(200,content=body.encode('utf-8'))
        assert host=='api.crossref.org'
        query=request.url.params['query.bibliographic']
        return httpx.Response(200,json={'message':{'items':[{'DOI':'10.5555/'+query.replace(' ','-'),'title':[QUOTE]}]}})

    use_provider(monkeypatch,reply)
    monkeypatch.setattr(arxiv_search,'_next_request',0)
    monkeypatch.setenv('HYPER_SCIENCE_MODEL_API_KEY','fixture-key')
    monkeypatch.setenv('HYPER_SCIENCE_MODEL_BASE_URL','https://model.example.test/v1')
    monkeypatch.setenv('HYPER_SCIENCE_MODEL','test-model')
    monkeypatch.setattr(functions,'model_json',lambda schema,prompt,payload,tokens,connection:
                        model(schema,prompt,payload,tokens))
    with TestClient(create_app(tmp_path/'lab.db')) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        pid=client.post('/api/projects',json=BRIEF).raise_for_status().json()['project']['id']
        root=f'/api/projects/{pid}'
        client.post(root+'/frames',json={'frame':FRAME,'confirmed':True}).raise_for_status()
        launch=client.post(root+'/discoveries',json={**CONFIG,'allow_arxiv_search':True},
                           headers={'Idempotency-Key':'catalog-rate-limit'}).raise_for_status().json()
        path=root+f'/discoveries/{launch["id"]}'
        for _ in range(240):
            run=client.get(path).raise_for_status().json()
            if run['state'] not in ('queued','running'):
                break
            time.sleep(0.05)
        assert run['state']=='completed',run.get('error')
        result=run['result']
        assert result['field_catalog_receipt']['mode']=='snapshot'
        assert result['field_catalog_receipt']['attempts'][-1]['http_status']==429
        assert [path for host,path in contacted if host=='api.openalex.org']==['/fields']
        assert any(source['provider']=='arXiv' and source['source_category']=='eess.SY' for source in result['sources'])
        assert result['published_candidate_ids'],result['gaps']
        for candidate,folder in ((None,'round'),(result['published_candidate_ids'][0],'candidate')):
            asset=client.post(path+'/assets',json={'title':'Fallback catalog','note':'','candidate_id':candidate}).raise_for_status().json()
            packet=client.get(root+f'/assets/{asset["id"]}/export').raise_for_status().content
            with zipfile.ZipFile(io.BytesIO(packet)) as archive:
                archive.extractall(tmp_path/folder)
                snapshot=json.loads(archive.read('research.json'))['discovery']['result']
                assert snapshot['field_catalog_receipt']==result['field_catalog_receipt']
                assert snapshot['field_catalog']==result['field_catalog']
            replay=subprocess.run([sys.executable,'recheck.py'],cwd=tmp_path/folder,capture_output=True,timeout=20)
            assert replay.returncode==0,replay.stderr
            assert json.loads(replay.stdout)['native_judgments_replayed']>=1
