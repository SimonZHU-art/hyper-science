from io import BytesIO
import json
import sqlite3

from fastapi.testclient import TestClient
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, NameObject
import pytest

from app.fulltext import parse_jats_document
from app.main import create_app
from test_active_crossover import BRIEF
import test_fulltext_evidence as fulltext_cases
from test_publication_identity import _pdf


STRUCTURED_JATS=fulltext_cases.JATS.replace(b'</sec></body>',br'''
<table-wrap><label>Table 3</label><caption><p>Dispatch results</p></caption>
<table><thead><tr><th>Trial arm</th><th>Delay (ms)</th></tr></thead>
<tbody><tr><th>Control</th><td>31.75</td></tr><tr><th>Modified</th><td>19.25</td></tr></tbody>
</table><table-wrap-foot><fn><p>Median across 12 trials.</p></fn></table-wrap-foot></table-wrap>
<p>Power factor is 10<sup>-3</sup>.</p>
<table-wrap><table><thead><tr><th colspan="2">Combined header</th></tr></thead>
<tbody><tr><td>Ambiguous value 987.1</td><td>45</td></tr></tbody></table></table-wrap>
<disp-formula><label>(1)</label><alternatives><math><mi>x</mi></math>
<tex-math><![CDATA[\alpha=\frac{a}{b}]]></tex-math></alternatives></disp-formula>
<disp-formula><math><mn>777</mn></math></disp-formula>
<p>Offset is <inline-formula><math><mn>123</mn></math></inline-formula> volts.</p>
</sec></body>''')


def grid_pdf():
    first=_pdf('Dispatch table')
    writer=PdfWriter(clone_from=PdfReader(BytesIO(first)))
    page=writer.pages[0]
    strokes=' '.join(f'30 {y} m 230 {y} l S' for y in (160,130,100,70))
    strokes+=' '+' '.join(f'{x} 70 m {x} 160 l S' for x in (30,130,230))
    cells=r'BT /F1 11 Tf 1 0 0 1 40 140 Tm (Trial arm) Tj 1 0 0 1 140 140 Tm (Delay \(ms\)) Tj '
    cells+='1 0 0 1 40 110 Tm (Control) Tj 1 0 0 1 140 110 Tm (31.75) Tj '
    cells+='1 0 0 1 40 80 Tm (Modified) Tj 1 0 0 1 140 80 Tm (19.25) Tj ET'
    stream=DecodedStreamObject()
    stream.set_data((strokes+' '+cells).encode())
    page[NameObject('/Contents')]=writer._add_object(stream)
    data=BytesIO()
    writer.write(data)
    return data.getvalue()


def project(client):
    client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
    pid=client.post('/api/projects',json=BRIEF).raise_for_status().json()['project']['id']
    return f'/api/projects/{pid}'


def upload_pdf(client,path,original):
    return client.post(path+'/sources',files={'file':('dispatch.pdf',original,'application/pdf')},
        data={'rights':'Local test document'}).raise_for_status().json()


def test_jats_keeps_cell_roles_and_tex_and_flags_ambiguous_layout():
    pages,licenses,gaps=parse_jats_document(STRUCTURED_JATS,fulltext_cases.DOI)
    assert licenses==[fulltext_cases.LICENSE]
    assert [row['locator'] for row in pages if row.get('table_row')]==['正文表格 1 · 第1行','正文表格 1 · 第2行']
    control=next(row for row in pages if row.get('table_row'))
    assert control['text']=='Trial arm: Control | Delay (ms): 31.75'
    assert control['table_row']=={'row':1,'label':'Table 3','caption':'Dispatch results','columns':['Trial arm','Delay (ms)'],
                                  'values':['Control','31.75'],'notes_locator':'正文表格 1 · 脚注'}
    assert any(row['text']=='Median across 12 trials.' and row['reading_scope']=='fulltext_table_note' for row in pages)
    assert any(row['text']==r'\alpha=\frac{a}{b}' and row['formula_label']=='(1)' for row in pages)
    assert any('10^(-3)' in row['text'] for row in pages)
    assert any('Offset is [公式见原件] volts.'==row['text'] for row in pages)
    assert all('987.1' not in row['text'] and '777' not in row['text'] and '123' not in row['text'] for row in pages)
    assert any('正文表格 2' in reason for reason in gaps) and any('正文公式 2' in reason for reason in gaps)


def test_earlier_jats_import_adds_structured_rows_without_rewriting_citations(tmp_path,monkeypatch):
    monkeypatch.setattr(fulltext_cases,'JATS',STRUCTURED_JATS)
    requests=fulltext_cases.provider_client(monkeypatch)
    db_path=tmp_path/'evidence.db'
    with TestClient(create_app(db_path)) as client:
        path=project(client)
        result=client.post(path+'/references/fulltext',json={'doi':fulltext_cases.DOI}).raise_for_status().json()
        sid=result['source']['id']
        source_path=path+'/sources/'+sid
        original=next(row for row in result['source']['pages'] if row['locator']=='正文段落 1')
        with sqlite3.connect(db_path) as db:
            data=json.loads(db.execute('SELECT payload FROM research_sources WHERE id=?',(sid,)).fetchone()[0])
            data['metadata'].pop('structured_spans')
            data['pages']=[original]
            data['gaps']=[]
            db.execute('UPDATE research_sources SET payload=? WHERE id=?',(json.dumps(data),sid))
            db.execute('DELETE FROM research_text WHERE source_id=? AND locator!=?',(sid,original['locator']))
        before=len(requests)
        enriched=client.post(source_path+'/structured-spans').raise_for_status().json()
        assert len(requests)==before
        assert enriched['pages'][0]==original
        assert enriched['sha256']==result['source']['sha256']
        assert client.get(source_path+'/content').content==STRUCTURED_JATS
        assert client.post(source_path+'/structured-spans').raise_for_status().json()==enriched
        hits=client.post(path+'/search',json={'query':'31.75'}).raise_for_status().json()
        assert len(hits)==1 and hits[0]['kind']=='fulltext_table_row'
        payload={'action':'annotate','reason':'Verify median delay','quote':'Delay (ms): 31.75'}
        assert client.post(source_path+'/review',json={**payload,'locator':'正文表格 1 · 第2行'}).status_code==422
        assert client.post(source_path+'/review',json={**payload,'locator':hits[0]['locator']}).status_code==200


def test_pdf_grid_is_extracted_offline_and_rows_require_confirmation(tmp_path):
    pytest.importorskip('pdfplumber')
    original=grid_pdf()
    with TestClient(create_app(tmp_path/'evidence.db')) as client:
        path=project(client)
        uploaded=upload_pdf(client,path,original)
        base=path+'/sources/'+uploaded['id']
        endpoint=base+'/tables/1'
        drafted=client.post(endpoint+'/draft').raise_for_status().json()
        assert drafted['pages']==uploaded['pages']
        draft=drafted['pdf_tables'][0]['draft']
        assert draft['tables'][0]['cells']==[['Trial arm','Delay (ms)'],['Control','31.75'],['Modified','19.25']]
        assert client.post(endpoint+'/draft').raise_for_status().json()==drafted
        assert client.get(endpoint+'/image').raise_for_status().content.startswith(b'\x89PNG')
        locator='第1页 · 已核对表格 1 · 第1行'
        annotation={'action':'annotate','reason':'Verify reported delay','quote':'Delay (ms): 31.75','locator':locator}
        assert client.post(base+'/review',json=annotation).status_code==422
        body={'label':'Table 1','notes':'Median across 12 trials.','headers':draft['tables'][0]['cells'][0],
              'rows':draft['tables'][0]['cells'][1:],'source_sha256':uploaded['sha256'],'draft_sha256':draft['sha256'],
              'draft_number':1,'confirmed_against_page':True}
        for change in ({'confirmed_against_page':False},{'draft_sha256':'0'*64},{'source_sha256':'0'*64},
                       {'headers':['Delay','delay']},{'rows':[['Control']]}):
            assert client.post(endpoint+'/review',json={**body,**change}).status_code==422
        assert client.post(base+'/tables/2/review',json=body).status_code==422
        checked=client.post(endpoint+'/review',json=body).raise_for_status().json()
        assert client.post(endpoint+'/review',json=body).raise_for_status().json()==checked
        assert client.post(endpoint+'/review',json={**body,'label':'Duplicate draft'}).status_code==422
        assert client.post(base+'/review',json=annotation).status_code==200
        assert client.post(base+'/review',json={**annotation,'quote':'Delay (s): 31.75'}).status_code==422
        hits=client.post(path+'/search',json={'query':'31.75'}).raise_for_status().json()
        assert [hit['locator'] for hit in hits if hit['kind']=='pdf_table_reviewed']==[locator]
        assert client.get(base+'/content').content==original


def test_pdf_manual_transcription_and_revocation(tmp_path,monkeypatch):
    def unavailable(*args):
        raise AssertionError('Manual transcription should not call the extractor')
    monkeypatch.setattr('app.pdf_tables.extract_pdf_table_drafts',unavailable)
    with TestClient(create_app(tmp_path/'evidence.db')) as client:
        path=project(client)
        other=project(client)
        uploaded=upload_pdf(client,path,_pdf('Scanned table placeholder'))
        suffix='/sources/'+uploaded['id']
        body={'label':'Manual Table','headers':['Trial arm','Count'],'rows':[['Control','SecondaryUnique']],
              'source_sha256':uploaded['sha256'],'confirmed_against_page':True}
        assert client.post(other+suffix+'/tables/1/review',json=body).status_code==404
        verified=client.post(path+suffix+'/tables/1/review',json=body).raise_for_status().json()
        assert len(verified['pdf_tables'][0]['reviews'])==1 and 'draft' not in verified['pdf_tables'][0]
        assert client.post(path+'/search',json={'query':'SecondaryUnique'}).raise_for_status().json()
        client.post(path+suffix+'/review',json={'action':'exclude','reason':'Authorization withdrawn'}).raise_for_status()
        assert client.post(path+'/search',json={'query':'SecondaryUnique'}).raise_for_status().json()==[]
        assert client.post(path+suffix+'/tables/1/review',json={**body,'label':'Further table'}).status_code==422
