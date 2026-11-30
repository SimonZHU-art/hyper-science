from io import BytesIO

from fastapi.testclient import TestClient
from pypdf import PdfWriter
import pytest

from app.main import create_app
from app.ocr import recognize_pdf_page
from test_active_crossover import BRIEF


def test_candidate_ocr_text_enters_search_only_after_page_review(tmp_path,monkeypatch):
    issued=[]

    def recognize(data,page):
        issued.append((data,page))
        return {'provider':'Fixture','text':'Sample count 91','lines':[{'confidence':0.92}]}

    monkeypatch.setattr('app.ocr.recognize_pdf_page',recognize)
    writer=PdfWriter()
    writer.add_blank_page(width=400,height=500)
    buffer=BytesIO()
    writer.write(buffer)
    original=buffer.getvalue()
    with TestClient(create_app(tmp_path/'ocr.db')) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        pid=client.post('/api/projects',json=BRIEF).raise_for_status().json()['project']['id']
        other=client.post('/api/projects',json=BRIEF).raise_for_status().json()['project']['id']
        path=f'/api/projects/{pid}'
        source=client.post(path+'/sources',files={'file':('scan.pdf',original,'application/pdf')},
            data={'rights':'local fixture with report pages'}).raise_for_status().json()
        path_source=path+f'/sources/{source["id"]}'
        assert client.post(f'/api/projects/{other}/sources/{source["id"]}/ocr',json={'page':1}).status_code==404
        assert client.post(path_source+'/ocr',json={'page':2}).status_code==422
        extracted=client.post(path_source+'/ocr',json={'page':1}).raise_for_status().json()
        assert extracted['sha256']==source['sha256']
        assert extracted['pages']==source['pages']
        assert client.post(path+'/search',json={'query':'Sample count'}).raise_for_status().json()==[]
        draft=extracted['ocr_pages'][0]['draft']
        statement={'action':'annotate','locator':'第1页 · OCR','quote':'Sample count 91','reason':'Local transcription'}
        assert client.post(path_source+'/review',json=statement).status_code==422
        assert client.post(path_source+'/ocr',json={'page':1}).status_code==200 and len(issued)==1
        action=path_source+'/ocr/1/review'
        response={'draft_sha256':draft['sha256'],'text':'Sample count 19 confirmed in the scanned record',
                  'confirmed_against_page':True}
        assert client.post(action,json={**response,'confirmed_against_page':False}).status_code==422
        assert client.post(action,json={**response,'draft_sha256':'0'*64}).status_code==422
        verified=client.post(action,json=response).raise_for_status().json()
        assert verified['pages'][0]['reading_scope']=='text_unavailable'
        assert verified['pages'][1]['reading_scope']=='ocr_reviewed'
        assert verified['ocr_pages'][0]['draft']['text']=='Sample count 91'
        assert verified['pages'][1]['text']==response['text']
        assert client.post(action,json=response).status_code==422
        assert client.get(path_source+'/content').raise_for_status().content==original
        hits=client.post(path+'/search',json={'query':'Sample count'}).raise_for_status().json()
        assert hits[0]['locator']=='第1页 · OCR' and hits[0]['kind']=='ocr_reviewed'
        assert client.post(path_source+'/review',json={**statement,'quote':'Sample count 19'}).status_code==200


def test_optional_engine_reads_a_raster_pdf_offline(monkeypatch):
    image_module=pytest.importorskip('PIL.Image')
    draw_module=pytest.importorskip('PIL.ImageDraw')
    font_module=pytest.importorskip('PIL.ImageFont')
    pytest.importorskip('rapidocr')
    pytest.importorskip('pypdfium2')
    pytest.importorskip('onnxruntime')
    image=image_module.new('RGB',(1000,1400),'white')
    font=font_module.load_default(size=55)
    draw_module.Draw(image).text((80,200),'Sample count 24 versus 18',font=font,fill='black')
    buffer=BytesIO()
    image.save(buffer,format='PDF')

    def forbid_network(*args,**kwargs):
        raise AssertionError('OCR attempted network IO')

    monkeypatch.setattr('requests.sessions.Session.request',forbid_network)
    monkeypatch.setattr('urllib.request.urlopen',forbid_network)
    result=recognize_pdf_page(buffer.getvalue(),1)
    assert 'Sample count 24 versus 18' in result['text']
    assert result['provider']=='RapidOCR' and len(result['model_fingerprints'])==3
    assert result['lines'][0]['confidence']>0.8
    assert all(0<=coordinate<=1 for point in result['lines'][0]['page_region'] for coordinate in point)
