"""Controlled engineering fixtures. These are not scientific efficacy evidence."""
from copy import deepcopy
import hashlib
import io
import json
import subprocess
import sys
import time
import zipfile
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.store import ResearchStore
from app.crossover.contracts import DiscoveryRequest
from app.crossover.engine import DiscoveryEngine
from app.crossover.judgment import review
from app.crossover import functions

BRIEF={'title':'语言模型的组件补偿机制','question':'为什么移除语言模型的单个注意力头后，任务表现没有明显下降？需要主动寻找其他学科的机制与竞争解释。',
       'goal':'找出能够区分冗余与补偿的实验','baseline':'单组件消融与留出任务准确率','constraints':'先做小模型研究，不运行任意代码。'}
FRAME={'kind':'open_problem','domain':'语言模型机制研究','variables':[],'relationship':'局部组件受扰与整体输出之间的关系',
       'linearity':'unknown','steady':'unknown','parameter_fixed':'unknown','assumptions':'内部组件可观测性待确认',
       'entities':['内部组件','模型输出'],'relations':['组件受扰可能改变输出'],'observables':['输出分数','组件激活'],'unknowns':['来源机制待发现']}
CONFIG=DiscoveryRequest(consent_to_external_discovery=True,candidate_budget=2,exploration_rounds=1,source_batch_size=8,repair_budget=0).model_dump()
QUOTE='Redundant components can preserve system output after a local fault.'

CATALOG=[{'field_id':i,'name':name,'domain':{'id':'https://openalex.org/domains/'+str(domain),'display_name':str(domain)}}
         for i,name,domain in [(17,'Computer Science',3),(22,'Engineering',3),(11,'Agricultural and Biological Sciences',1),(33,'Social Sciences',2)]]


@pytest.fixture(autouse=True)
def fixture_catalog(monkeypatch):
    monkeypatch.setattr(functions,'field_catalog',lambda:deepcopy(CATALOG))


def public_search(query,limit,field_id=None,*,backoff=None):
    fid=field_id or (22 if query.startswith('ablation') else 17)
    field=next(f for f in CATALOG if f['field_id']==fid)
    return [{'title':query+' study','doi':'https://doi.org/10.fixture/'+query.replace(' ','-'),
             'url':'https://example.org/research','year':2024,'abstract':QUOTE+' Feedback compensation is an alternative explanation.',
             'taxonomy':{'field':{'id':'https://openalex.org/fields/'+str(fid),'display_name':field['name']},'domain':field['domain']},
             'topic':'controlled engineering fixture','provider':'OpenAlex','retrieval_scope':'abstract_only','fulltext_read':False,
             'retrieved_at':1,'rights':'synthetic engineering fixture'}],[{'provider':'fixture','status':'completed','count':1}]


def proposal(payload):
    native=payload['native_mechanisms'][0]
    origin=next(s for s in payload['sources'] if s['id']==native['source_id'])
    baseline=next(s for s in payload['sources'] if 'baseline' in s['routes'])
    return {'draft_id':'P1','native_id':native['native_id'],'title':'冗余结构与条件补偿的研究提案','source_domain':'可靠性工程',
        'mechanism':'从可追溯的可靠性工程资料中提取局部失效后整体功能维持的机制，并提出待核映射。',
        'evidence':[{'source_id':origin['id'],'quote':QUOTE,'claim':'资料描述组件冗余可能维持整体输出，目标模型适用性待核。','role':'origin'},
                    {'source_id':baseline['id'],'quote':QUOTE,'claim':'基线检索取得同一表述，需进一步核对与目标任务的重合。','role':'baseline'}],
        'entity_choices':{
            'E1':{'target_label':'注意力头','target_type':'component','rationale':'局部扰动可能被其他组件覆盖。','assumption':'假设不同组件承担可比较的功能。'},
            'E2':{'target_label':'预测输出','target_type':'observable','rationale':'整体任务指标用于比较扰动前后变化。','assumption':'任务指标必须对组件变化敏感。'}},
        'relation_choices':{'R1':{'target_direction':'promotes','rationale':'功能维持是本轮待核的结构关系。'}},
        'unmapped':['工程备用切换与模型前向计算不能直接等同。'],'conditions':['模型组件可观测且干预有对照。'],
        'failures':['如果干预使输入分布变化过大，解释可能失效。'],'hypothesis':'组件共同干预与单独干预的差异可能揭示冗余或补偿。',
        'experiment':{'prediction':'联合干预可能比单独干预造成更明显的任务下降。',
                      'refutation':'若匹配随机对照出现同等效应，则不支持特定组件机制。',
                      'baseline':'未干预模型与匹配随机组件干预。','competing_prediction':'真实补偿会伴随下游组件活动变化。',
                      'protocol':'固定模型和数据版本，比较单组件、联合和随机干预，在留出任务复核。',
                      'metric':'任务得分差及留出分布。','resources':'可读取激活的小模型和固定数据。'},
        'prior_work_ids':[baseline['id']],'overlap':'存在模型消融与冗余研究，不能宣称新发现。',
        'proposed_increment':'拟议增量是对不同任务条件下的补偿解释做区分检验。',
        'prior_art_query':'attention heads redundancy compensation prior work','missing_evidence':['组件关系与来源机制的语义对应待核。']}


def model(schema,prompt,payload,tokens):
    if schema.__name__=='Agenda':
        data={'target_field_id':17,'target_system_kind':'artificial_computation','target_terms':['language model','attention head'],
              'abstraction':'组件受扰后整体功能维持，需要区分冗余与主动补偿。','competing_explanations':['已有冗余','受扰后补偿'],
              'queries':[{'route':r,'domain':d,'query':q,'field_id':fid,'reason':'寻找可迁移关系与失效边界。'} for r,d,q,fid in [
                  ('baseline','语言模型','language model head ablation',None),('source','可靠性工程','reliability redundancy failure',22),
                  ('source','生态学','species redundancy disturbance',11),('source','组织学','organizational redundancy task allocation',33),
                  ('challenge','干预方法','ablation confounding distribution',None)]],
              'unknowns':['结构对应和已有工作重合待核。']}
    elif schema.__name__=='NativeSet':
        data={'mechanisms':[{'native_id':'N1','source_id':payload['sources'][0]['id'],'title':'冗余组件与整体功能维持',
            'system_kind':'physical_engineering','source_object':'components','object_quote':QUOTE,
            'original_problem':'原始工程系统中局部失效后整体功能如何维持？','mechanism':'冗余组件可以在局部故障发生后维持系统输出，这一来源机制的实际条件需要核查。',
            'mechanism_quote':QUOTE,'entities':[{'entity_id':'E1','label':'冗余组件','role_type':'component'},{'entity_id':'E2','label':'系统输出','role_type':'observable'}],
            'relations':[{'relation_id':'R1','from_entity_id':'E1','to_entity_id':'E2','direction':'promotes'}],
            'conditions':['组件功能有重叠。'],'failures':['共同失效会破坏冗余。']}],'gaps':[]}
    elif schema.__name__=='Synthesis':data={'candidates':[proposal(payload)],'zero_candidate_reason':''}
    else:data={'candidates':[{'draft_id':p['draft_id'],'objection':'组件交互不直接证明工程冗余机制，需要排除干预伪影。',
                             'alternative':'组件可能无贡献或指标对变化不敏感。','discriminating_test':'比较随机组件对照与下游激活变化。',
                             'source_ids':[payload['sources'][0]['id']],'overlap_assessment':'已有工作中存在相近消融方法，本轮增量待验证。'} for p in payload['proposals']]}
    return {'data':data,'usage':{'total_tokens':10},'external_receipt_id':'fixture-receipt','model':'fixture'}


def prepare(tmp_path):
    s=ResearchStore(tmp_path/'lab.db');pid=s.create_project(BRIEF)['project']['id'];s.confirm_frame(pid,FRAME,True)
    run=s.start_discovery(pid,CONFIG,'one')
    return s,pid,run['id']


def test_active_discovery_without_curated_mechanisms_and_offline_export(tmp_path,monkeypatch):
    import app.domain
    monkeypatch.setattr(app.domain,'MECHANISMS',[])
    s,pid,rid=prepare(tmp_path)
    try:
        DiscoveryEngine(s,pid,rid,model,public_search).run();r=s.discovery(pid,rid)
        assert r['state']=='completed' and r['result']['counts']['candidates']==1
        assert r['result']['counts']['model_calls']==4 and r['result']['counts']['queries']>=6
        assert r['result']['prior_routes']['P1'][0]['mode']=='direct'
        candidate=s.candidates(pid)[0]
        assert candidate['origin']=='active_discovery' and candidate['judgment']['formal_structure']['status']=='met'
        assert candidate['judgment']['gates']['structural_correspondence']=='unknown'
        assert candidate['gates']['auto_execute'] is False
        s.decide(pid,candidate['id'],{'action':'reject','reason':'保留受扰后补偿的竞争解释，暂不执行。'})
        asset=s.save_discovery_asset(pid,rid,{'title':'主动迁移研究快照','note':'工程夹具，不是科学证据'})
        assert asset['experiment_status']=='proposed_not_executed' and asset['candidates'][0]['decision']=='reject'
        from app.exporting import export_asset
        raw=export_asset(s,pid,asset['id'])
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            manifest=json.loads(z.read('manifest.json'))
            for name,sha in manifest['sha256'].items():assert hashlib.sha256(z.read(name)).hexdigest()==sha
            target=tmp_path/'export';z.extractall(target)
        check=subprocess.run([sys.executable,'recheck.py'],cwd=target,capture_output=True,timeout=20)
        assert check.returncode==0,check.stderr.decode(errors='replace')
        assert json.loads(check.stdout)['judgments_replayed']==1
        s.revise_project(pid,{**BRIEF,'question':'新的研究问题需要改变干预条件和模型版本，保留旧结果。'})
        assert s.asset(pid,asset['id'])['sha256']==asset['sha256']
    finally:s.close()


@pytest.mark.parametrize('fault',['unknown_source','bad_quote','wrong_direction','wrong_endpoint','duplicate_mapping'])
def test_judgment_rejects_untraceable_or_inconsistent_proposals(tmp_path,fault):
    s,pid,rid=prepare(tmp_path)
    def bad(schema,prompt,payload,tokens):
        output=model(schema,prompt,payload,tokens)
        if schema.__name__=='Synthesis':
            p=output['data']['candidates'][0]
            if fault=='unknown_source':p['evidence'][0]['source_id']='S999'
            elif fault=='bad_quote':p['evidence'][0]['quote']='This sentence never appeared in any retrieved source.'
            elif fault=='wrong_direction':p['relation_choices']['R1']['target_direction']='inhibits'
            elif fault=='wrong_endpoint':p['relation_choices']['R999']=p['relation_choices'].pop('R1')
            else:p['entity_choices']['E2']['target_label']=p['entity_choices']['E1']['target_label']
        return output
    try:
        DiscoveryEngine(s,pid,rid,bad,public_search).run();r=s.discovery(pid,rid)
        assert r['state']=='completed' and r['result']['counts']['candidates']==0
        assert r['result']['rejected'] and not s.candidates(pid)
    finally:s.close()


def test_model_cannot_self_sign_judgments(tmp_path):
    s,pid,rid=prepare(tmp_path)
    def authority(schema,prompt,payload,tokens):
        result=model(schema,prompt,payload,tokens)
        if schema.__name__=='Synthesis':result['data']['candidates'][0]['scientific_review']='approved'
        return result
    try:
        DiscoveryEngine(s,pid,rid,authority,public_search).run()
        assert s.discovery(pid,rid)['state']=='failed' and s.candidates(pid)==[]
        assert s.db.execute("SELECT COUNT(*) FROM research_model_calls WHERE state='failed'").fetchone()[0]==1
    finally:s.close()


def test_origin_found_via_challenge_route_is_not_disqualified(tmp_path):
    s,pid,rid=prepare(tmp_path)
    def alternate(schema,prompt,payload,tokens):
        output=model(schema,prompt,payload,tokens)
        if schema.__name__=='Synthesis':
            challenge_source=next(s for s in payload['sources'] if 'challenge' in s['routes'])
            output['data']['candidates'][0]['evidence'][0]['source_id']=challenge_source['id']
        return output
    try:
        DiscoveryEngine(s,pid,rid,alternate,public_search).run()
        assert s.discovery(pid,rid)['result']['counts']['candidates']==1
    finally:s.close()


def test_zero_retrieval_is_gap_not_model_invention(tmp_path):
    s,pid,rid=prepare(tmp_path)
    try:
        DiscoveryEngine(s,pid,rid,model,lambda q,n,*args:([],[{'provider':'fixture','status':'unavailable','count':0}])).run()
        r=s.discovery(pid,rid)
        assert r['state']=='completed' and r['result']['counts']['candidates']==0
        assert r['result']['counts']['model_calls']==1 and r['result']['gaps']
    finally:s.close()


def test_stale_frame_preserves_run_without_publishing(tmp_path):
    s,pid,rid=prepare(tmp_path)
    def revise(schema,prompt,payload,tokens):
        result=model(schema,prompt,payload,tokens)
        if schema.__name__=='Challenges':s.confirm_frame(pid,{**FRAME,'unknowns':['研究条件已经变化']},True)
        return result
    try:
        DiscoveryEngine(s,pid,rid,revise,public_search).run()
        r=s.discovery(pid,rid)
        assert r['state']=='stale' and r['result']['published_candidate_ids']==[] and s.candidates(pid)==[]
        assert r['result']['proposals']
    finally:s.close()


def test_cancel_keeps_inflight_model_receipt_and_stops_following_calls(tmp_path):
    s,pid,rid=prepare(tmp_path)
    def cancel(schema,prompt,payload,tokens):
        output=model(schema,prompt,payload,tokens);s.cancel_discovery(pid,rid);return output
    try:
        DiscoveryEngine(s,pid,rid,cancel,public_search).run()
        assert s.discovery(pid,rid)['state']=='cancelled' and s.candidates(pid)==[]
        row=s.db.execute('SELECT state,usage FROM research_model_calls').fetchone()
        assert row['state']=='completed' and json.loads(row['usage'])['total_tokens']==10
    finally:s.close()


def test_idempotency_budget_conflict_and_restart_do_not_rebill(tmp_path):
    s,pid,rid=prepare(tmp_path)
    try:
        assert s.start_discovery(pid,CONFIG,'one')['id']==rid
        with pytest.raises(ValueError):s.start_discovery(pid,{**CONFIG,'candidate_budget':3},'one')
        with pytest.raises(ValueError):s.start_discovery(pid,CONFIG,'two')
        assert s.claim_discovery(pid,rid)
        assert not s.claim_discovery(pid,rid)
        assert s.recover_discoveries()==[]
        assert s.discovery(pid,rid)['state']=='interrupted'
        assert s.db.execute('SELECT COUNT(*) FROM research_model_calls').fetchone()[0]==0
    finally:s.close()


def test_discovery_requires_confirmation_consent_and_project_ownership(tmp_path):
    s=ResearchStore(tmp_path/'scope.db')
    try:
        p=s.create_project(BRIEF)['project']['id']
        with pytest.raises(ValueError):s.start_discovery(p,CONFIG,'a')
        s.confirm_frame(p,FRAME,True)
        with pytest.raises(ValueError):s.start_discovery(p,{**CONFIG,'consent_to_external_discovery':False},'a')
        r=s.start_discovery(p,CONFIG,'a')
        other=s.create_project(BRIEF)['project']['id']
        with pytest.raises(KeyError):s.discovery(other,r['id'])
    finally:s.close()


def test_active_candidates_cannot_enter_linear_validator(tmp_path):
    s,pid,rid=prepare(tmp_path)
    try:
        DiscoveryEngine(s,pid,rid,model,public_search).run();c=s.candidates(pid)[0]
        s.decide(pid,c['id'],{'action':'adopt','reason':'选择探索此候选，尚未执行实验。'})
        with pytest.raises(ValueError,match='执行适配器'):s.create_plan(pid,{'candidate_id':c['id']})
    finally:s.close()


def test_full_async_api_loop_isolated_from_uploaded_materials(tmp_path,monkeypatch):
    seen=[]
    monkeypatch.setenv('HYPER_SCIENCE_MODEL_API_KEY','test-discovery-key')
    monkeypatch.setenv('HYPER_SCIENCE_MODEL_BASE_URL','https://model.example.test/v1')
    monkeypatch.setenv('HYPER_SCIENCE_MODEL','test-model')
    def track(schema,prompt,payload,tokens, *, connection):
        assert connection==('https://model.example.test/v1','test-model','test-discovery-key')
        seen.append(json.dumps(payload,ensure_ascii=False));return model(schema,prompt,payload,tokens)
    monkeypatch.setattr(functions,'model_json',track);monkeypatch.setattr(functions,'search_public',public_search)
    with TestClient(create_app(tmp_path/'api.db')) as c:
        c.headers['X-CSRF-Token']=c.get('/api/session').json()['csrf']
        pid=c.post('/api/projects',json=BRIEF).json()['project']['id']
        assert c.post(f'/api/projects/{pid}/frames',json={'frame':FRAME,'confirmed':True}).status_code==200
        c.post(f'/api/projects/{pid}/sources',files={'file':('private.txt','PRIVATE_UPLOAD_DO_NOT_SEND','text/plain')},data={'rights':'private'})
        response=c.post(f'/api/projects/{pid}/discoveries',json=CONFIG,headers={'Idempotency-Key':'api-one'})
        assert response.status_code==202,response.text
        assert response.json()['input']['model_connection']['model']=='test-model'
        assert 'test-discovery-key' not in response.text
        rid=response.json()['id'];deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            run=c.get(f'/api/projects/{pid}/discoveries/{rid}').json()
            if run['state'] not in ('queued','running'):break
            time.sleep(.03)
        assert run['state']=='completed' and run['result']['counts']['candidates']==1
        saved=c.post(f'/api/projects/{pid}/discoveries/{rid}/assets',json={'title':'API迁移包','note':'测试'})
        assert saved.status_code==201,saved.text
        assert c.get(f'/api/projects/{pid}/assets/{saved.json()["id"]}/export').status_code==200
        # A newer frame clears current candidates but leaves published rounds viewable.
        newer_frame={**FRAME,'unknowns':['追加核查模型与任务的范围']}
        assert c.post(f'/api/projects/{pid}/frames',json={'frame':newer_frame,'confirmed':True}).status_code==200
        assert c.get(f'/api/projects/{pid}').json()['candidates']==[]
        history=c.get(f'/api/projects/{pid}/discoveries/{rid}/candidates')
        assert history.status_code==200
        candidates=history.json()
        assert [entry['id'] for entry in candidates]==run['result']['published_candidate_ids']
        assert candidates[0]['frame_id']==run['frame_id']
        decision=c.post(f'/api/projects/{pid}/candidates/{candidates[0]["id"]}/decision',
                        json={'action':'adopt','reason':'测试当前结构的限制'})
        assert decision.status_code==422 and '问题结构已更新' in decision.json()['detail']
        other=c.post('/api/projects',json=BRIEF).json()['project']['id']
        assert c.get(f'/api/projects/{other}/discoveries/{rid}/candidates').status_code==404
        assert not any('PRIVATE_UPLOAD_DO_NOT_SEND' in p for p in seen)


def test_rounds_older_than_recent_window_remain_browsable(tmp_path):
    path=tmp_path/'history.db'
    s=ResearchStore(path)
    try:
        pid=s.create_project(BRIEF)['project']['id']
        first_frame=s.confirm_frame(pid,FRAME,True)['frame']
        first=s.start_discovery(pid,CONFIG,'first')['id']
        DiscoveryEngine(s,pid,first,model,public_search,lambda:CATALOG).run()
        candidate_ids=s.discovery(pid,first)['result']['published_candidate_ids']
        assert candidate_ids
        current_frame=s.confirm_frame(pid,{**FRAME,'unknowns':['核查新的结构假设']},True)['frame']
        newer=[]
        for index in range(9):
            rid=s.start_discovery(pid,CONFIG,f'later-{index}')['id']
            s.cancel_discovery(pid,rid)
            newer.append(rid)
    finally:s.close()
    with TestClient(create_app(path)) as c:
        c.get('/api/session')
        detail=c.get(f'/api/projects/{pid}').json()
        assert [run['id'] for run in detail['discoveries']]==newer[::-1][:8]
        history=detail['discovery_history']
        assert [run['id'] for run in history]==newer[::-1]+[first]
        assert history[0]['frame_version']==current_frame['version']
        assert history[-1]['frame_version']==first_frame['version']
        assert c.get(f'/api/projects/{pid}/discoveries/{first}').json()['state']=='completed'
        assert [item['id'] for item in c.get(f'/api/projects/{pid}/discoveries/{first}/candidates').json()]==candidate_ids


def test_rule_export_uses_frozen_code_after_workspace_source_changes(tmp_path,monkeypatch):
    from pathlib import Path
    import app.exporting as exporting
    s,pid,rid=prepare(tmp_path)
    try:
        DiscoveryEngine(s,pid,rid,model,public_search).run()
        asset=s.save_discovery_asset(pid,rid,{'title':'冻结判断源码的研究包','note':''})
        assert asset['rule_code_capture']=='task_start'
        fake=tmp_path/'changed-workspace';folder=fake/'app/crossover';folder.mkdir(parents=True)
        (folder/'recheck_template.py').write_bytes((exporting.ROOT/'app/crossover/recheck_template.py').read_bytes())
        monkeypatch.setattr(exporting,'ROOT',fake)
        raw=exporting.export_asset(s,pid,asset['id'])
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            assert z.read('code/app/crossover/judgment.py').decode()==asset['rule_code']['app/crossover/judgment.py']
    finally:s.close()


def test_failed_model_contract_keeps_local_diagnostics_and_billable_receipt(tmp_path):
    from app.connectors import ModelOutputError
    s,pid,rid=prepare(tmp_path)
    def failure(*args):raise ModelOutputError('contract failed',{'total_tokens':17},'failed-receipt','fixture',
        [{'field':['queries'],'type':'missing'}],'untrusted generated text')
    try:
        DiscoveryEngine(s,pid,rid,failure,public_search).run()
        assert s.discovery(pid,rid)['state']=='failed'
        row=s.db.execute('SELECT state,usage,receipt FROM research_model_calls').fetchone()
        assert row['state']=='failed' and json.loads(row['usage'])['total_tokens']==17 and row['receipt']=='failed-receipt'
        step=s.db.execute("SELECT payload FROM research_discovery_steps WHERE stage LIKE '%_failed'").fetchone()
        assert json.loads(step[0])['diagnostics'][0]['field']==['queries']
        assert s.candidates(pid)==[]
    finally:s.close()


def test_public_retrieval_falls_back_without_claiming_abstract_or_fulltext(monkeypatch):
    import httpx
    original=httpx.Client;requests=[]
    def respond(request):
        requests.append(str(request.url))
        if request.url.host=='api.openalex.org':return httpx.Response(429,headers={'Retry-After':'30'})
        return httpx.Response(200,json={'message':{'items':[{'DOI':'10.fixture/fallback','title':['Fallback paper title'],
            'published':{'date-parts':[[2024]]}}]}})
    monkeypatch.setattr(functions.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(respond),**kwargs))
    records,attempts=functions.search_public('mechanism retrieval',3)
    assert len(requests)==2 and records[0]['provider']=='Crossref'
    assert records[0]['retrieval_scope']=='metadata_only' and records[0]['abstract']=='' and not records[0]['fulltext_read']
    assert attempts[0]['status']=='rate_limited' and not attempts[0]['will_retry']


def test_public_retrieval_retries_short_rate_limit_before_fallback(monkeypatch):
    import httpx
    from types import SimpleNamespace
    original=httpx.Client;requests=[];waits=[]
    def respond(request):
        requests.append(request.url.host)
        if len(requests)==1:return httpx.Response(429,headers={'Retry-After':'2'})
        return httpx.Response(200,json={'results':[{'id':'https://openalex.org/W001','title':'Recovered paper title'}]})
    monkeypatch.setattr(functions.httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(respond),**kwargs))
    monkeypatch.setattr('app.literature_http.time',SimpleNamespace(
        time=lambda:sum(waits),monotonic=lambda:sum(waits),sleep=waits.append))
    records,attempts=functions.search_public('mechanism retrieval',3)
    assert requests==['api.openalex.org','api.openalex.org'] and waits==[2]
    assert records[0]['provider']=='OpenAlex' and [entry['status'] for entry in attempts]==['rate_limited','completed']


def test_restart_marks_inflight_receipt_unknown_without_replay(tmp_path):
    s,pid,rid=prepare(tmp_path)
    try:
        s.claim_discovery(pid,rid)
        with s.lab.tx():
            s.db.execute('INSERT INTO research_model_calls VALUES (?,?,?,?,?,?,?,?,?)',('inflight',pid,'fixture','running','{}',None,0,None,time.time()))
            s.event(pid,'discovery.model_started',{'discovery_id':rid,'call_id':'inflight'})
        assert s.recover_discoveries()==[]
        assert s.discovery(pid,rid)['state']=='interrupted'
        call=s.db.execute("SELECT state,duration_ms,usage FROM research_model_calls WHERE id='inflight'").fetchone()
        assert call['state']=='interrupted' and call['duration_ms'] is None and json.loads(call['usage'])=={}
    finally:s.close()
