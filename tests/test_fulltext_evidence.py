import httpx
import pytest
from fastapi.testclient import TestClient

from app.connectors import crossref_work
from app.fulltext import FulltextUnavailable, parse_jats
from app.literature import literature_groups, screen_literature
from app.main import create_app
from test_active_crossover import BRIEF


DOI = '10.5555/article-test'
LICENSE = 'https://creativecommons.org/licenses/by/4.0/'
QUOTE = 'The comparison identifies the effect of different sampling intervals.'
JATS = f'''<article xmlns:xlink="http://www.w3.org/1999/xlink">
<front><article-meta><article-id pub-id-type="doi">{DOI}</article-id>
<permissions><license xlink:href="{LICENSE}"/></permissions>
<abstract><p>This is the summary.</p></abstract></article-meta></front>
<body><sec><p>{QUOTE}</p><p>Parameter measurements use different units.</p></sec></body>
</article>'''.encode()


def provider_client(monkeypatch, *, expected=DOI, result='open'):
    requests = []
    client_type = httpx.Client

    def respond(request):
        requests.append(request)
        if request.url.host == 'api.crossref.org':
            if expected == 'missing':
                return httpx.Response(404)
            return httpx.Response(200, json={'message': {'DOI': expected, 'title': ['Interval sampling'],
                'relation': {'has-preprint': [{'id-type':'doi','id':'10.5555/preprint'}]}}})
        if request.url.path.endswith('/search'):
            return httpx.Response(200, json={'resultList': {'result': [
                {'doi': DOI, 'isOpenAccess': 'N' if result == 'restricted' else 'Y', 'pmcid': 'PMC1234567'}
            ]}})
        if result == 'rate':
            return httpx.Response(429, headers={'Retry-After':'90'})
        return httpx.Response(200, content=JATS if result == 'open' else JATS.replace(DOI.encode(), b'10.5555/different'))

    monkeypatch.setattr(httpx, 'Client', lambda **kwargs: client_type(transport=httpx.MockTransport(respond), **kwargs))
    return requests


def test_doi_registry_validates_identity(monkeypatch):
    requests = provider_client(monkeypatch)
    assert crossref_work('https://doi.org/10.5555/Article-Test')['version_links'] == [
        {'relation':'has-preprint','doi':'10.5555/preprint'}
    ]
    assert requests[0].url.raw_path.endswith(b'10.5555%2Farticle-test')
    with pytest.raises(ValueError, match='有效 DOI'):
        crossref_work('https://example.test/paper')
    assert len(requests) == 1
    monkeypatch.undo()
    provider_client(monkeypatch, expected='10.5555/another')
    with pytest.raises(ValueError, match='不同的 DOI'):
        crossref_work(DOI)
    monkeypatch.undo()
    provider_client(monkeypatch, expected='missing')
    with pytest.raises(KeyError, match='未核实'):
        crossref_work(DOI)


def test_jats_requires_exact_identity_license_and_body():
    pages, licenses = parse_jats(JATS, DOI)
    assert licenses == [LICENSE] and pages[0]['text'] == QUOTE
    assert all(page['reading_scope']=='fulltext_paragraph' for page in pages)
    assert all('summary' not in page['text'] for page in pages)
    for invalid, state in [
        (JATS.replace(DOI.encode(), b'10.5555/another'), 'identity_mismatch'),
        (JATS.replace(LICENSE.encode(), b'https://creativecommons.org.example/licenses/by/4.0/'), 'license_unverified'),
        (JATS.split(b'<body>')[0] + b'</article>', 'body_missing'),
        (b'<!DOCTYPE article [<!ENTITY sample "example">]>' + JATS, 'unsupported_document'),
    ]:
        with pytest.raises(FulltextUnavailable) as error:
            parse_jats(invalid, DOI)
        assert error.value.state == state


def test_work_group_preserves_versions_and_distinguishes_clear_title_collisions():
    rows = [
        {'doi':DOI,'title':'Shared heading','lead_author':'J. Doe','year':2025},
        {'doi':'10.5555/preprint','title':'Earlier heading','version_links':[{'relation':'is-preprint-of','doi':DOI}]},
        {'doi':'10.4444/different','title':'Shared heading','lead_author':'J. Doe','year':2025},
        {'title':'Shared heading','lead_author':'J. Doe','year':2025,'url':'https://example.test/ambiguous'},
        {'doi':'10.5555/other','title':'Unambiguous heading','lead_author':'A. Doe','year':2025},
        {'title':'Unambiguous heading','lead_author':'A. Doe','year':2025,'url':'https://example.test/record'},
        {'doi':'https://doi.org/10.5555/Article-Test','title':'Shared heading'},
    ]
    assert literature_groups(rows) == [[0,1,6],[2],[3],[4,5]]


def test_public_semantic_reranking_keeps_provider_ranks_and_logs_language_model_receipt(monkeypatch):
    def embed(query, documents):
        assert query=='应急补给'
        assert documents==['Irrelevant title', 'Network redundancy Dispatch at disruption', 'Distributed shelters']
        return [0.2,0.9,0.6],{'status':'completed','count':3,'external_calls':0}
    monkeypatch.setattr('app.literature.semantic_scores',embed)
    items=[{'title':'Irrelevant title'},{'title':'Network redundancy','abstract':'Dispatch at disruption'},
           {'title':'Distributed shelters'}]
    ranked, receipt=screen_literature('应急补给',items)
    assert ranked[0]==items[1]
    assert receipt['records'][0]['provider_rank']==2 and receipt['records'][0]['semantic_rank']==1
    assert receipt['backend']['external_calls']==0


@pytest.mark.parametrize(('case','state'), [('open','fulltext_parsed'), ('restricted','access_restricted'),
                                           ('rate','rate_limited'), ('wrong','identity_mismatch')])
def test_fulltext_route_preserves_exact_reading_scope(tmp_path, monkeypatch, case, state):
    requests = provider_client(monkeypatch, result=case)
    with TestClient(create_app(tmp_path/'library.db')) as client:
        client.headers['X-CSRF-Token'] = client.get('/api/session').json()['csrf']
        pid = client.post('/api/projects', json=BRIEF).raise_for_status().json()['project']['id']
        path = f'/api/projects/{pid}'
        result = client.post(path+'/references/fulltext', json={'doi':DOI}).raise_for_status().json()
        assert result['status'] == state
        source = result['source']
        assert source['metadata']['fulltext_read'] is False
        if state == 'fulltext_parsed':
            assert source['nature'] == 'open_access_fulltext'
            assert source['pages'][0]['locator'] == '正文段落 1'
            assert source['metadata']['license_links'] == [LICENSE]
            content = client.get(path+f'/sources/{source["id"]}/content').raise_for_status()
            assert content.content == JATS
            review = path+f'/sources/{source["id"]}/review'
            statement = {'action':'annotate','reason':'Identify exact quotation location','quote':QUOTE}
            assert client.post(review,json={**statement,'locator':'正文段落 2'}).status_code == 422
            assert client.post(review,json={**statement,'locator':'正文段落 1'}).raise_for_status().json()['history'][0]['quote'] == QUOTE
            again = client.post(path+'/references/fulltext', json={'doi':DOI}).raise_for_status().json()
            assert again['source']['id'] == source['id']
        else:
            assert source['nature'] == 'bibliographic_metadata'
            assert QUOTE not in source['pages'][0]['text']
            assert source['pages'][0]['reading_scope'] == 'bibliographic_metadata'
        if state == 'access_restricted':
            assert not any(request.url.path.endswith('/fullTextXML') for request in requests)
        if state == 'rate_limited':
            assert result['http_status'] == 429 and result['retry_after'] == '90'
