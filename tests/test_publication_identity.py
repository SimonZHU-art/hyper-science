import io
import json
import subprocess
import sys
import zipfile

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from app.crossover.increment import MODES, assess_increment
from app.crossover.publication_identity import match_publication, publication_identifier
from app.main import create_app
from app.serialization import digest
from test_fulltext_evidence import DOI, JATS, LICENSE, QUOTE
from test_prior_contrasts import indexed_search
from test_study_workspace import build, directional, search_current


def _pdf(*lines):
    writer=PdfWriter()
    page=writer.add_blank_page(width=650,height=360)
    font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),
                           NameObject('/BaseFont'):NameObject('/Helvetica')})
    page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({
        NameObject('/F1'):writer._add_object(font)
    })})
    stream=DecodedStreamObject()
    escaped=[line.replace('\\','\\\\').replace('(','\\(').replace(')','\\)') for line in lines]
    stream.set_data(('BT /F1 12 Tf 15 330 Td 20 TL '+' T* '.join(f'({line}) Tj' for line in escaped)+' ET').encode())
    page[NameObject('/Contents')]=writer._add_object(stream)
    data=io.BytesIO()
    writer.write(data)
    return data.getvalue()


def repository_search(query,limit,field_id=None,*,min_year=None):
    items,attempts=search_current(query,limit,field_id,min_year=min_year)
    results=[]
    for item in items:
        identifier=int(digest(item['title'])[:12],16)
        results.append({**item,'doi':'','url':f'https://openalex.org/W{identifier}',
            'landing_url':f'https://arxiv.org/abs/2310.{identifier%100000:05d}v1'})
    return results,attempts


def test_cover_identifiers_and_edition_links_are_specific():
    def cover(text):
        return {'kind':'pdf_cover','locator':'第1页','text':text}

    work={'id':'one','title':'Publication record','doi':'10.5555/base'}
    edition={'id':'two','title':'Revised final paper','doi':'10.5555/final',
             'version_links':[{'relation':'is-version-of','doi':'10.5555/base'}]}
    assert match_publication(work,cover('Publication record\nhttps://doi.org/10.5555/base.'),[])['related_version'] is False
    assert not match_publication(work,cover('Publication record\nhttps://doi.org/10.5555/base-extra'),[])
    assert not match_publication(work,cover('Revised final paper\n10.5555/final'),[])
    assert match_publication(work,cover('Revised final paper\n10.5555/final'),[edition])['edition_source_id']=='two'
    assert not match_publication(work,cover('Revised final paper\n10.5555/final'),[
        {**edition,'version_links':[{'relation':'references','doi':'10.5555/base'}]}])
    assert not match_publication(work,cover('Another publication\n10.5555/base'),[])
    URL='https://repository.example.org/working-papers/Volume-2'
    report={'title':'Publication record','url':URL}
    assert match_publication(report,cover(f'Publication record\n{URL}'),[])['basis']=='repository_url'
    assert not match_publication(report,cover(f'Publication record\n{URL}7'),[])
    assert not publication_identifier({'url':'https://openalex.org/W123'})[1]
    arxiv={'title':'Publication record','landing_url':'http://arxiv.org/abs/0705.0001v1'}
    assert not match_publication(arxiv,cover('Publication record\narXiv:0705.0001v1'),[])['related_version']
    assert match_publication(arxiv,cover('Publication record\narXiv:0705.0001v2.'),[])['related_version']
    assert not match_publication(arxiv,cover('Publication record\narXiv:0705.0001v1 and arXiv:0705.0001v2'),[])
    legacy={'title':'Publication record','landing_url':'https://arxiv.org/abs/hep-th/9901001'}
    assert match_publication(legacy,cover('Publication record\narXiv:hep-th/9901001v2'),[])['edition_identifier']=='arxiv:hep-th/9901001v2'
    prior={'matrix':[{'source_id':'one','assessment':'overlap_to_verify'}],
           'coverage':[{'mode':mode,'status':'completed'} for mode in MODES]}
    comparison={'prior_source_id':'one','prediction_index':0,'relation':'distinct','prior_method':'Verified baseline',
                'evidence':{'source_key':'file:local-copy','publication_key':'doi:10.5555/base',
                            'publication_identity':{'edition_key':'doi:10.5555/final'}}}
    prediction={'issues':[],'control':'Verified baseline'}
    assert assess_increment(prior,[comparison],[prediction],[])['state']=='documented_difference'
    assert assess_increment(prior,[comparison],[prediction],['doi:10.5555/final'])['rows'][0]['status']=='evidence_unavailable'


@pytest.mark.parametrize('repository',[False,True])
def test_linked_edition_can_support_scoped_review_and_replay(tmp_path,repository):
    store,pid,discovery=build(tmp_path,search=repository_search if repository else indexed_search)
    try:
        candidate=store.candidates(pid)[0]
        prior_id=next(row['source_id'] for row in candidate['prior_work']['matrix'] if row.get('typed_structure_match'))
        work=next(row for row in discovery['result']['sources'] if row['id']==prior_id)
        if repository:
            printed=publication_identifier(work)[1][:-1]+'2'
            source=store.ingest(pid,'repository-edition.pdf',_pdf(work['title'],printed,QUOTE),'fixture research permission')
            wrong=store.ingest(pid,'different-repository.pdf',_pdf(work['title'],'arXiv:2201.00001v2',QUOTE),'fixture')
            edition=printed
        else:
            edition='10.5555/revised-edition'
            source=store.ingest(pid,'published-edition.xml',JATS.replace(DOI.encode(),edition.encode()),LICENSE,
                'open_access_fulltext',{'doi':edition,'provider':'Europe PMC','title':'Linked edition title',
                    'version_links':[{'relation':'is-version-of','doi':work['doi']}]})
            wrong=store.ingest(pid,'unlinked-edition.xml',JATS,LICENSE,'open_access_fulltext',
                               {'doi':DOI,'provider':'Europe PMC','title':work['title']})
        locator=next(row['locator'] for row in source['pages'] if QUOTE in row['text'])
        evidence={'source_id':source['id'],'locator':locator,'quote':QUOTE,'scope':'project_material'}
    finally:
        store.close()
    base=f'/api/projects/{pid}'
    path=base+f'/candidates/{candidate["id"]}'
    prediction={**directional(prior_id),'source_scope':'discovery_source'}
    contrast={'prior_source_id':prior_id,'relation':'distinct','increment':'prediction','prediction_index':0,
              'prior_method':prediction['control'],'research_difference':'Compare the prior control using the same score.',
              'remaining_question':'Does the proposed difference hold on held-out cases?', 'evidence':evidence}
    proposal={'expected_mapping_sha256':candidate['transfer_sha256'],'expected_version':0,
              'hypothesis':'The named interventions decrease the observed score.',
              'competing_hypothesis':'The observed score is unchanged under both interventions.',
              'minimum_experiment':'Compare two matched groups under one scoring protocol.',
              'resources':'Local data and scoring resources are registered.',
              'predictions':[prediction]}

    with TestClient(create_app(tmp_path/'study.db')) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        options=client.get(path+'/study').raise_for_status().json()['prior_publications']
        assert next(row for row in options if row['id']==prior_id)['identifier']==publication_identifier(work)[1]
        def freeze(row):
            return client.post(path+'/study/versions',json={**proposal,'prior_contrasts':[row]})
        assert freeze(contrast).status_code==422
        contrast['version_note']='I verified the comparator on the original method page in the cited edition.'
        assert freeze({**contrast,'evidence':{**evidence,'source_id':wrong['id']}}).status_code==422
        study=freeze(contrast).raise_for_status().json()['study']
        assert study['increment_comparison']['state']=='documented_difference'
        receipt=study['plan']['prior_contrasts'][0]['evidence']['publication_identity']
        assert receipt['related_version'] and receipt['edition_identifier']==edition
        review={'expected_version':1,'kind':'method','subject':'increment_review','verdict':'met',
                'reason':'Both methods were reviewed against the same observed outcome.',
                'expected_study_sha256':study['plan']['sha256'],'evidence':evidence}
        client.post(path+'/transfer/reviews',json=review).raise_for_status()
        def verdict():
            result=client.get(base+'/comparison',params={'discovery_id':discovery['id']}).raise_for_status().json()
            return result['items'][0]['assessment']['rules']['DN06']
        assert verdict()=='met'
        asset=client.post(base+f'/discoveries/{discovery["id"]}/assets',json={
            'title':'Cited edition and context','note':'version verification fixture','candidate_id':candidate['id']}).raise_for_status().json()
        raw=client.get(base+f'/assets/{asset["id"]}/export').raise_for_status().content
        with zipfile.ZipFile(io.BytesIO(raw)) as bundle:
            target=tmp_path/'portable'
            bundle.extractall(target)
        check=subprocess.run([sys.executable,'recheck.py'],cwd=target,capture_output=True,timeout=25)
        assert check.returncode==0,check.stderr.decode(errors='replace')
        assert json.loads(check.stdout)['prior_comparisons_replayed']==1
        client.post(base+f'/sources/{source["id"]}/review',json={
            'action':'exclude','reason':'The cited edition needs to be checked again.'}).raise_for_status()
        assert verdict()=='unknown'
        assert client.get(base+f'/assets/{asset["id"]}').raise_for_status().json()['sha256']==asset['sha256']
