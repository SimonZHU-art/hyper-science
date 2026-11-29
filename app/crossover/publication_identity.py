"""Conservative publication identity checks for localized full-text contrast."""
import re
from urllib.parse import urlsplit

from app.evidence import normalized_text, public_source_key


EDITION_RELATIONS = {'is-preprint-of','has-preprint','is-version-of','has-version','is-identical-to','is-same-as'}
ARXIV = r'(?:[0-9]{4}\.[0-9]{4,5}|[a-z][a-z.-]*/[0-9]{7})'
ARXIV_LABEL = re.compile(r'(?<![\w.])(?:arxiv:\s*|https?://arxiv\.org/(?:abs|pdf)/)('
                         +ARXIV+r')(v[1-9][0-9]*)?(?:\.pdf)?(?![\w/-]|\.[\w])',re.I)


def _landing(record):
    for raw in (record.get('landing_url'),record.get('url')):
        if not isinstance(raw,str):
            continue
        value=raw.strip().rstrip('/')
        try:
            parsed=urlsplit(value)
        except ValueError:
            continue
        if (parsed.scheme in ('http','https') and parsed.hostname and not parsed.username and not parsed.password
            and not parsed.query and not parsed.fragment and len(parsed.path)>1
            and parsed.hostname not in ('doi.org','dx.doi.org','openalex.org','api.openalex.org')):
            return value
    return ''


def publication_identifier(record):
    if record.get('doi'):
        doi=public_source_key(record).removeprefix('doi:')
        if doi.startswith('10.48550/arxiv.'):
            marker='arxiv:'+doi.removeprefix('10.48550/arxiv.')
            if ARXIV_LABEL.fullmatch(marker):
                return 'arxiv',marker
        return 'doi',doi
    url=_landing(record)
    if match:=ARXIV_LABEL.fullmatch(url):
        return 'arxiv','arxiv:'+match[1].lower()+(match[2] or '').lower()
    return ('repository_url',url) if url else (None,None)


def material_identity(source):
    """Freeze only the identity evidence required to repeat the check."""
    if source['nature']=='open_access_fulltext':
        metadata=source.get('metadata') or {}
        return {'kind':'verified_fulltext','record':{key:metadata[key] for key in
                ('doi','url','title','version_links') if key in metadata}}
    if source['nature']=='user_provided' and source['mime']=='application/pdf':
        pages=source.get('pages',[])
        # The reviewed first-page OCR is local evidence when original text is absent.
        cover=next((row for row in pages if row['locator']=='第1页' and row['text'].strip()),None)
        if cover is None:
            cover=next((row for row in pages if row['locator']=='第1页 · OCR' and row['text'].strip()),None)
        if cover:
            return {'kind':'pdf_cover','text':cover['text'][:12000],'locator':cover['locator']}
    return None


def _link(left,right):
    for source,other in ((left,right),(right,left)):
        if not source.get('doi') or not other.get('doi'):
            continue
        if any(item.get('relation') in EDITION_RELATIONS and item.get('doi') and
               public_source_key(item)==public_source_key(other) for item in source.get('version_links',[])):
            return True
    return False


def _cover_identifier(record,text):
    kind,value=publication_identifier(record)
    if not value or not record.get('title') or normalized_text(record['title']) not in normalized_text(text):
        return None
    if kind=='arxiv':
        expected=ARXIV_LABEL.fullmatch(value)
        found={(match[1].lower(),(match[2] or '').lower()) for match in ARXIV_LABEL.finditer(text)
               if match[1].lower()==expected[1]}
        if len(found)==1:
            base,version=next(iter(found))
            if version or not expected[2]:
                return 'arxiv:'+base+version
        return None
    # Preserve URL path case, and keep longer identifiers from matching a prefix.
    if kind=='doi':
        text=normalized_text(text)
    prefix=r'(?:https?://(?:dx\.)?doi\.org/)?' if kind=='doi' else ''
    if re.search(r'(?<![\w./-])'+prefix+re.escape(value)+r'(?![\w/?#&%:-]|\.[\w])',text):
        return value
    return None


def match_publication(work,material,records):
    if not material or not publication_identifier(work)[1]:
        return None
    work_key=public_source_key(work)
    if material['kind']=='verified_fulltext':
        edition=material['record']
        if not edition.get('doi'):
            return None
        edition_key=public_source_key(edition)
        linked=edition_key!=work_key
        edition_source_id=None
        if linked and not _link(work,edition):
            indexed=next((row for row in records if row.get('doi') and public_source_key(row)==edition_key
                          and _link(work,row)),None)
            if not indexed:
                return None
            edition_source_id=indexed['id']
        return {'basis':'verified_doi','related_version':linked,'edition_key':edition_key,
                'edition_identifier':edition_key.removeprefix('doi:'),'edition_source_id':edition_source_id}
    editions={work_key:work}
    for record in records:
        if _link(work,record):
            editions.setdefault(public_source_key(record),record)
    for item in work.get('version_links',[]):
        if item.get('doi') and item.get('relation') in EDITION_RELATIONS:
            # Without an indexed title for the other edition, require the
            # selected title on its cover as well as its distinct DOI.
            editions.setdefault(public_source_key(item),{'doi':item['doi'],'title':work['title']})
    matches=[]
    for key,edition in editions.items():
        identifier=_cover_identifier(edition,material['text'])
        if identifier:
            kind,expected=publication_identifier(edition)
            version_changed=kind=='arxiv' and bool(re.search(r'v[1-9][0-9]*$',expected)) and identifier!=expected
            matches.append({'basis':kind,'related_version':key!=work_key or version_changed,'edition_key':key,
                            'edition_identifier':identifier,'edition_source_id':edition.get('id')})
    return matches[0] if len(matches)==1 else None
