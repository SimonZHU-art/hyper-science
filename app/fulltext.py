"""Fetch openly licensed JATS from a fixed literature provider and preserve locators."""
import re
import xml.etree.ElementTree as ET
from urllib.parse import urlparse

import httpx

from app.connectors import canonical_doi
from app.literature_http import InvalidProviderReply, LiteratureRequest, json_object
from app.table_evidence import checked_columns, table_row_spans


EUROPE_PMC='https://www.ebi.ac.uk/europepmc/webservices/rest'
XML_LIMIT=8*1024*1024
LINK='{http://www.w3.org/1999/xlink}href'
MATH_TAGS={'inline-formula','disp-formula','math','tex-math'}


class FulltextUnavailable(Exception):
    def __init__(self,state):
        self.state=state


def _tex(node):
    choices={item.text.strip() for item in node.iter('tex-math') if item.text and item.text.strip()}
    return next(iter(choices)) if len(choices)==1 else ''


def _unresolved_math(node):
    if node.tag in MATH_TAGS:
        return not _tex(node)
    return any(_unresolved_math(child) for child in node)


def _text(node):
    def parts(item):
        if item.tag=='table-wrap':
            return
        if item.tag in MATH_TAGS:
            tex=_tex(item)
            yield f' {tex} ' if tex else ' [公式见原件] '
            return
        if item.tag in ('sup','sub'):
            marker='^' if item.tag=='sup' else '_'
            value=(item.text or '')+''.join(''.join(parts(child))+(child.tail or '') for child in item)
            yield f'{marker}({value})'
            return
        if item.tag=='xref' and item.get('ref-type')=='table-fn':
            marker=''.join(item.itertext()).strip()
            yield f' [{marker}] ' if marker else ' '
            return
        yield item.text or ''
        for child in item:
            yield from parts(child)
            yield child.tail or ''
    return ' '.join(''.join(parts(node)).split())


def _jats_table(wrap,number):
    prefix=f'正文表格 {number}'
    tables=wrap.findall('./table')
    if len(tables)!=1:
        return []
    table=tables[0]
    header_rows=table.findall('./thead/tr')
    rows=[]
    for child in table:
        if child.tag=='tr':
            rows.append(child)
        elif child.tag=='tbody':
            rows.extend(child.findall('./tr'))
    if not header_rows and rows and all(cell.tag=='th' for cell in rows[0]):
        header_rows,rows=rows[:1],rows[1:]
    if len(header_rows)!=1 or not rows or len(rows)>300 or table.findall('./tfoot/tr'):
        return []
    cells=[list(item) for item in [header_rows[0],*rows]]
    if any(cell.tag not in ('td','th') or cell.get('rowspan','1')!='1' or cell.get('colspan','1')!='1'
           or any(node.tag in ('table','table-wrap','graphic','inline-graphic') for node in cell.iter())
           or _unresolved_math(cell)
           for row in cells for cell in row):
        return []
    headers,*values=[[_text(cell) for cell in row] for row in cells]
    if not checked_columns(headers,values) or len(headers)>32 or any(
        len(value)>520 for row in [headers,*values] for value in row
    ):
        return []
    label=wrap.findtext('./label','')
    caption=' '.join(_text(item) for item in wrap.findall('./caption')).strip()
    notes=' '.join(_text(item) for item in wrap.findall('./table-wrap-foot')).strip()
    if len(label)+len(caption)+len(notes)>3000 or any(
        _unresolved_math(item) for item in [*wrap.findall('./caption'),*wrap.findall('./table-wrap-foot')]
    ):
        return []
    notes_locator=prefix+' · 脚注' if notes else None
    spans=table_row_spans(prefix,headers,values,scope='fulltext_table_row',label=label,caption=caption,
                         notes_locator=notes_locator)
    if not spans:
        return []
    if notes:
        spans.append({'locator':notes_locator,'text':notes,'reading_scope':'fulltext_table_note'})
    return spans


def parse_jats_document(raw,expected_doi):
    if len(raw)>XML_LIMIT or re.search(br'<!ENTITY\s',raw,re.I):
        raise FulltextUnavailable('unsupported_document')
    try:root=ET.fromstring(raw)
    except ET.ParseError as exc:raise FulltextUnavailable('unsupported_document') from exc
    for element in root.iter():
        if element.tag.startswith('{'):element.tag=element.tag.rsplit('}',1)[-1]
    articles=[root] if root.tag=='article' else list(root.findall('./article'))
    article=next((item for item in articles if any((node.text or '').strip().casefold()==expected_doi
                 for node in item.findall('./front/article-meta/article-id') if node.attrib.get('pub-id-type')=='doi')),None)
    if article is None:raise FulltextUnavailable('identity_mismatch')
    meta=article.find('./front/article-meta')
    licenses=[]
    for node in meta.findall('./permissions/license'):
        candidates=[node.get(LINK,''),*(item.get(LINK,'') for item in node.iter()),
                    *re.findall(r'https?://creativecommons\.org/[^\s<]+',' '.join(node.itertext()),re.I)]
        for url in candidates:
            url=url.rstrip('.,;)')
            parsed=urlparse(url)
            if parsed.scheme in ('http','https') and parsed.hostname in ('creativecommons.org','www.creativecommons.org') and re.fullmatch(
                r'/(?:licenses/(?:by|by-sa|by-nc|by-nc-sa|by-nd|by-nc-nd)|publicdomain/zero)/\d\.\d/?(?:deed\.[a-z-]+|legalcode)?',parsed.path,re.I
            ):
                licenses.append(url);break
    if not licenses:raise FulltextUnavailable('license_unverified')
    body=article.find('./body')
    if body is None:raise FulltextUnavailable('body_missing')
    pages=[]
    gaps=[]
    structured={'table-wrap','disp-formula'}
    nested={child for parent in body.iter() if parent.tag in structured for child in parent.iter() if child is not parent}
    for number,paragraph in enumerate(body.iter('p'),1):
        if paragraph in nested:
            continue
        if _unresolved_math(paragraph):
            gaps.append(f'正文段落 {number} 含无法保真显示的公式，请核对原件。')
        segment=_text(paragraph)
        if segment:
            pages.append({'locator':f'正文段落 {number}','text':segment,'reading_scope':'fulltext_paragraph'})
    for number,wrap in enumerate((item for item in body.iter('table-wrap') if item not in nested),1):
        spans=_jats_table(wrap,number)
        if spans:
            pages.extend(spans)
        else:
            gaps.append(f'正文表格 {number} 无法保真拆分为表格行，请核对原件。')
    for number,formula in enumerate((item for item in body.iter('disp-formula') if item not in nested),1):
        if tex:=_tex(formula):
            pages.append({'locator':f'正文公式 {number}','text':tex,'reading_scope':'fulltext_formula',
                          'formula_label':formula.findtext('./label','')})
        else:
            gaps.append(f'正文公式 {number} 缺少可保真的 TeX 原文，请核对原件。')
    if not pages and not gaps:raise FulltextUnavailable('body_missing')
    return pages,list(dict.fromkeys(licenses)),gaps


def parse_jats(raw,expected_doi):
    pages,licenses,_=parse_jats_document(raw,expected_doi)
    return pages,licenses


def get_open_fulltext(doi, *, retrieval=None):
    doi=canonical_doi(doi)
    retrieval=retrieval or LiteratureRequest()
    with httpx.Client(timeout=18,follow_redirects=False,headers={'User-Agent':'HyperScience open literature evidence'}) as client:
        params={'query':f'DOI:"{doi}"','format':'json','pageSize':12}
        with retrieval.get(client,'Europe PMC','open_text_lookup',EUROPE_PMC+'/search',params=params) as response:
            response.raise_for_status()
            result=json_object(response).get('resultList')
            items=result.get('result') if isinstance(result,dict) else None
            if not isinstance(items,list) or any(not isinstance(row,dict) for row in items):
                raise InvalidProviderReply('Europe PMC 未返回可读的检索记录')
        exact=[item for item in items if str(item.get('doi') or '').strip().casefold()==doi]
        available=next((row for row in exact if row.get('isOpenAccess')=='Y' and re.fullmatch(r'PMC\d+',str(row.get('pmcid') or ''))),None)
        if not available:raise FulltextUnavailable('access_restricted' if exact else 'not_indexed')
        pmc=available['pmcid']
        with retrieval.get(client,'Europe PMC','open_text_download',f'{EUROPE_PMC}/{pmc}/fullTextXML') as response:
            if response.status_code in (401,403):raise FulltextUnavailable('access_restricted')
            if response.status_code==404:raise FulltextUnavailable('body_missing')
            response.raise_for_status()
            data=bytearray()
            for chunk in response.iter_bytes(65536):
                data.extend(chunk)
                if len(data)>XML_LIMIT:raise FulltextUnavailable('unsupported_document')
    raw=bytes(data)
    _,licenses=parse_jats(raw,doi)
    return raw,{'doi':doi,'pmcid':pmc,'provider':'Europe PMC','license_links':licenses,
                'retrieval_scope':'fulltext_parsed','fulltext_read':False,
                'url':f'https://europepmc.org/articles/{pmc}','retrieved_at_provider':'Europe PMC REST'}
