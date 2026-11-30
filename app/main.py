"""Local browser application; run python -m app.server, bound to loopback."""
from contextlib import asynccontextmanager
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import secrets
import time
import uuid
from fastapi import FastAPI, Request, UploadFile, File, Form, HTTPException
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response, FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from app import VERSION
from app.schemas import Brief, ConfirmFrame, Decision, SearchQuery, ReferenceImport, PlanInput, SaveAsset, ModelAssist, NewProject, TopicDraftRequest, EvidenceReview
from app.crossover.transfer_contracts import TransferRevision, TransferReview
from app.crossover.boundary_workspace import AddCondition, ConditionObservation
from app.crossover.study_workspace import StudyRevision
from app.crossover.selection import RankingWeights
from app.crossover.authority import ChangeAuthority, ManualAuthorization, ReviewerRegistration, ReviewRequest, ReviewSignature
from app.crossover.trial_workspace import TrialAdmission, TrialSignature, TrialUpload
from app.crossover.revisit import NegativeFinding, NegativeTag, RevisitAction, RevisitMaterial
from app.store import ResearchStore, ACTOR, TENANT, MAX_BYTES
from app.validation import example_csv
from app.connectors import canonical_doi, crossref_search, crossref_work, draft_topic, model_configuration, model_assist, model_crossover
from app.fulltext import FulltextUnavailable, get_open_fulltext
from app.literature import literature_groups, screen_literature
from app.literature_http import InvalidProviderReply, LiteratureBackoff, LiteratureRequest, ProviderRateLimited, provider_failure
from app.ocr import OcrRequest,OcrReview
from app.pdf_tables import PdfTableReview
from app.exporting import export_asset
from app.crossover.contracts import DiscoveryRequest,ExplorationDefaults,SaveDiscovery
from app.crossover.engine import DiscoveryEngine
from app.settings import ActiveModel, ModelSettings, WorkspaceSettings
from app.topic_intake import review_topic
from app.mechanisms import MechanismCapture, MechanismRevision, MechanismMerge
from app.mechanism_links import MechanismLink, RetireMechanismLink
import httpx

ROOT=Path(__file__).resolve().parents[1]


def create_app(db_path=None):
    path=Path(db_path or os.environ.get('HYPER_SCIENCE_DB',str(ROOT/'.hyper-science/research.db')))
    settings=WorkspaceSettings(path)
    literature_backoff=LiteratureBackoff()
    pool=ThreadPoolExecutor(max_workers=2,thread_name_prefix='research-worker')
    def worker(job):
        store=ResearchStore(path)
        try:store.execute(job)
        finally:store.close()

    def discovery_worker(project,run_id,connection=None):
        store=ResearchStore(path)
        try:
            connection=settings.connection() if connection is None else connection
            config=model_configuration(connection)
            frozen=store.discovery(project,run_id)['input'].get('model_connection')
            if frozen and (not config['configured'] or frozen != _model_receipt(config,connection)):
                store.fail_discovery(project,run_id,'此轮任务的模型连接已变更，请重新发起探索。')
                return
            DiscoveryEngine(store,project,run_id,connection=connection,literature_backoff=literature_backoff).run()
        finally:store.close()

    def _model_receipt(config,connection):
        return {**{field:config[field] for field in ('model','provider_host')},
                'endpoint_fingerprint':hashlib.sha256(connection[0].encode()).hexdigest()}

    @asynccontextmanager
    async def lifespan(app):
        s=ResearchStore(path)
        try:
            s.lab.recover()
            queued=[r[0] for r in s.db.execute("SELECT id FROM jobs WHERE state='queued'")]
            discovery_queued=s.recover_discoveries()
        finally:s.close()
        for job in queued:pool.submit(worker,job)
        for project,run_id in discovery_queued:pool.submit(discovery_worker,project,run_id)
        yield
        pool.shutdown(wait=True,cancel_futures=True)

    app=FastAPI(title='Hyper Science',version=VERSION,lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=['127.0.0.1','localhost','testserver'])
    app.state.db_path=path

    @app.middleware('http')
    async def local_boundary(request:Request,call_next):
        if request.url.path.startswith('/api/') and request.url.path not in ('/api/session','/api/health'):
            if int(request.headers.get('content-length','0') or '0')>MAX_BYTES+128*1024:
                return JSONResponse({'detail':'请求超过8MB文件限制'},status_code=413)
            token=request.cookies.get('hs_session','')
            s=ResearchStore(path)
            try:session=s.db.execute('SELECT csrf,expires FROM research_sessions WHERE token_hash=?',(hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
            finally:s.close()
            if not session or session['expires']<time.time():
                return JSONResponse({'code':'workspace_session_required','detail':'请刷新页面建立本机工作区会话'},
                    status_code=401,headers={'Cache-Control':'no-store'})
            if request.method not in ('GET','HEAD','OPTIONS'):
                if request.headers.get('x-csrf-token')!=session['csrf']:
                    return JSONResponse({'code':'workspace_csrf_stale','detail':'缺少有效操作令牌'},
                        status_code=403,headers={'Cache-Control':'no-store'})
                origin=request.headers.get('origin')
                if origin and origin not in (f'{request.url.scheme}://{request.url.netloc}','http://127.0.0.1:5173','http://localhost:5173'):
                    return JSONResponse({'detail':'请求来源不在本机工作区范围'},status_code=403)
        response=await call_next(request)
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['Referrer-Policy']='same-origin'
        response.headers['X-Frame-Options']='DENY'
        if request.url.path.startswith('/api/'):response.headers['Cache-Control']='no-store'
        return response

    @app.exception_handler(KeyError)
    async def missing(request,exc):return JSONResponse({'detail':str(exc).strip("'")},status_code=404)
    @app.exception_handler(ValueError)
    async def invalid(request,exc):return JSONResponse({'detail':str(exc)},status_code=422)

    @app.exception_handler(RequestValidationError)
    async def invalid_body(request,exc):
        if request.url.path.startswith('/api/settings/'):
            return JSONResponse({'detail':[{'msg':error['msg']} for error in exc.errors()]},status_code=422)
        return await request_validation_exception_handler(request,exc)
    @app.exception_handler(PermissionError)
    async def forbidden(request,exc):return JSONResponse({'detail':'当前对象不可访问，可能已撤销权限'},status_code=403)
    @app.exception_handler(httpx.HTTPError)
    async def upstream(request,exc):return JSONResponse({'detail':'外部资料或模型服务暂不可用。已有材料和研究记录已保留，可稍后重试。'},status_code=502)

    def use(fn,*args,**kwargs):
        s=ResearchStore(path)
        try:return fn(s,*args,**kwargs)
        finally:s.close()

    @app.get('/api/health')
    def health():return {'status':'ok','version':VERSION,'mode':'local-single-workspace'}

    @app.get('/api/session')
    def session(request:Request,response:Response):
        token=request.cookies.get('hs_session','')
        s=ResearchStore(path)
        try:
            row=s.db.execute('SELECT csrf,expires FROM research_sessions WHERE token_hash=?',(hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
            if not row or row['expires']<time.time():
                token=secrets.token_urlsafe(32);csrf=secrets.token_urlsafe(32)
                s.db.execute('INSERT INTO research_sessions VALUES (?,?,?)',(hashlib.sha256(token.encode()).hexdigest(),csrf,time.time()+7*86400));s.db.commit()
                response.set_cookie('hs_session',token,httponly=True,samesite='strict',max_age=7*86400,path='/')
            else:csrf=row['csrf']
        finally:s.close()
        preferences=settings.session_preferences()
        return {'csrf':csrf,'workspace':'本机研究工作区','version':VERSION,
                **preferences,
                'capabilities':['problem_versions','open_problem_frames','pdf_text_ingest','crossref_metadata','active_crossover','frozen_validation','numerical_holdout_check','research_assets','rocrate_export','workspace_settings','topic_drafts']}

    @app.get('/api/settings')
    def get_settings():return settings.public()
    @app.put('/api/settings/model')
    def update_model(body:ModelSettings):
        identifier=settings.save_model(body)
        return {**settings.public(),'saved_model':identifier}
    @app.put('/api/settings/model/active')
    def activate_model(body:ActiveModel):
        settings.activate_model(body.id);return settings.public()
    @app.delete('/api/settings/model/{identifier}')
    def remove_model(identifier:str):
        settings.remove_model(identifier);return settings.public()
    @app.post('/api/settings/model/test')
    def test_model(body:ModelSettings):return settings.test_model(body)
    @app.put('/api/settings/discovery')
    def update_discovery_defaults(body:ExplorationDefaults):
        settings.save_defaults(body);return settings.public()

    @app.get('/api/projects')
    def projects():return use(lambda s:s.list_projects())
    @app.post('/api/projects',status_code=201)
    def create_project(body:NewProject):
        adoption=body.draft_adoption.model_dump() if body.draft_adoption is not None else None
        return use(lambda s:s.create_project(body.model_dump(exclude={'draft_adoption'}),draft_adoption=adoption))
    @app.get('/api/projects/{pid}')
    def project(pid:str):return use(lambda s:s.detail(pid))
    @app.patch('/api/projects/{pid}')
    def revise_project(pid:str,body:Brief):return use(lambda s:s.revise_project(pid,body.model_dump()))
    @app.post('/api/projects/{pid}/frames')
    def confirm_frame(pid:str,body:ConfirmFrame):return use(lambda s:s.confirm_frame(pid,body.frame.model_dump(),body.confirmed))
    @app.get('/api/projects/{pid}/frames')
    def problem_history(pid:str):return use(lambda s:s.problem_history(pid))
    @app.get('/api/projects/{pid}/frames/{fid}/conditions')
    def frame_conditions(pid:str,fid:str,version:int|None=None):
        return use(lambda s:s.boundary_workspace(pid,fid,version))
    @app.post('/api/projects/{pid}/frames/{fid}/conditions',status_code=201)
    def add_frame_condition(pid:str,fid:str,body:AddCondition):
        return use(lambda s:s.add_condition_rule(pid,fid,body.model_dump()))
    @app.post('/api/projects/{pid}/frames/{fid}/conditions/{rule}/observations',status_code=201)
    def observe_frame_condition(pid:str,fid:str,rule:str,body:ConditionObservation):
        return use(lambda s:s.observe_condition_rule(pid,fid,rule,body.model_dump()))
    @app.post('/api/projects/{pid}/sources',status_code=201)
    async def upload(pid:str,file:UploadFile=File(...),rights:str=Form(...),nature:str=Form('user_provided')):
        if nature not in ('user_provided','synthetic_demo'):raise ValueError('数据身份无效')
        raw=await file.read(MAX_BYTES+1);await file.close()
        return use(lambda s:s.ingest(pid,file.filename or 'upload.txt',raw,rights,nature))
    @app.get('/api/projects/{pid}/sources/{sid}')
    def source(pid:str,sid:str):return use(lambda s:s.source(pid,sid))
    @app.post('/api/projects/{pid}/sources/{sid}/ocr')
    def draft_ocr(pid:str,sid:str,body:OcrRequest):return use(lambda s:s.draft_page_ocr(pid,sid,body.page))
    @app.get('/api/projects/{pid}/sources/{sid}/ocr/{page}/image')
    def scanned_page(pid:str,sid:str,page:int):
        return Response(use(lambda s:s.scanned_page_image(pid,sid,page)),media_type='image/png')
    @app.post('/api/projects/{pid}/sources/{sid}/ocr/{page}/review')
    def review_ocr(pid:str,sid:str,page:int,body:OcrReview):return use(lambda s:s.confirm_page_ocr(pid,sid,page,body.model_dump()))
    @app.post('/api/projects/{pid}/sources/{sid}/structured-spans')
    def structured_spans(pid:str,sid:str):return use(lambda s:s.augment_open_fulltext(pid,sid))
    @app.post('/api/projects/{pid}/sources/{sid}/tables/{page}/draft')
    def pdf_table_draft(pid:str,sid:str,page:int):return use(lambda s:s.draft_pdf_tables(pid,sid,page))
    @app.get('/api/projects/{pid}/sources/{sid}/tables/{page}/image')
    def pdf_table_image(pid:str,sid:str,page:int):
        return Response(use(lambda s:s.pdf_table_page_image(pid,sid,page)),media_type='image/png')
    @app.post('/api/projects/{pid}/sources/{sid}/tables/{page}/review')
    def pdf_table_review(pid:str,sid:str,page:int,body:PdfTableReview):
        return use(lambda s:s.confirm_pdf_table(pid,sid,page,body.model_dump()))
    @app.get('/api/projects/{pid}/sources/{sid}/content')
    def source_content(pid:str,sid:str):
        source=use(lambda s:s.source(pid,sid,True))
        return Response(source['content'],media_type=source['mime'],headers={'Content-Disposition':'attachment; filename="research-source'+Path(source['name']).suffix+'"'})
    @app.post('/api/projects/{pid}/search')
    def local_search(pid:str,body:SearchQuery):return use(lambda s:s.search(pid,body.query))
    @app.post('/api/projects/{pid}/search/hybrid')
    def hybrid_local_search(pid:str,body:SearchQuery):return use(lambda s:s.hybrid_search(pid,body.query))
    @app.get('/api/projects/{pid}/sources/{sid}/review')
    def get_local_evidence_review(pid:str,sid:str):return use(lambda s:s.evidence_review(pid,sid))
    @app.post('/api/projects/{pid}/sources/{sid}/review')
    def save_local_evidence_review(pid:str,sid:str,body:EvidenceReview):
        return use(lambda s:s.review_evidence(pid,sid,None,body.model_dump()))
    @app.post('/api/projects/{pid}/references/search')
    def reference_search(pid:str,body:SearchQuery):
        use(lambda s:s.project(pid))
        retrieval=LiteratureRequest(literature_backoff)
        try:
            works=crossref_search(body.query,retrieval=retrieval)
        except (ProviderRateLimited,InvalidProviderReply,httpx.HTTPError) as exc:
            status,failure=provider_failure(exc)
            local=use(lambda s:s.hybrid_search(pid,body.query))
            locations=[{key:item[key] for key in ('source_id','locator','kind','routes')} for item in local['results']]
            record=reference_receipt(pid,'evidence.reference_search',retrieval,status,query=body.query,
                count=0,local_count=len(locations),fallback='local_search',reading_scope='local_materials',
                local_scope=local['scope'],local_locations=locations,**failure)
            return {**record,'results':[],'local_results':local['results'],'local_scope':local['scope']}
        matches,screening=screen_literature(body.query,works)
        results=[]
        for group in literature_groups(matches):
            versions={}
            for index in group:
                item=matches[index]
                versions.setdefault(item['doi'].casefold(),item)
            first,*other=versions.values()
            results.append({**first,'versions':other})
        record=reference_receipt(pid,'evidence.reference_search',retrieval,'completed',query=body.query,
            count=len(results),metadata_count=len(works),reading_scope='bibliographic_metadata_only',screening=screening)
        return {**record,'results':results,'scope':'Crossref书目元数据，未阅读论文全文'}

    def reference_receipt(pid,kind,retrieval,status,**details):
        record={'status':status,'attempts':retrieval.attempts,**details}
        def persist(store):
            with store.lab.tx():store.event(pid,kind,record)
        use(persist)
        return record

    def verified_work(pid,request,retrieval,kind):
        doi=canonical_doi(request.doi)
        try:
            return doi,crossref_work(doi,retrieval=retrieval),None
        except (ProviderRateLimited,InvalidProviderReply,httpx.HTTPError) as exc:
            return doi,None,provider_failure(exc)
        except (KeyError,ValueError) as exc:
            status='doi_not_verified' if isinstance(exc,KeyError) else 'identity_mismatch'
            reference_receipt(pid,kind,retrieval,status,doi=doi,reading_scope='none')
            raise

    def save_bibliography(pid,work):
        raw=json.dumps(work,ensure_ascii=False,indent=2).encode()
        return use(lambda s:s.ingest(pid,work['doi'].replace('/','_')+'.json',raw,
            work['rights'],'bibliographic_metadata',work))

    @app.get('/api/projects/{pid}/references/history')
    def reference_history(pid:str):
        return use(lambda s:s.reference_history(pid))

    @app.post('/api/projects/{pid}/references',status_code=201)
    def reference_import(pid:str,body:ReferenceImport):
        use(lambda s:s.project(pid))
        kind='evidence.reference_checked'
        retrieval=LiteratureRequest(literature_backoff)
        doi,work,problem=verified_work(pid,body,retrieval,kind)
        if problem:
            status,details=problem
            cached=use(lambda s:s.saved_reference(pid,doi,metadata_only=True))
            record=reference_receipt(pid,kind,retrieval,status,doi=doi,source_id=cached['id'] if cached else None,
                fallback='saved_source' if cached else None,reading_scope='bibliographic_metadata_only' if cached else 'none',**details)
            if cached:
                return {**cached,'reference_receipt':record}
            return JSONResponse({'detail':'书目服务暂不可用，请稍后重试',**record},
                status_code=429 if status=='rate_limited' else 502)
        source=save_bibliography(pid,work)
        reference_receipt(pid,kind,retrieval,'completed',doi=doi,source_id=source['id'],reading_scope='bibliographic_metadata_only')
        return source

    @app.post('/api/projects/{pid}/references/fulltext')
    def reference_fulltext(pid:str,body:ReferenceImport):
        use(lambda s:s.project(pid))
        kind='evidence.fulltext_checked'
        retrieval=LiteratureRequest(literature_backoff)
        doi,work,problem=verified_work(pid,body,retrieval,kind)
        source=None
        fallback=None
        details={}
        if problem:
            state,details=problem
        else:
            try:
                raw,record=get_open_fulltext(doi,retrieval=retrieval)
                document={**work,**record,'rights':'; '.join(record['license_links'])}
                source=use(lambda s:s.ingest(pid,f"{document['pmcid']}.xml",raw,document['rights'],
                    'open_access_fulltext',document))
                state='fulltext_parsed'
            except FulltextUnavailable as exc:
                state=exc.state
            except (ProviderRateLimited,InvalidProviderReply,httpx.HTTPError) as exc:
                state,details=provider_failure(exc)
        if source is None:
            if state in ('rate_limited','provider_unavailable'):
                source=use(lambda s:s.saved_reference(pid,doi))
                if source:fallback='saved_source'
            if source is None and work:
                source=save_bibliography(pid,work)
                fallback='metadata_only'
        receipt=reference_receipt(pid,kind,retrieval,state,doi=doi,source_id=source['id'] if source else None,
            fallback=fallback,reading_scope=source['metadata']['retrieval_scope'] if source else 'none',
            provider='Europe PMC',metadata_provider='Crossref',**details)
        return {**receipt,'source':source}
    def tracked_model(pid,purpose,connection,invoke):
        if pid is not None:use(lambda s:s.project(pid))
        call_id=uuid.uuid4().hex;start=time.perf_counter()
        def started(s):
            s.db.execute('INSERT INTO research_model_calls VALUES (?,?,?,?,?,?,?,?,?)',(call_id,pid,connection[1] or None,'running','{}',None,None,None,time.time()));s.db.commit()
        use(started)
        try:result=invoke()
        except Exception as exc:
            def failed(s):
                s.db.execute('UPDATE research_model_calls SET state=?,usage=?,receipt=?,duration_ms=?,error=? WHERE id=?',('failed',json.dumps(getattr(exc,'usage',{})),getattr(exc,'receipt',None),(time.perf_counter()-start)*1000,type(exc).__name__,call_id));s.db.commit()
            use(failed);raise
        s=ResearchStore(path)
        try:
            with s.lab.tx():
                s.db.execute('UPDATE research_model_calls SET state=?,usage=?,receipt=?,duration_ms=? WHERE id=?',('completed',json.dumps(result['usage']),result['external_receipt_id'],(time.perf_counter()-start)*1000,call_id))
                s.event(pid,purpose,{'model':result['model'],'usage':result['usage'],'receipt':result['external_receipt_id'],'source_scope':'explicit_consent_no_uploaded_material','review':'not_run'})
        finally:s.close()
        return result
    @app.post('/api/topic-drafts')
    def suggest_topic(body:TopicDraftRequest):
        if not body.consent_to_send_question:raise ValueError('请先同意将研究问题发送给已配置模型')
        connection=settings.connection()
        if not model_configuration(connection)['configured']:raise ValueError('请先在设置中配置模型，或手动填写课题')
        model_result=tracked_model(None,'model.topic_draft',connection,
            lambda:draft_topic(body.question,body.language,connection=connection))
        review=review_topic(model_result['proposal'],body.question,body.language)
        return use(lambda s:s.save_topic_draft(body.question,review,model_result))
    @app.post('/api/projects/{pid}/model-assist')
    def assist(pid:str,body:ModelAssist):
        if not body.consent_to_send_question:raise ValueError('需先同意将课题描述发送到已配置模型；上传材料不会随之发送')
        brief=use(lambda s:s.project(pid))
        connection=settings.connection()
        return tracked_model(pid,'model.structure_draft',connection,
            lambda:model_assist({k:brief[k] for k in ('title','question','goal','baseline','constraints')},connection=connection))
    @app.post('/api/projects/{pid}/crossover-assist')
    def crossover_assist(pid:str,body:ModelAssist):
        if not body.consent_to_send_question:raise ValueError('需先同意发送课题结构与公开机制摘要；上传材料不会随之发送')
        brief=use(lambda s:s.project(pid));frame=use(lambda s:s.frame(pid));cs=use(lambda s:[c for c in s.candidates(pid) if c.get('origin')!='active_discovery'])
        if not cs:raise ValueError('请先生成当前问题版本的候选')
        connection=settings.connection()
        result=tracked_model(pid,'model.crossover_discussion',connection,lambda:model_crossover(brief,frame,cs,connection=connection))
        return {'candidates':use(lambda s:s.apply_model_advice(pid,frame['id'],result)),'usage':result['usage'],'scientific_review':'not_run'}
    @app.post('/api/projects/{pid}/candidates')
    def candidates(pid:str):return use(lambda s:s.generate(pid))
    @app.get('/api/projects/{pid}/mechanism-cards')
    def list_mechanism_cards(pid:str):return use(lambda s:s.mechanism_cards(pid))
    @app.post('/api/projects/{pid}/mechanism-cards',status_code=201)
    def create_mechanism_card(pid:str,body:MechanismCapture):
        return use(lambda s:s.capture_local_mechanism(pid,body.model_dump()))
    @app.get('/api/projects/{pid}/mechanism-cards/{card_id}/versions')
    def mechanism_versions(pid:str,card_id:str):return use(lambda s:s.mechanism_history(pid,card_id))
    @app.get('/api/projects/{pid}/mechanism-cards/{card_id}/failed-transfers')
    def failed_transfers(pid:str,card_id:str):return use(lambda s:s.failed_mechanism_transfers(pid,card_id))
    @app.post('/api/projects/{pid}/mechanism-cards/{card_id}/versions')
    def update_mechanism_card(pid:str,card_id:str,body:MechanismRevision):
        return use(lambda s:s.revise_mechanism(pid,card_id,body.model_dump()))
    @app.post('/api/projects/{pid}/mechanism-cards/{card_id}/merge')
    def merge_mechanism_cards(pid:str,card_id:str,body:MechanismMerge):
        return use(lambda s:s.merge_mechanisms(pid,card_id,body.model_dump()))
    @app.get('/api/projects/{pid}/mechanism-cards/{card_id}/links')
    def mechanism_links(pid:str,card_id:str):
        return use(lambda s:s.mechanism_links(pid,card_id))
    @app.post('/api/projects/{pid}/mechanism-cards/{card_id}/links',status_code=201)
    def create_mechanism_link(pid:str,card_id:str,body:MechanismLink):
        return use(lambda s:s.create_mechanism_link(pid,card_id,body.model_dump()))
    @app.post('/api/projects/{pid}/mechanism-cards/{card_id}/links/{link_id}/retire')
    def retire_mechanism_link(pid:str,card_id:str,link_id:str,body:RetireMechanismLink):
        return use(lambda s:s.retire_mechanism_link(pid,card_id,link_id,body.reason))
    @app.post('/api/projects/{pid}/discoveries',status_code=202)
    def start_discovery(pid:str,body:DiscoveryRequest,request:Request):
        if not body.consent_to_external_discovery:raise ValueError('请先同意主动发现的外部调用范围')
        connection=settings.connection();config=model_configuration(connection)
        if not config['configured']:raise ValueError('主动发现需要已配置的模型连接器')
        budget=settings.discovery_request(body)
        result=use(lambda s:s.start_discovery(pid,budget,request.headers.get('idempotency-key'),
            model_connection=_model_receipt(config,connection),revisit_task_id=body.revisit_task_id))
        if result['state']=='queued':pool.submit(discovery_worker,pid,result['id'],connection)
        return result
    @app.get('/api/projects/{pid}/discoveries/{run_id}')
    def get_discovery(pid:str,run_id:str):return use(lambda s:s.discovery(pid,run_id))
    @app.get('/api/projects/{pid}/discoveries/{run_id}/candidates')
    def discovery_candidates(pid:str,run_id:str):
        def read(s):
            result=s.discovery(pid,run_id)['result'] or {}
            return [s.candidate(pid,cid) for cid in result.get('published_candidate_ids',[])]
        return use(read)
    @app.get('/api/projects/{pid}/discoveries/{run_id}/sources/{sid}/review')
    def get_discovery_evidence_review(pid:str,run_id:str,sid:str):
        return use(lambda s:s.evidence_review(pid,sid,run_id))
    @app.post('/api/projects/{pid}/discoveries/{run_id}/sources/{sid}/review')
    def save_discovery_evidence_review(pid:str,run_id:str,sid:str,body:EvidenceReview):
        return use(lambda s:s.review_evidence(pid,sid,run_id,body.model_dump()))
    @app.post('/api/projects/{pid}/discoveries/{run_id}/mechanisms/{native_id}/card',status_code=201)
    def capture_mechanism(pid:str,run_id:str,native_id:str):
        return use(lambda s:s.capture_discovered_mechanism(pid,run_id,native_id))
    @app.post('/api/projects/{pid}/discoveries/{run_id}/cancel')
    def cancel_discovery(pid:str,run_id:str):return use(lambda s:s.cancel_discovery(pid,run_id))
    @app.post('/api/projects/{pid}/discoveries/{run_id}/assets',status_code=201)
    def save_discovery(pid:str,run_id:str,body:SaveDiscovery):
        return use(lambda s:s.save_discovery_asset(pid,run_id,body.model_dump()))
    @app.get('/api/projects/{pid}/candidates/{cid}/transfer')
    def transfer_workspace(pid:str,cid:str):return use(lambda s:s.transfer_workspace(pid,cid))

    @app.post('/api/projects/{pid}/candidates/{cid}/transfer/versions')
    def revise_transfer(pid:str,cid:str,body:TransferRevision):
        return use(lambda s:s.revise_transfer(pid,cid,body.model_dump()))

    @app.post('/api/projects/{pid}/candidates/{cid}/transfer/reviews')
    def review_transfer(pid:str,cid:str,body:TransferReview):
        return use(lambda s:s.review_transfer(pid,cid,body.model_dump()))

    @app.get('/api/projects/{pid}/candidates/{cid}/study')
    def study_workspace(pid:str,cid:str):return use(lambda s:s.study_workspace(pid,cid))

    @app.post('/api/projects/{pid}/candidates/{cid}/study/versions')
    def revise_study(pid:str,cid:str,body:StudyRevision):
        return use(lambda s:s.revise_study(pid,cid,body.model_dump()))

    @app.get('/api/projects/{pid}/comparison')
    def compare_candidates(pid:str,discovery_id:str|None=None):
        return use(lambda s:s.compare_candidates(pid,discovery_id))

    @app.put('/api/projects/{pid}/comparison/weights')
    def update_ranking(pid:str,body:RankingWeights):
        return use(lambda s:s.update_ranking(pid,body.model_dump()))

    @app.post('/api/projects/{pid}/reviewers',status_code=201)
    def register_reviewer(pid:str,body:ReviewerRegistration):
        return use(lambda s:s.register_reviewer(pid,body.model_dump()))

    @app.post('/api/projects/{pid}/reviewers/{rid}/revoke')
    def revoke_reviewer(pid:str,rid:str,body:ChangeAuthority):
        return use(lambda s:s.revoke_reviewer(pid,rid,body.reason))

    @app.get('/api/projects/{pid}/candidates/{cid}/authority')
    def authority_workspace(pid:str,cid:str):return use(lambda s:s.authority_workspace(pid,cid))

    @app.post('/api/projects/{pid}/candidates/{cid}/authority/review-requests')
    def request_domain_review(pid:str,cid:str,body:ReviewRequest):
        return use(lambda s:s.prepare_domain_review(pid,cid,body.model_dump()))

    @app.post('/api/projects/{pid}/candidates/{cid}/authority/signatures')
    def add_domain_signature(pid:str,cid:str,body:ReviewSignature):
        return use(lambda s:s.accept_domain_signature(pid,cid,body.model_dump()))

    @app.post('/api/projects/{pid}/candidates/{cid}/authority/grants')
    def grant_manual_authority(pid:str,cid:str,body:ManualAuthorization):
        return use(lambda s:s.authorize_manual(pid,cid,body.model_dump()))

    @app.post('/api/projects/{pid}/candidates/{cid}/authority/grants/{gid}/revoke')
    def revoke_manual_authority(pid:str,cid:str,gid:str,body:ChangeAuthority):
        return use(lambda s:s.revoke_manual(pid,cid,gid,body.reason))

    @app.get('/api/projects/{pid}/candidates/{cid}/trials')
    def trials(pid:str,cid:str):return use(lambda s:s.trial_workspace(pid,cid))

    @app.post('/api/projects/{pid}/candidates/{cid}/trials')
    def start_trial(pid:str,cid:str,body:TrialAdmission):
        return use(lambda s:s.admit_trial(pid,cid,body.model_dump()))

    @app.post('/api/projects/{pid}/candidates/{cid}/trials/{tid}/observations')
    def attach_trial(pid:str,cid:str,tid:str,body:TrialUpload):
        return use(lambda s:s.attach_trial_log(pid,cid,tid,body.source_id))

    @app.post('/api/projects/{pid}/candidates/{cid}/trials/{tid}/signature')
    def sign_trial(pid:str,cid:str,tid:str,body:TrialSignature):
        return use(lambda s:s.sign_trial(pid,cid,tid,body.signature))

    @app.post('/api/projects/{pid}/candidates/{cid}/trials/{tid}/cancel')
    def cancel_trial(pid:str,cid:str,tid:str,body:ChangeAuthority):
        return use(lambda s:s.cancel_trial(pid,cid,tid,body.reason))

    @app.get('/api/projects/{pid}/candidates/{cid}/decision')
    def decision_receipt(pid:str,cid:str):
        def read(store):
            store.candidate(pid,cid)
            return store.last_decision_receipt(pid,cid)
        return use(read)

    @app.get('/api/projects/{pid}/revisit')
    def revisit_workspace(pid:str):return use(lambda s:s.revisit_workspace(pid))

    @app.post('/api/projects/{pid}/revisit/findings')
    def record_negative(pid:str,body:NegativeFinding):return use(lambda s:s.record_manual_negative(pid,body.model_dump()))

    @app.post('/api/projects/{pid}/revisit/materials')
    def link_revisit_material(pid:str,body:RevisitMaterial):return use(lambda s:s.link_revisit_material(pid,body.model_dump()))

    @app.post('/api/projects/{pid}/revisit/findings/{fid}/tag')
    def tag_negative(pid:str,fid:str,body:NegativeTag):return use(lambda s:s.tag_negative(pid,fid,body.model_dump()))

    @app.post('/api/projects/{pid}/revisit/tasks/{tid}')
    def resolve_revisit(pid:str,tid:str,body:RevisitAction):
        return use(lambda s:s.resolve_revisit(pid,tid,body.model_dump()))

    @app.post('/api/projects/{pid}/candidates/{cid}/decision')
    def decision(pid:str,cid:str,body:Decision):return use(lambda s:s.decide(pid,cid,body.model_dump()))
    @app.post('/api/projects/{pid}/plans',status_code=201)
    def plan(pid:str,body:PlanInput):return use(lambda s:s.create_plan(pid,body.model_dump()))
    @app.post('/api/projects/{pid}/plans/{plan_id}/run',status_code=202)
    def run(pid:str,plan_id:str,request:Request):
        key=request.headers.get('idempotency-key')
        if not key or len(key)>200:raise ValueError('执行请求需要幂等键')
        result=use(lambda s:s.start_run(pid,plan_id,key))
        if result['state']=='queued':pool.submit(worker,result['id'])
        return result
    @app.get('/api/projects/{pid}/runs/{job}')
    def run_status(pid:str,job:str):return use(lambda s:s.run(pid,job))
    @app.post('/api/projects/{pid}/runs/{job}/retry',status_code=202)
    def retry(pid:str,job:str):
        def action(s):s.run(pid,job);s.lab.retry(job,ACTOR,TENANT);return s.run(pid,job)
        result=use(action);pool.submit(worker,job);return result
    @app.post('/api/projects/{pid}/runs/{job}/cancel')
    def cancel(pid:str,job:str):
        def action(s):s.run(pid,job);s.lab.cancel(job,ACTOR,TENANT);return s.run(pid,job)
        return use(action)
    @app.post('/api/projects/{pid}/assets',status_code=201)
    def save(pid:str,body:SaveAsset):return use(lambda s:s.save_asset(pid,body.model_dump()))
    @app.get('/api/projects/{pid}/assets/{aid}')
    def asset(pid:str,aid:str):return use(lambda s:s.asset(pid,aid))
    @app.get('/api/projects/{pid}/assets/{aid}/export')
    def export(pid:str,aid:str):
        raw=use(lambda s:export_asset(s,pid,aid))
        return Response(raw,media_type='application/zip',headers={'Content-Disposition':f'attachment; filename="hyper-science-{aid[:10]}.zip"'})
    @app.get('/api/examples/{kind}')
    def example(kind:str):
        if kind not in ('linear','nonlinear'):raise KeyError('示例不存在')
        return Response(example_csv(kind),media_type='text/csv',headers={'Content-Disposition':f'attachment; filename="synthetic-{kind}.csv"'})

    dist=ROOT/'web/dist'
    if (dist/'assets').exists():app.mount('/assets',StaticFiles(directory=dist/'assets'),name='assets')
    @app.get('/hyper.svg')
    def favicon():return FileResponse(ROOT/'web/public/hyper.svg',media_type='image/svg+xml')
    @app.get('/')
    def index():
        if not (dist/'index.html').exists():return JSONResponse({'detail':'请先在web目录运行npm install与npm run build'},status_code=503)
        return FileResponse(dist/'index.html',headers={'Cache-Control':'no-cache'})
    return app
