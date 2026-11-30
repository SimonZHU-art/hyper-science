from copy import deepcopy
import hashlib
import io
import json
import time
import zipfile
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.schemas import Frame
from app.store import ResearchStore
from app.validation import parse_dataset, compute_validation
from prototype.core import digest


BRIEF={'title':'流道传输模型检查','question':'固定温度与管道形状时，研究压差和流量之间是否为线性比例关系。',
       'goal':'用未参与拟合的数据检查比例模型','baseline':'训练段均值','constraints':'先做数据一致性分析'}


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path/'research.db')) as c:
        session=c.get('/api/session').json();c.headers['X-CSRF-Token']=session['csrf']
        yield c


def prepare(c,data=None):
    r=c.post('/api/projects',json=BRIEF);assert r.status_code==201,r.text
    d=r.json();pid=d['project']['id'];f={k:v for k,v in d['frame'].items() if k not in ('id','version','confirmed')}
    r=c.post(f'/api/projects/{pid}/frames',json={'frame':f,'confirmed':True});assert r.status_code==200,r.text
    r=c.post(f'/api/projects/{pid}/candidates');assert r.status_code==200,r.text
    candidate=r.json()['candidates'][0]
    assert candidate['gates']['results']['DN02']=='met'
    assert candidate['gates']['domain_review'] if 'domain_review' in candidate['gates'] else True
    assert candidate['gates']['formal_status']=='unknown'
    r=c.post(f'/api/projects/{pid}/candidates/{candidate["id"]}/decision',json={'action':'adopt','reason':'只做当前数据与比例关系一致性检查，专业判断保持待核。'})
    assert r.status_code==200,r.text
    raw=data or ('drive,flow\n'+'\n'.join(f'{x},{4*x}' for x in range(1,31)))
    r=c.post(f'/api/projects/{pid}/sources',files={'file':('observations.csv',raw,'text/csv')},data={'rights':'自有观测数据，有权进行本地分析','nature':'user_provided'})
    assert r.status_code==201,r.text
    source=r.json()
    plan={'candidate_id':candidate['id'],'dataset_id':source['id'],'baseline':'train_mean',
          'holdout_fraction':.3,'relative_rmse_limit':.1,'baseline_ratio_limit':1,'minimum_points':10,
          'prediction':'训练段拟合的比例关系能够预测留出观测数据。','refutation':'留出相对误差超过10%或不能达到基线时不支持当前模型。','exploratory_consent':True}
    r=c.post(f'/api/projects/{pid}/plans',json=plan);assert r.status_code==201,r.text
    return pid,r.json(),source


def run_plan(c,pid,plan,key='trial-one'):
    r=c.post(f'/api/projects/{pid}/plans/{plan["id"]}/run',headers={'Idempotency-Key':key});assert r.status_code==202,r.text
    job=r.json()['id'];deadline=time.monotonic()+10
    while time.monotonic()<deadline:
        r=c.get(f'/api/projects/{pid}/runs/{job}');assert r.status_code==200,r.text
        if r.json()['state'] not in ('queued','running'):return r.json()
        time.sleep(.03)
    raise AssertionError('numerical task timed out')


def test_complete_browser_api_loop_persist_export_and_negative_result(client,tmp_path):
    pid,plan,source=prepare(client)
    run=run_plan(client,pid,plan)
    assert run['state']=='completed' and run['result']['outcome']=='supports_model'
    assert run['result']['scientific_status']=='needs_domain_review'
    assert run['result']['holdout_count']==9
    again=run_plan(client,pid,plan)
    assert again['id']==run['id'] and len(again['attempts'])==1
    r=client.post(f'/api/projects/{pid}/assets',json={'run_id':run['id'],'title':'线性数据的一致性记录','note':'待独立领域复核'})
    assert r.status_code==201,r.text
    asset=r.json();assert asset['data_nature']=='user_provided'
    exported=client.get(f'/api/projects/{pid}/assets/{asset["id"]}/export')
    assert exported.status_code==200,exported.text[:1000] if exported.status_code!=200 else ''
    with zipfile.ZipFile(io.BytesIO(exported.content)) as z:
        manifest=json.loads(z.read('manifest.json'))
        for name,sha in manifest['sha256'].items():assert hashlib.sha256(z.read(name)).hexdigest()==sha
        assert 'ro-crate-metadata.json' in z.namelist()
        assert not manifest['authorization_included']
        assert b'api_key' not in z.read('research.json')
        assert 'reproduce.py' in z.namelist() and 'code/app/validation.py' in z.namelist()
        target=tmp_path/'portable-export';z.extractall(target)
    import subprocess,sys
    reproduced=subprocess.run([sys.executable,'reproduce.py'],cwd=target,capture_output=True,timeout=20)
    assert reproduced.returncode==0,reproduced.stderr.decode(errors='replace')
    assert json.loads((target/'reproduced-result.json').read_text(encoding='utf-8'))['outcome']=='supports_model'
    # New nonlinear observations must produce a negative model result, rather
    # than reuse a positive example or label execution failure as refutation.
    pid2,p2,_=prepare(client,'drive,flow\n'+'\n'.join(f'{x},{x*x}' for x in range(1,31)))
    negative=run_plan(client,pid2,p2,'nonlinear')
    assert negative['state']=='completed' and negative['result']['outcome']=='against_model'
    r=client.post(f'/api/projects/{pid2}/assets',json={'run_id':negative['id'],'title':'保留非线性负结果','note':'重新考虑模型边界'})
    assert r.status_code==201
    assert client.get(f'/api/projects/{pid}/assets/{asset["id"]}').json()['sha256']==asset['sha256']


def test_version_change_invalidates_old_plan_but_keeps_saved_asset(client):
    pid,plan,_=prepare(client);run=run_plan(client,pid,plan)
    asset=client.post(f'/api/projects/{pid}/assets',json={'run_id':run['id'],'title':'原问题研究版本','note':''}).json()
    revised={**BRIEF,'question':'温度可能改变、参数可能随驱动变化，重新研究压差与流量关系。'}
    r=client.patch(f'/api/projects/{pid}',json=revised);assert r.status_code==200,r.text
    assert not r.json()['frame']['confirmed'] and r.json()['candidates']==[]
    assert client.post(f'/api/projects/{pid}/plans/{plan["id"]}/run',headers={'Idempotency-Key':'stale'}).status_code==422
    old=client.get(f'/api/projects/{pid}/assets/{asset["id"]}').json()
    assert old['brief']['question']==BRIEF['question'] and old['sha256']==asset['sha256']


def test_sources_have_locations_dedup_and_project_filter(client):
    pid,_,_=prepare(client)
    text='自有研究笔记\n温度为控制变量。\npressure is an observed driving variable.\n'
    def upload():return client.post(f'/api/projects/{pid}/sources',files={'file':('note.md',text,'text/plain')},data={'rights':'项目原创笔记'})
    a=upload();b=upload();assert a.status_code==201 and a.json()['id']==b.json()['id']
    results=client.post(f'/api/projects/{pid}/search',json={'query':'pressure'}).json()
    assert results and '行' in results[0]['locator'] and results[0]['source_name']=='note.md'
    other=client.post('/api/projects',json=BRIEF).json()['project']['id']
    assert client.get(f'/api/projects/{other}/sources/{a.json()["id"]}').status_code==404
    assert client.post(f'/api/projects/{other}/search',json={'query':'pressure'}).json()==[]


def test_unknown_and_violated_physics_are_not_auto_approved(client):
    unknown=client.post('/api/projects',json={**BRIEF,'question':'我想研究企业人员招聘和组织协作的新方法，需要探索不同解释。'}).json()
    pid=unknown['project']['id'];f={k:v for k,v in unknown['frame'].items() if k not in ('id','version','confirmed')}
    assert f['domain']=='unknown'
    assert f['kind']=='open_problem' and not f['variables']
    f['entities']=['组织成员'];f['relations']=['协作关系对研究结果的影响待验证']
    client.post(f'/api/projects/{pid}/frames',json={'frame':f,'confirmed':True})
    result=client.post(f'/api/projects/{pid}/candidates').json();assert result['candidates']==[] and result['gaps']
    from app.domain import draft_frame
    bad=deepcopy(draft_frame('电流 电压 电阻'));bad['variables'][0]['unit']='second';bad['variables'][1]['unit']='ampere';bad['variables'][2]['unit']='ohm'
    assert client.post(f'/api/projects/{pid}/frames',json={'frame':bad,'confirmed':True}).status_code==422


def test_session_csrf_and_no_scientific_self_signing(tmp_path):
    with TestClient(create_app(tmp_path/'auth.db')) as c:
        assert c.get('/api/projects').status_code==401
        session=c.get('/api/session').json()
        assert c.post('/api/projects',json=BRIEF).status_code==403
        assert c.post('/api/projects',json=BRIEF,headers={'X-CSRF-Token':session['csrf'],'Origin':'https://untrusted.example'}).status_code==403
        c.headers['X-CSRF-Token']=session['csrf']
        assert c.post('/api/projects',json={**BRIEF,'actor':'other'}).status_code==422
        pid=c.post('/api/projects',json=BRIEF).json()['project']['id']
        assert c.post(f'/api/projects/{pid}/model-assist',json={'consent_to_send_question':False}).status_code==422


@pytest.mark.parametrize('raw',['drive,flow\n1,nan\n','drive,value\n1,2\n','drive,flow\n1,2\n'])
def test_bad_datasets_rejected(raw):
    with pytest.raises(ValueError):parse_dataset(raw)


def test_store_restart_preserves_real_research_version(tmp_path):
    db=tmp_path/'research.db'
    with TestClient(create_app(db)) as c:
        session=c.get('/api/session').json();c.headers['X-CSRF-Token']=session['csrf']
        pid,p,_=prepare(c);run=run_plan(c,pid,p)
        asset=c.post(f'/api/projects/{pid}/assets',json={'run_id':run['id'],'title':'重启后读取的资产','note':''}).json()
    with TestClient(create_app(db)) as c:
        c.get('/api/session')
        result=c.get(f'/api/projects/{pid}/assets/{asset["id"]}')
        assert result.status_code==200 and result.json()['sha256']==asset['sha256']


def test_holdout_values_do_not_leak_into_fit(client):
    pid,p,source=prepare(client);run=run_plan(client,pid,p)
    rows=parse_dataset('drive,flow\n'+'\n'.join(f'{x},{4*x if x<=21 else 100*x}' for x in range(1,31)))
    store=ResearchStore(client.app.state.db_path)
    try:
        frozen={k:v for k,v in store.plan(pid,p['id']).items() if k not in ('id','sha256')}
        changed=compute_validation({'plan':frozen,'plan_hash':digest(frozen),'rows':rows,'dataset_hash':'changed-holdout','data_nature':'synthetic_test'})
    finally:store.close()
    assert changed['metrics']['positive_coefficient']==pytest.approx(run['result']['metrics']['positive_coefficient'])
    assert changed['outcome']=='against_model'


def test_save_after_problem_revision_keeps_original_brief_and_inputs(client):
    pid,plan,_=prepare(client);run=run_plan(client,pid,plan)
    client.patch(f'/api/projects/{pid}',json={**BRIEF,'title':'后续不同课题','question':'改变温度条件后重新研究压差和流量关系，原结果只用于原条件。'})
    client.post(f'/api/projects/{pid}/sources',files={'file':('later-note.md','此材料在运行以后才导入，不属于该验证的输入。','text/plain')},data={'rights':'原创'})
    r=client.post(f'/api/projects/{pid}/assets',json={'run_id':run['id'],'title':'事后归档原运行','note':''})
    assert r.status_code==201,r.text
    asset=r.json();assert asset['brief']['title']==BRIEF['title']
    assert all(s['name']!='later-note.md' for s in asset['sources'])


def test_pdf_page_locator_and_ocr_gap_are_honest(client):
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject,NameObject,DecodedStreamObject
    pid=client.post('/api/projects',json=BRIEF).json()['project']['id']
    writer=PdfWriter();page=writer.add_blank_page(width=300,height=200)
    font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
    page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):writer._add_object(font)})})
    stream=DecodedStreamObject();stream.set_data(b'BT /F1 12 Tf 20 100 Td (pressure flow research) Tj ET')
    page[NameObject('/Contents')]=writer._add_object(stream)
    data=io.BytesIO();writer.write(data)
    r=client.post(f'/api/projects/{pid}/sources',files={'file':('research.pdf',data.getvalue(),'application/pdf')},data={'rights':'项目原创测试文档'})
    assert r.status_code==201,r.text
    assert r.json()['pages'][0]['locator']=='第1页' and 'pressure' in r.json()['pages'][0]['text']
    blank=PdfWriter();blank.add_blank_page(width=100,height=100);data=io.BytesIO();blank.write(data)
    r=client.post(f'/api/projects/{pid}/sources',files={'file':('scanned.pdf',data.getvalue(),'application/pdf')},data={'rights':'项目原创测试文档'})
    assert r.status_code==201 and r.json()['gaps']


def test_model_calls_require_consent_and_record_real_usage_shape(client,monkeypatch):
    import app.main as main
    from app.domain import draft_frame
    monkeypatch.setattr(main,'model_assist',lambda brief, *, connection:{'frame':draft_frame(brief['question']),
        'usage':{'prompt_tokens':12,'completion_tokens':8,'total_tokens':20},'model':'test-model','external_receipt_id':'receipt-test','scientific_review':'not_run'})
    pid=client.post('/api/projects',json=BRIEF).json()['project']['id']
    r=client.post(f'/api/projects/{pid}/model-assist',json={'consent_to_send_question':True})
    assert r.status_code==200,r.text
    detail=client.get(f'/api/projects/{pid}').json()
    assert detail['model_calls'][0]['state']=='completed' and json.loads(detail['model_calls'][0]['usage'])['total_tokens']==20
    assert not detail['frame']['confirmed']


def test_model_discussion_never_promotes_authoritative_gates(client,monkeypatch):
    import app.main as main
    pid,_,_=prepare(client)
    before=client.get(f'/api/projects/{pid}').json()['candidates']
    def fake(brief,frame,candidates, *, connection):
        return {'advice':{'candidates':[{'candidate_id':c['id'],'mapping_rationale':'模型讨论只解释角色结构，不证明科学等价。',
           'hypothesis':'当前数据可能符合比例模型，需要留出检验。','key_risks':['线性与固定参数条件仍需核实'],
           'prediction':'训练段比例系数可以预测留出数据。','refutation':'留出误差超出阈值时否定当前模型。','novelty_caveat':'可能与现有线性方法重合，原创增量未知。',
           'scientific_status':'passed'} for c in candidates]},'usage':{'total_tokens':50},'model':'test-model',
           'external_receipt_id':'discussion-receipt','scientific_review':'not_run'}
    monkeypatch.setattr(main,'model_crossover',fake)
    r=client.post(f'/api/projects/{pid}/crossover-assist',json={'consent_to_send_question':True})
    assert r.status_code==200,r.text
    after=r.json()['candidates']
    assert [c['gates'] for c in after]==[c['gates'] for c in before]
    assert all(c['model_advice']['scientific_status']=='not_run' for c in after)


def test_known_violated_premise_blocks_validation_plan(client):
    from app.schemas import PlanInput
    pid,old_plan,source=prepare(client)
    frame=client.get(f'/api/projects/{pid}').json()['frame']
    frame={k:v for k,v in frame.items() if k not in ('id','version','confirmed')};frame['linearity']='not_met'
    client.post(f'/api/projects/{pid}/frames',json={'frame':frame,'confirmed':True})
    candidate=client.post(f'/api/projects/{pid}/candidates').json()['candidates'][0]
    assert candidate['gates']['formal_status']=='not_met'
    client.post(f'/api/projects/{pid}/candidates/{candidate["id"]}/decision',json={'action':'adopt','reason':'尝试选择，但不能越过必要门槛'})
    body={k:old_plan[k] for k in PlanInput.model_fields};body.update(candidate_id=candidate['id'],dataset_id=source['id'])
    assert client.post(f'/api/projects/{pid}/plans',json=body).status_code==422


def test_failed_model_call_keeps_billable_usage_without_publishing_draft(client,monkeypatch):
    import app.main as main
    from app.connectors import ModelOutputError
    pid=client.post('/api/projects',json=BRIEF).json()['project']['id']
    def malformed(_, *, connection):raise ModelOutputError('输出不满足结构契约',{'total_tokens':30},'bad-output-receipt','test-model')
    monkeypatch.setattr(main,'model_assist',malformed)
    r=client.post(f'/api/projects/{pid}/model-assist',json={'consent_to_send_question':True})
    assert r.status_code==422
    detail=client.get(f'/api/projects/{pid}').json()
    assert detail['model_calls'][0]['state']=='failed'
    assert json.loads(detail['model_calls'][0]['usage'])['total_tokens']==30
    assert not detail['frame']['confirmed']
