import httpx

from app import arxiv_search
from app.crossover import functions
from app.crossover.discipline import classify


FEED='''<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
<entry><id>http://arxiv.org/abs/2611.12345v2</id>
<title>Disjoint paths and robust connectivity</title>
<summary>Two disjoint paths can preserve connectivity under an isolated edge failure.</summary>
<published>2026-11-01T00:00:00Z</published><author><name>Example Researcher</name></author>
<arxiv:primary_category term="math.CO"/><category term="math.CO"/></entry>
<entry><id>https://arxiv.org/abs/2610.12345</id>
<title>Cross-listed computer network protocol</title><summary>A network protocol reroutes packets.</summary>
<published>2026-10-01T00:00:00Z</published>
<arxiv:primary_category term="cs.NI"/><category term="math.CO"/></entry></feed>'''


def test_arxiv_fallback_uses_primary_field_and_requires_search_consent(monkeypatch):
    requests=[]

    def reply(request):
        requests.append(request)
        host=request.url.host
        if host=='api.openalex.org':
            return httpx.Response(429,headers={'Retry-After':'38'})
        if host=='export.arxiv.org':
            assert request.url.path=='/api/query'
            assert 'cat:math.*' in request.url.params['search_query']
            return httpx.Response(200,content=FEED.encode('utf-8'))
        return httpx.Response(200,json={'message':{'items':[{'title':['Fallback title'],'DOI':'10.5555/example'}]}})

    client=httpx.Client
    monkeypatch.setattr(functions.httpx,'Client',lambda **opts:client(transport=httpx.MockTransport(reply),**opts))
    monkeypatch.setattr(arxiv_search,'_next_request',0)
    records,attempts=functions.search_public('disjoint paths connectivity',3,26,allow_arxiv=True)
    assert [r.url.host for r in requests]==['api.openalex.org','export.arxiv.org']
    assert [(a['provider'],a['status']) for a in attempts]==[('OpenAlex','rate_limited'),('arXiv','completed')]
    source,=records
    assert source['url']=='https://arxiv.org/abs/2611.12345v2'
    assert source['abstract'] and not source['fulltext_read'] and not source['doi']
    native={'source_object':'disjoint paths','system_kind':'mathematical_formal'}
    target={'field_id':18,'system_kind':'social_organization'}
    assert classify(native,source,target)['classification']=='cross_domain_candidate'
    assert classify(native,{**source,'source_category':'cs.NI'},target)['classification']=='unverified_source'
    assert classify(native,source,{**target,'field_id':26})['classification']=='same_domain_reference'

    requests.clear()
    records,_=functions.search_public('disjoint paths connectivity',3,26)
    assert [r.url.host for r in requests]==['api.openalex.org','api.crossref.org']
    assert records[0]['retrieval_scope']=='metadata_only'
