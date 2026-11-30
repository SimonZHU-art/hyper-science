from email.utils import formatdate
from types import SimpleNamespace

from fastapi.testclient import TestClient
import httpx
import pytest

from app.main import create_app
from app.connectors import crossref_search
from app.crossover.functions import search_public
from app.literature_http import LiteratureBackoff, LiteratureRequest, ProviderRateLimited
from test_active_crossover import BRIEF
from test_fulltext_evidence import DOI, JATS


WORK={'DOI':DOI,'title':['Interval sampling']}


@pytest.fixture
def clock(monkeypatch):
    value=SimpleNamespace(now=1_800_000_000.0, waits=[])

    def sleep(delay):
        value.waits.append(delay)
        value.now+=delay

    monkeypatch.setattr('app.literature_http.time',SimpleNamespace(
        time=lambda:value.now,monotonic=lambda:value.now,sleep=sleep))
    return value


def install_provider(monkeypatch,respond):
    original=httpx.Client
    seen=[]

    def handle(request):
        seen.append(request)
        return respond(request)

    monkeypatch.setattr(httpx,'Client',lambda **options:original(transport=httpx.MockTransport(handle),**options))
    return seen


def project_path(client):
    client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
    project=client.post('/api/projects',json=BRIEF).raise_for_status().json()['project']['id']
    return f'/api/projects/{project}'


def test_public_search_retries_http_date_and_preserves_rank_and_attempts(tmp_path,monkeypatch,clock):
    replies=iter([httpx.Response(429,headers={'Retry-After':formatdate(clock.now+2,usegmt=True)}),
                  httpx.Response(200,json={'message':{'items':[WORK]}})])
    seen=install_provider(monkeypatch,lambda request:next(replies))
    with TestClient(create_app(tmp_path/'lab.db')) as client:
        path=project_path(client)
        result=client.post(path+'/references/search',json={'query':'Interval sampling'}).raise_for_status().json()
        assert clock.waits==[2] and len(seen)==2
        assert all(request.url.params['query.bibliographic']=='Interval sampling' for request in seen)
        assert result['results'][0]['doi']==DOI and not result['results'][0]['fulltext_read']
        assert [attempt['status'] for attempt in result['attempts']]==['rate_limited','completed']
        assert result['attempts'][0]['will_retry']
        history=client.get(path+'/references/history').raise_for_status().json()
        assert history[0]['reading_scope']=='bibliographic_metadata_only'
        assert history[0]['screening']['records'][0]['provider_rank']==1
        assert history[0]['attempts']==result['attempts']


def test_long_limit_defers_other_requests_and_uses_only_eligible_local_materials(tmp_path,monkeypatch,clock):
    seen=install_provider(monkeypatch,lambda request:httpx.Response(429,headers={'Retry-After':'45'}))
    with TestClient(create_app(tmp_path/'lab.db')) as client:
        path=project_path(client)
        other=project_path(client)
        def upload(name,text,project=path):
            return client.post(project+'/sources',files={'file':(name,text,'text/plain')},
                data={'rights':'Authorized local experiment notes'}).raise_for_status().json()
        actual=upload('dispatch.txt','Dispatch in the matched window. Private observation 9832.')
        excluded=upload('withdrawn.txt','Dispatch observations from a withdrawn file.')
        upload('other.txt','Dispatch observations in a different project.',other)
        client.post(path+f'/sources/{excluded["id"]}/review',json={'action':'exclude','reason':'Source withdrawn'}).raise_for_status()
        result=client.post(path+'/references/search',json={'query':'Dispatch'}).raise_for_status().json()
        assert result['status']=='rate_limited' and result['results']==[] and result['fallback']=='local_search'
        assert result['local_results'][0]['source_id']==actual['id']
        assert {hit['source_id'] for hit in result['local_results']}=={actual['id']}
        assert result['retry_at']==clock.now+45
        attempt=client.post(path+'/references/fulltext',json={'doi':DOI}).raise_for_status().json()
        assert attempt['source'] is None and attempt['attempts'][0]['status']=='deferred'
        assert client.post(other+'/references',json={'doi':DOI}).status_code==429
        assert len(seen)==1 and not clock.waits
        assert set(seen[0].url.params.keys())=={'query.bibliographic','rows','select'}
        assert seen[0].url.params['query.bibliographic']=='Dispatch'
        assert 'Private observation' not in str(seen[0])
        rows=client.get(path+'/references/history').raise_for_status().json()
        assert len(rows)==2 and rows[1]['local_locations'][0]['locator']==result['local_results'][0]['locator']
        assert 'Private observation' not in str(rows)
        clock.now+=45
        client.post(path+'/references/search',json={'query':'Dispatch'}).raise_for_status()
        assert len(seen)==2


def test_open_text_retries_once_then_reuses_verified_cache_when_offline(tmp_path,monkeypatch,clock):
    state={'mode':'short'}
    requests_to_xml=0

    def respond(request):
        nonlocal requests_to_xml
        if request.url.host=='api.crossref.org':
            if state['mode']=='offline':
                raise httpx.ConnectError('Offline',request=request)
            if state['mode']=='404':
                return httpx.Response(404)
            return httpx.Response(200,json={'message':WORK})
        if request.url.path.endswith('/search'):
            return httpx.Response(200,json={'resultList':{'result':[
                {'doi':DOI,'isOpenAccess':'Y','pmcid':'PMC1234567'}]}})
        requests_to_xml+=1
        if requests_to_xml==1:return httpx.Response(429,headers={'Retry-After':'1'})
        return httpx.Response(200,content=JATS)

    seen=install_provider(monkeypatch,respond)
    with TestClient(create_app(tmp_path/'lab.db')) as client:
        path=project_path(client)
        first=client.post(path+'/references/fulltext',json={'doi':DOI}).raise_for_status().json()
        source=first['source']
        assert first['status']=='fulltext_parsed' and requests_to_xml==2 and clock.waits==[1]
        assert [attempt['operation'] for attempt in first['attempts']]==[
            'doi_verification','open_text_lookup','open_text_download','open_text_download']
        assert source['metadata']['fulltext_read'] is False
        state['mode']='offline'
        saved=client.post(path+'/references/fulltext',json={'doi':DOI}).raise_for_status().json()
        assert saved['status']=='provider_unavailable' and saved['fallback']=='saved_source'
        assert saved['source']['id']==source['id'] and saved['reading_scope']=='fulltext_parsed'
        assert saved['attempts'][0]['status']=='unavailable' and len(saved['attempts'])==1 and len(seen)==5
        base=path+'/sources/'+source['id']
        assert client.get(base+'/content').content==JATS
        state['mode']='404'
        assert client.post(path+'/references/fulltext',json={'doi':DOI}).status_code==404
        state['mode']='offline'
        client.post(base+'/review',json={'action':'exclude','reason':'Source is no longer eligible'}).raise_for_status()
        withdrawn=client.post(path+'/references/fulltext',json={'doi':DOI}).raise_for_status().json()
        assert withdrawn['source'] is None and withdrawn['reading_scope']=='none'


def test_repeated_short_limit_stops_after_one_retry_and_saves_metadata(tmp_path,monkeypatch,clock):
    def respond(request):
        if request.url.host=='api.crossref.org':
            return httpx.Response(200,json={'message':WORK})
        return httpx.Response(429)  # The provider supplied no delay.

    seen=install_provider(monkeypatch,respond)
    with TestClient(create_app(tmp_path/'lab.db')) as client:
        path=project_path(client)
        first=client.post(path+'/references/fulltext',json={'doi':DOI}).raise_for_status().json()
        assert first['status']=='rate_limited' and first['fallback']=='metadata_only'
        assert first['source']['nature']=='bibliographic_metadata' and first['reading_scope']=='bibliographic_metadata_only'
        assert len(seen)==3 and clock.waits==[1]
        assert [attempt.get('will_retry') for attempt in first['attempts'][1:]]==[True,False]
        second=client.post(path+'/references/fulltext',json={'doi':DOI}).raise_for_status().json()
        assert second['fallback']=='saved_source' and second['source']['sha256']==first['source']['sha256']
        assert second['attempts'][-1]['status']=='deferred'
        assert len(seen)==4 and clock.waits==[1]


def test_discovery_respects_crossref_cooldown_from_material_search(monkeypatch,clock):
    seen=install_provider(monkeypatch,lambda request:httpx.Response(429,headers={'Retry-After':'20'}))
    limits=LiteratureBackoff()
    with pytest.raises(ProviderRateLimited):
        crossref_search('Interval sampling',retrieval=LiteratureRequest(limits))
    results,attempts=search_public('Sampling windows',backoff=limits)
    assert not results and [request.url.host for request in seen]==['api.crossref.org','api.openalex.org']
    assert [(row['provider'],row['status']) for row in attempts]==[
        ('OpenAlex','rate_limited'),('Crossref','deferred')]
    assert attempts[-1]['retry_at']==clock.now+20 and not clock.waits
