"""Use the arXiv Atom API as a bounded, category-checked literature fallback."""
import re
from threading import Lock
import time
import xml.etree.ElementTree as ET

from app.connectors import canonical_doi
from app.crossover.discipline import ARXIV_FIELDS, arxiv_taxonomy
from app.literature_http import InvalidProviderReply


ENDPOINT='https://export.arxiv.org/api/query'
NAMES={'atom':'http://www.w3.org/2005/Atom','arxiv':'http://arxiv.org/schemas/atom'}
ID=re.compile(r'https?://arxiv\.org/abs/((?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})(?:v[1-9]\d*)?)')
LOCK=Lock()
_next_request=0


def _search_expression(query,field_id):
    ignored={'and','or','not','the','with','of','for','in','to','from','versus'}
    terms=list(dict.fromkeys(word for word in re.findall(r'[a-z0-9]{2,}',query.lower()) if word not in ignored))[:8]
    if not terms:
        return None
    categories=' OR '.join('cat:'+pattern for pattern in ARXIV_FIELDS[field_id][1])
    rest=' OR '.join('all:'+word for word in terms[1:])
    keywords='all:'+terms[0]+(f' AND ({rest})' if rest else '')
    return f'({categories}) AND {keywords}'


def _feed(response):
    body=bytearray()
    for chunk in response.iter_bytes(chunk_size=16_384):
        body.extend(chunk)
        if len(body)>524_288:
            raise InvalidProviderReply('arXiv 返回超出大小限制')
    try:
        source=body.decode('utf-8-sig')
        if re.search(r'<!DOCTYPE|<!ENTITY',source,re.IGNORECASE):
            raise InvalidProviderReply('arXiv 返回不支持的 XML 声明')
        result=ET.fromstring(source)
    except (UnicodeError,ET.ParseError) as exc:
        raise InvalidProviderReply('arXiv 未返回有效 Atom 文献记录') from exc
    if result.tag!='{'+NAMES['atom']+'}feed':
        raise InvalidProviderReply('arXiv 未返回 Atom 文献列表')
    return result


def search_arxiv(client,retrieval,query,limit,field_id,min_year):
    expression=_search_expression(query,field_id)
    if not expression:
        return []
    global _next_request
    params={'search_query':expression,'max_results':min(24,limit*2),'sortBy':'relevance'}
    # Serialize this provider across local discovery workers and pace requests.
    with LOCK:
        delay=_next_request-time.monotonic()
        if delay>0:
            time.sleep(delay)
        _next_request=time.monotonic()+3
        with retrieval.get(client,'arXiv','discovery_search',ENDPOINT,params=params,retry_short=False) as response:
            response.raise_for_status()
            feed=_feed(response)
    records=[]
    seen=set()
    for entry in feed.findall('atom:entry',NAMES):
        def value(tag):
            return ' '.join(entry.findtext(tag,'',NAMES).split())
        match=ID.fullmatch(value('atom:id'))
        primary=entry.find('arxiv:primary_category',NAMES)
        category=primary.get('term','') if primary is not None else ''
        taxonomy=arxiv_taxonomy(category,field_id)
        title,abstract=value('atom:title'),value('atom:summary')
        year=value('atom:published')[:4]
        if not match or not taxonomy or len(title)<4 or not abstract or not year.isdecimal():
            continue
        identifier=match[1]
        if identifier in seen or (min_year is not None and int(year)<min_year):
            continue
        seen.add(identifier)
        url=f'https://arxiv.org/abs/{identifier}'
        try:
            doi=canonical_doi(value('arxiv:doi'))
        except ValueError:
            doi=None
        records.append({'title':title[:400],'doi':'','url':url,'landing_url':url,'year':int(year),'abstract':abstract[:2200],
                        'topic':category,'lead_author':value('atom:author/atom:name')[:200],
                        'version_links':[{'relation':'is-preprint-of','doi':doi}] if doi else [],
                        'taxonomy':taxonomy,'taxonomy_provider':'arXiv primary category','source_category':category,
                        'requested_field_id':field_id,'provider':'arXiv','retrieval_scope':'abstract_only',
                        'fulltext_read':False,'retrieved_at':time.time(),
                        'rights':'Public preprint metadata and abstract; full text and redistribution rights have not been verified.'})
        if len(records)>=limit:
            break
    return records
