"""Bounded source-first exploration, durable pools, repair and continuation."""
import time
import uuid
from copy import deepcopy
from datetime import datetime, timezone
from functools import partial
from inspect import signature
import httpx
from app.connectors import ModelOutputError,model_configuration
from app.schemas import frame_for_model
from app.serialization import canonical,digest
from app.evidence import normalized_text, public_source_key
from app.literature import literature_groups, screen_literature
from app.literature_http import LiteratureBackoff
from app.crossover.assets import DiscoveryCancelled,rule_code
from app.crossover.contracts import Agenda,Synthesis,Challenges,NativeSet,NativeMechanism,ExpansionPlan
from app.crossover import functions
from app.crossover.judgment import review,review_native,POLICY_HASH
from app.crossover.discipline import number,target_terms_in_query
from app.crossover.graph import closure,native_graph_errors
from app.crossover.mapping import compile_mapping,mapping_skeleton,recover_extra_slots,type_check
from app.crossover.public_requirements import assess_public_requirements
from app.crossover.recall import check_requirements, mapping_evidence_band, mechanism_origin, rank_mechanisms, version_mechanism_key
from app.crossover.study import PRIOR_MODES, bounded_claim, directional_text, evaluate_predictions, evaluate_prior_work, valid_public_anchor

DISCOVERY_VERSION = 'source_first_v4_compiled'


class BudgetReached(Exception):pass


def authority_error(error):
    protected={'scientific_review','scientific_status','auto_execute','authorization','authorized','approved',
               'gates','policy','policy_hash','decision','accepted','validation_result'}
    return any(d.get('type')=='extra_forbidden' and str((d.get('field') or [''])[-1]).casefold() in protected for d in error.diagnostics)


class DiscoveryEngine:
    def __init__(self,store,project,run_id,model=None,search=None,taxonomy=None, *, connection=None,literature_backoff=None):
        self.store=store;self.project=project;self.run_id=run_id
        self.model=model or (partial(functions.model_json,connection=connection) if connection is not None else functions.model_json)
        self.model_name=connection[1] if connection is not None else None
        self.literature_backoff=literature_backoff or LiteratureBackoff()
        self.search=search or partial(functions.search_public,backoff=self.literature_backoff)
        self.taxonomy=taxonomy or functions.field_catalog
        self.calls=[];self.logs=[];self.sources=[];self.natives=[];self.references=[];self.native_rejected=[]
        self.target=None;self.catalog=[];self.catalog_receipt=None;self.gaps=[];self.proposals=[];self.challenges=[];self.rejected=[]
        self.repairs=[];self.batches=[];self.exploration=[];self.tried=set();self.extracted=set()
        self.config={};self.agenda=None;self.frozen=None;self.draft_seq=0
        self.recall={'library':None,'mapping_batches':[]}
        self.registry_origins={}
        self.prior_routes={}

    def checkpoint(self,stage,detail=None):self.store.discovery_progress(self.project,self.run_id,stage,detail)
    def remaining_calls(self):return self.config['model_call_budget']-len(self.calls)
    def remaining_repairs(self):
        return self.config['repair_budget']-sum(row['kind']!='extra_mapping_slots' for row in self.repairs)

    def call(self,stage,schema,prompt,payload,tokens):
        if self.remaining_calls()<=0:raise BudgetReached('model_call_budget_reached')
        self.checkpoint(stage)
        call_id=uuid.uuid4().hex;started=time.monotonic();model=self.model_name or model_configuration().get('model') or 'configured-model'
        with self.store.lab.tx():
            self.store.db.execute('INSERT INTO research_model_calls VALUES (?,?,?,?,?,?,?,?,?)',
                (call_id,self.project,model,'running','{}',None,0,None,time.time()))
            self.store.event(self.project,'discovery.model_started',{'discovery_id':self.run_id,'call_id':call_id,
                'stage':stage,'input_hash':digest(payload),'scope':'explicit_discovery_consent_no_uploaded_material'})
        try:
            result=self.model(schema,prompt,payload,tokens);parsed=schema.model_validate(result['data']).model_dump()
        except Exception as exc:
            usage=exc.usage if isinstance(exc,ModelOutputError) else {};receipt=exc.receipt if isinstance(exc,ModelOutputError) else None
            self.record_call(call_id,'failed',usage,receipt,started,'输出契约或外部服务失败；费用可能已产生')
            if isinstance(exc,ModelOutputError):self.checkpoint(stage+'_failed',{'call_id':call_id,'diagnostics':exc.diagnostics,'untrusted_model_output':exc.output})
            raise
        self.record_call(call_id,'completed',result.get('usage',{}),result.get('external_receipt_id'),started,None)
        self.checkpoint(stage+'_recorded',{'data':parsed,'call_id':call_id,'output_hash':digest(parsed)});return parsed

    def record_call(self,call_id,state,usage,receipt,started,error):
        record={'call_id':call_id,'state':state,'usage':usage,'receipt':receipt,'duration_ms':round((time.monotonic()-started)*1000),'error':error}
        self.calls.append(record)
        with self.store.lab.tx():
            self.store.db.execute('UPDATE research_model_calls SET state=?,usage=?,receipt=?,duration_ms=?,error=? WHERE id=?',
                (state,canonical(usage),receipt,record['duration_ms'],error,call_id))
            self.store.event(self.project,'discovery.model_finished',{'discovery_id':self.run_id,**record})

    def generated(self,stage,schema,prompt,payload,tokens):
        try:return self.call(stage,schema,prompt,payload,tokens)
        except ModelOutputError as exc:
            if authority_error(exc):raise
            if self.remaining_repairs()<=0 or self.remaining_calls()<=0:raise
            record={'kind':'json_contract','stage':stage,'before_hash':digest(exc.output),'before_output':exc.output,
                    'diagnostics':exc.diagnostics,'outcome':'started','content_preservation':'not_verified; new output rechecked against sources and graph'}
            self.repairs.append(record);self.checkpoint('repair_started',record)
            try:
                # Source-only extraction remains target blind during repair.
                result=self.call('repair_json',schema,functions.FORMAT_PROMPT+prompt,
                    {'original_input':payload,'untrusted_output':exc.output,'diagnostics':exc.diagnostics},tokens)
                record.update(outcome='repaired',after_hash=digest(result),after=result);self.checkpoint('repair_recorded',record);return result
            except Exception:
                record['outcome']='failed';self.checkpoint('repair_recorded',record);raise

    def gather(self,q):
        fid=q.get('field_id') if q['route'] in ('source','prior_art') else None
        min_year=q.get('min_year')
        previous=next((entry for entry in self.logs if (normalized_text(entry['query']),entry.get('field_id'),entry.get('min_year'))==
                       (normalized_text(q['query']),fid,min_year)),None)
        if previous is not None:return previous
        if len(self.logs)>=self.config['query_budget']:return None
        if q['route']=='source' and (fid not in {f['field_id'] for f in self.catalog} or fid==self.target['field_id']):
            self.gaps.append('来源查询未使用有效外学科，已跳过：'+q['query']);return False
        if q['route']=='source' and target_terms_in_query(q['query'],self.agenda['target_terms']):
            self.gaps.append('来源检索含目标专有词，已阻止该查询：'+q['query'])
            self.checkpoint('source_query_blocked',{'query':q['query'],'reason':'来源查询带入目标专有词，未执行'});return False
        self.checkpoint('retrieving',q);limit=self.config['results_per_query']
        parameters=signature(self.search).parameters
        kwargs={'min_year':min_year} if min_year is not None and 'min_year' in parameters else {}
        if self.config.get('allow_arxiv_search') and 'allow_arxiv' in parameters:
            kwargs['allow_arxiv']=True
        args=(q['query'],limit,fid) if fid is not None else (q['query'],limit)
        records,attempts=self.search(*args,**kwargs)
        added=[]
        matches=[]
        receipt_id=f'Q{len(self.logs)+1:03d}'
        exclusions={**self.frozen.get('excluded_evidence', {}), **self.store.excluded_evidence(self.project)}
        skipped=[]
        eligible=[]
        for record in records[:limit]:
            if min_year is not None and (not record.get('year') or record['year']<min_year):
                continue
            if q['route']=='prior_art' and fid is not None and number((record.get('taxonomy',{}).get('field') or {}).get('id'))!=fid:
                continue
            evidence_key=public_source_key(record)
            if evidence_key in exclusions:
                skipped.append({'source_key':evidence_key,'review_revision':exclusions[evidence_key]})
                continue
            eligible.append(record)
        eligible,screening=screen_literature(q['query'],eligible)
        for record in eligible:
            evidence_key=public_source_key(record)
            key=evidence_key;old=next((s for s in self.sources if s['_key']==key),None)
            trace={k:q[k] for k in ('route','domain','query')};trace.update(field_id=fid,query_id=receipt_id)
            if old:
                if trace not in old['discovered_by']:old['discovered_by'].append(trace)
                matches.append(old['id'])
                continue
            if len(self.sources)>=self.config['source_budget']:continue
            source={**record,'id':f'S{len(self.sources)+1:03d}','_key':key,'discovered_by':[trace]};self.sources.append(source);added.append(source)
            matches.append(source['id'])
        log={**q,'id':receipt_id,'field_id':fid,'attempts':attempts,'new_sources':len(added),'returned_count':len(records),
             'source_budget':self.config['source_budget'],'source_ids':list(dict.fromkeys(matches)),'screening':screening}
        if skipped:log['excluded_sources']=skipped
        if not records and not any(entry['route']==q['route'] and 'local_fallback' in entry for entry in self.logs):
            log['local_fallback']=self.local_search_snapshot(q['query'])
        self.logs.append(log);self.checkpoint('retrieval_recorded',{'log':log,'sources':added});return log

    def local_search_snapshot(self, query):
        results=self.store.hybrid_search(self.project,query)
        return {**results,'results':[{key:value for key,value in hit.items() if key!='text'} for hit in results['results']]}

    def public_search_log(self):
        return [{key:value for key,value in row.items() if key not in ('local_fallback','screening')} for row in self.logs]

    def public_sources(self):
        records=[]
        for s in self.sources:
            r={k:v for k,v in s.items() if k!='_key'};r['routes']=sorted({t['route'] for t in r['discovered_by']});r['sha256']=digest(r);records.append(r)
        return records

    @staticmethod
    def balanced(cards,field):
        groups={}
        for c in cards:groups.setdefault(field(c),[]).append(c)
        result=[]
        while any(groups.values()):
            for group in groups.values():
                if group:result.append(group.pop(0))
        return result

    def balanced_rank(self,by_id,ranked):
        order=[]
        for band in range(3):
            lane=[by_id[item['id']] for item in ranked if mapping_evidence_band(item)==band]
            order.extend(self.balanced(lane,lambda n:n['qualification']['source_field']['id']))
        return order

    def pool_snapshot(self):
        return {'native_mechanisms':self.natives,'reference_mechanisms':self.references,'native_rejected':self.native_rejected,
            'pool_counts':{'mechanisms':len(self.natives),'references':len(self.references),'rejected':len(self.native_rejected),
                           'mapped':len(self.tried),'model_calls':len(self.calls),'repairs':len(self.repairs)}}

    def remember_library_origins(self,cards,receipts,basis):
        for card in cards:
            native,source,_=basis[card['id']]
            receipt=receipts.get(card['id'])
            if native and source and receipt:
                key=mechanism_origin(source,native)
                current=self.registry_origins.get(key)
                own=card['project_id']==self.project
                if current is None or (own and not current['project_owned']):
                    self.registry_origins[key]={**receipt,'project_owned':own,'origin_native':native,'origin_source':source}

    def reuse_mechanisms(self, round_number):
        refs=self.frozen.get('verified_mechanisms',{})
        cards=self.store.frozen_mechanism_cards(self.project,refs)
        if not cards:
            return
        entries=[{'id':card['id'],'reference':{'id':card['id'],**refs[card['id']]},'content':card['content'],
                  'requirements':card['content'].get('requirements',[]),
                  'verification_effort':card['content'].get('verification_effort','unknown')} for card in cards]
        ordered, report=rank_mechanisms(self.frozen['brief'],self.frozen['frame'],self.agenda,entries)
        report['frozen_card_count']=len(refs)
        receipts={row['id']:row for row in report['records']}
        basis={card['id']:self.store.public_mechanism_basis(card) for card in cards}
        for card in cards:
            receipts[card['id']]['scope']=basis[card['id']][2]
        self.remember_library_origins(cards,receipts,basis)
        # Keep most of the run's capacity for discovery of new mechanisms.
        cap=max(1,self.config['native_budget']//3)
        added=[]
        for receipt in ordered:
            native,source,scope=basis[receipt['id']]
            if scope!='public_basis':
                continue
            native=deepcopy(native)
            key=mechanism_origin(source,native)
            governing=self.registry_origins[key]
            if governing['id']!=receipt['id']:
                receipt['status']='duplicate_origin'
                continue
            if len(added)>=cap:
                receipt['status']='outside_reuse_budget'
                continue
            existing=next((item for item in self.sources if public_source_key(item)==public_source_key(source)),None)
            if existing is None and len(self.sources)>=self.config['source_budget']:
                receipt['status']='source_budget_reached'
                continue
            source_id=existing['id'] if existing else f'S{len(self.sources)+1:03d}'
            native['source_id']=source_id
            trace={'route':'source','domain':'mechanism_registry','query':'verified_mechanism_card','field_id':None}
            attributes={k:v for k,v in source.items() if k not in ('sha256','routes','discovered_by')}
            published_source=existing or {**attributes,'id':source_id,'discovered_by':[trace],
                '_key':public_source_key(source)}
            qualification=review_native(native,[published_source],self.target)
            if not qualification['accepted'] or qualification['classification']!='cross_domain_candidate':
                receipt['status']='source_or_domain_not_eligible'
                receipt['reason']=qualification.get('reason') or 'Source quotation could not be anchored'
                continue
            if existing is None:
                self.sources.append(published_source)
            public_checks=assess_public_requirements(native,published_source,self.frozen['frame'])
            checks=[*receipt['requirements'],*public_checks]
            if any(item['status']=='not_met' for item in public_checks):
                receipt['status']='blocked_precondition'
                receipt['requirements']=checks
                receipt['source_id']=source_id
                receipt['source_object']=native['source_object']
                continue
            native.update(qualification=qualification,round=round_number,batch=len(self.batches)+1,
                exploration_status='unexplored',registry_ref=receipt['card'],recall_preconditions=checks)
            self.natives.append(native)
            self.registry_origins[key]['status']='reused'
            receipt['status']='reused'
            added.append(native)
        if added:
            self.batches.append({'kind':'registry_reuse','round':round_number,
                'source_ids':[item['source_id'] for item in added],'native_ids':[item['native_id'] for item in added]})
        self.recall['library']=report
        self.checkpoint('mechanism_recall_recorded',report)

    def extract_batches(self,round_number):
        excluded=self.store.excluded_evidence(self.project)
        all_sources=[source for source in self.public_sources() if public_source_key(source) not in excluded]
        duplicate_ids=set()
        family={}
        deduplicated=self.recall.setdefault('deduplicated_sources',{})
        blocked_cards=[receipt for receipt in self.registry_origins.values() if receipt['status']=='blocked_precondition']
        library_sources=[{**receipt['origin_source'],'id':'library:'+receipt['id']} for receipt in blocked_cards]
        versions=all_sources+library_sources
        for group in literature_groups(versions):
            work=versions[group[0]]['id']
            seen={}
            for index in sorted(group,key=lambda i:versions[i]['id'] not in self.extracted):
                source=versions[index]
                family[source['id']]=work
                if index>=len(all_sources) or not source.get('abstract'):
                    continue
                key=(normalized_text(source['abstract']),number((source.get('taxonomy',{}).get('field') or {}).get('id')))
                if key in seen:
                    duplicate_ids.add(source['id'])
                    deduplicated[source['id']]={'same_abstract_as':seen[key],'title':source['title'],'basis':'same_work_and_abstract'}
                else:
                    seen[key]=source['id']
        blocked_versions={}
        for receipt,source in zip(blocked_cards,library_sources,strict=True):
            native=receipt['origin_native']
            checks=assess_public_requirements(native,source,self.frozen['frame'])
            key=version_mechanism_key({**native,'recall_preconditions':checks})
            field=number((source.get('taxonomy',{}).get('field') or {}).get('id'))
            if key:blocked_versions.setdefault((family[source['id']],field,key),receipt)
        known={}
        for native in self.natives+self.references:
            if native['source_id'] in family and (key:=version_mechanism_key(native)):
                field=number(native['qualification']['source_field'].get('id'))
                known[(family[native['source_id']],field,key)]=native
        public_filters=self.recall.setdefault('public_filters',{})
        pool=[s for s in all_sources if s['id'] not in self.extracted|duplicate_ids and s.get('abstract') and
              number((s.get('taxonomy',{}).get('field') or {}).get('id')) not in (None,self.target['field_id'])]
        pool=self.balanced(pool,lambda s:s['taxonomy']['field']['id'])
        for start in range(0,len(pool),self.config['source_batch_size']):
            if len(self.natives)>=self.config['native_budget']:break
            if self.remaining_calls()<3:break
            batch=pool[start:start+self.config['source_batch_size']];ids={s['id'] for s in batch}
            try:
                extracted=self.generated('extract_native_mechanisms',NativeSet,functions.NATIVE_PROMPT,
                    {'sources':[self.native_source(s) for s in batch]},6800)
            except ModelOutputError as exc:
                if authority_error(exc):raise
                self.extracted.update(ids)
                self.batches.append({'kind':'extraction','round':round_number,'source_ids':sorted(ids),'native_ids':[],'outcome':'format_failed'})
                self.gaps.append('一批来源抽取格式未修复，保留诊断并继续其余来源；不是科学反证。')
                self.checkpoint('extraction_batch_failed',self.batches[-1]);continue
            self.extracted.update(ids);self.gaps.extend(extracted['gaps']);eligible=[]
            for native in extracted['mechanisms']:
                source=next((s for s in batch if s['id']==native['source_id']),None)
                if source is None:
                    self.native_rejected.append({**native,'qualification':{'accepted':False,'errors':['原生机制引用本批之外的来源']}});continue
                key=digest([public_source_key(source),{k:v for k,v in native.items() if k not in ('native_id','source_id')}])
                native['native_id']='N'+key[:20]
                governing=self.registry_origins.get(mechanism_origin(source,native),{})
                if governing.get('status')=='reused':continue
                if governing.get('status')=='blocked_precondition':
                    self.native_rejected.append({**native,'qualification':{'accepted':False,
                        'errors':['已核验机制卡的必要前提与当前课题明确冲突']},
                        'registry_ref':governing['card'],'recall_preconditions':governing['requirements']})
                    continue
                native=self.repair_native(native,source)
                qualification=review_native(native,[source],self.target)
                card={**native,'qualification':qualification,'batch':len(self.batches)+1,'round':round_number,'exploration_status':'unexplored'}
                if not qualification['accepted']:
                    self.native_rejected.append(card)
                    continue
                checks=assess_public_requirements(native,source,self.frozen['frame'])
                if checks:card['recall_preconditions']=checks
                record={'id':card['native_id'],'title':card['title'],'source_id':source['id'],'requirements':checks}
                if any(item['status']=='not_met' for item in checks):
                    if card['native_id'] in public_filters:continue
                    card['exploration_status']='blocked_precondition'
                    self.native_rejected.append(card)
                    public_filters[card['native_id']]={**record,'status':'blocked_precondition'}
                    continue
                structure_key=version_mechanism_key(card)
                identity=(family[source['id']],number(qualification['source_field'].get('id')),structure_key)
                if governing:=blocked_versions.get(identity):
                    scoped_checks=[*governing['requirements'],*checks]
                    card.update(exploration_status='blocked_precondition',registry_ref=governing['card'],recall_preconditions=scoped_checks)
                    self.native_rejected.append(card)
                    public_filters[card['native_id']]={**record,'status':'blocked_precondition','requirements':scoped_checks}
                    continue
                if structure_key and (prior:=known.get(identity)):
                    if card['native_id']==prior['native_id']:continue
                    public_filters[card['native_id']]={**record,'status':'duplicate_public_mechanism',
                        'representative_id':prior['native_id'],'representative_source_id':prior['source_id']}
                    continue
                if structure_key:known[identity]=card
                if qualification['classification']=='cross_domain_candidate':
                    eligible.append(card)
                else:self.references.append(card)
            remaining=self.config['native_budget']-len(self.natives)
            if len(eligible)>remaining:
                by_id={item['native_id']:item for item in eligible}
                ranked,_=rank_mechanisms(self.frozen['brief'],self.frozen['frame'],self.agenda,
                    [{'id':identifier,'content':item} for identifier,item in by_id.items()])
                eligible=self.balanced_rank(by_id,ranked)
                for item in eligible[remaining:]:
                    public_filters[item['native_id']]={'id':item['native_id'],'title':item['title'],
                        'source_id':item['source_id'],'status':'outside_native_budget',
                        'requirements':item.get('recall_preconditions',[])}
            retained=eligible[:remaining]
            self.natives.extend(retained)
            added=[item['native_id'] for item in retained]
            self.batches.append({'kind':'extraction','round':round_number,'source_ids':sorted(ids),'native_ids':added})
            self.checkpoint('mechanism_pool_updated',self.pool_snapshot())

    @staticmethod
    def native_source(source):
        # Retrieval routes and query labels may reveal the target problem even
        # when Brief/Frame are absent. Keep them in provenance, not extraction.
        allowed=('id','title','abstract','doi','url','year','taxonomy','topic','provider','rights','retrieval_scope','fulltext_read')
        return {key:source[key] for key in allowed if key in source}

    def repair_native(self,native,source):
        errors=native_graph_errors(native)
        if not errors or self.remaining_repairs()<=0 or self.remaining_calls()<3:return native
        record={'kind':'native_graph','native_id':native['native_id'],'before':deepcopy(native),'errors':errors,'outcome':'started'}
        self.repairs.append(record);self.checkpoint('repair_started',record)
        try:
            repaired=self.generated('repair_native_graph',NativeMechanism,functions.NATIVE_REPAIR_PROMPT,
                {'native_mechanism':native,'source':self.native_source(source),'errors':errors},6800)
        except ModelOutputError:
            record['outcome']='failed';self.checkpoint('repair_recorded',record);return native
        preserved=all(repaired[k]==v for k,v in native.items() if k not in ('entities','relations'))
        preserved=preserved and [r['direction'] for r in repaired['relations']]==[r['direction'] for r in native['relations']]
        after_errors=native_graph_errors(repaired)
        record.update(after=repaired,after_errors=after_errors,protected_content_preserved=preserved,
                      outcome='repaired' if preserved and not after_errors else 'rejected')
        self.checkpoint('repair_recorded',record);return repaired if record['outcome']=='repaired' else native

    def context_sources(self,natives,proposals=()):
        required={n['source_id'] for n in natives};required.update(e['source_id'] for p in proposals for e in p['evidence'])
        prior_ids={sid for p in proposals for sid in self.prior_source_ids(p)};sources=self.public_sources()
        baseline=[s for s in sources if {'baseline','challenge'}&set(s['routes'])][:12]
        ids=required|{s['id'] for s in baseline}|prior_ids
        excluded=self.store.excluded_evidence(self.project)
        return [s for s in sources if s['id'] in ids and public_source_key(s) not in excluded]

    def prior_source_ids(self,proposal,limit=12):
        plan=self.prior_routes.get(proposal['draft_id'],[])
        lists=[entry.get('source_ids',[]) for entry in plan]
        # Give each route some room in the comparison prompt, rather than letting the first fill it.
        ordered=[]
        for rank in range(max((len(items) for items in lists),default=0)):
            ordered.extend(items[rank] for items in lists if len(items)>rank)
        return list(dict.fromkeys(ordered))[:limit]

    def gather_prior_work(self, proposals):
        if not proposals:return
        alternatives=[f for f in self.catalog if f['field_id']!=self.target['field_id']]
        target_domain=self.target['domain'].get('id')
        adjacent=next((f for f in alternatives if f['domain'].get('id')==target_domain),None)
        remaining=self.config['query_budget']-len(self.logs)
        future=max(0,self.config['candidate_budget']-len(self.tried))
        per_candidate=max(1,remaining//max(1,len(proposals)+future))
        oldest=datetime.now(timezone.utc).year-3
        for proposal in proposals:
            self.prior_routes[proposal['draft_id']]=[]
        for index,mode in enumerate(PRIOR_MODES):
            for p in proposals:
                query={'direct':p['prior_art_query'],'synonym':p.get('synonym_query'),'prediction':p.get('prediction_query'),
                       'adjacent':(p.get('synonym_query') or p['prior_art_query']) if adjacent else None,
                       'recent':p['prior_art_query']}[mode]
                plan=self.prior_routes[p['draft_id']]
                scope={'mode':mode,'query':query,'field_id':adjacent['field_id'] if mode=='adjacent' and adjacent else None,
                       'min_year':oldest if mode=='recent' else None}
                if not query:
                    plan.append({**scope,'status':'not_planned'});continue
                if index and sum(item['status'] in ('completed','unavailable','scope_unverified') for item in plan)>=per_candidate:
                    plan.append({**scope,'status':'budget_deferred'});continue
                receipt=self.gather({**scope,'route':'prior_art','domain':adjacent['name'] if mode=='adjacent' else self.target['field']['display_name'],
                    'reason':'核对本题、候选方法和预测在已登记文献中的重合'})
                if not receipt:
                    plan.append({**scope,'status':'budget_deferred'});continue
                status='completed' if any(attempt['status']=='completed' for attempt in receipt['attempts']) else 'unavailable'
                requested={key:scope[key] for key in ('field_id','min_year') if scope[key] is not None}
                if status=='completed' and requested and not receipt.get('source_ids') and not any(
                    attempt['status']=='completed' and all(attempt.get('filters',{}).get(key)==value for key,value in requested.items())
                    for attempt in receipt['attempts']
                ):
                    status='scope_unverified'
                plan.append({**scope,'status':status,'query_id':receipt.get('id'),'source_ids':receipt.get('source_ids',[]),
                    'providers':receipt['attempts'],'returned_count':receipt['returned_count']})

    def prior_work_for(self,proposal,challenge,sources):
        ids=set(self.prior_source_ids(proposal,limit=self.config['source_budget']))|set(proposal['prior_work_ids'])
        ids.update([s['id'] for s in sources if 'baseline' in s['routes']][:4])
        return evaluate_prior_work(proposal,(challenge or {}).get('prior_comparisons',[]),
                                  [source for source in sources if source['id'] in ids],
                                  self.prior_routes.get(proposal['draft_id'],[]))

    def map_batches(self,round_number):
        by_id={n['native_id']:n for n in self.natives if n['native_id'] not in self.tried}
        if not by_id:return
        refs=self.frozen.get('verified_mechanisms',{})
        cards={card['id']:card for card in self.store.frozen_mechanism_cards(self.project,refs)}
        source_keys={source['id']:source['_key'] for source in self.sources}
        exclusions=self.store.excluded_evidence(self.project)
        entries=[]
        for native in by_id.values():
            ref=native.get('registry_ref')
            if ref and ref['id'] not in cards:
                native['exploration_status']='mechanism_changed'
                continue
            if source_keys.get(native['source_id']) in exclusions:
                native['exploration_status']='source_excluded'
                continue
            content=cards[ref['id']]['content'] if ref else native
            checks=check_requirements(self.frozen['frame'],content.get('requirements',[])) if ref else []
            checks.extend(item for item in native.get('recall_preconditions',[]) if item.get('basis'))
            entries.append({'id':native['native_id'],'content':content,'reference':ref,
                            'checks':checks,
                            'verification_effort':content.get('verification_effort','unknown')})
        ranked, report=rank_mechanisms(self.frozen['brief'],self.frozen['frame'],self.agenda,entries)
        pending=self.balanced_rank(by_id,ranked)
        positions={item['native_id']:position for position,item in enumerate(pending,1)}
        for row in ranked:
            row['dispatch_rank']=positions[row['id']]
        self.recall['mapping_batches'].append({'round':round_number,**report})
        self.checkpoint('mapping_recall_ranked',report)
        while pending and len(self.tried)<self.config['candidate_budget']:
            exclusions=self.store.excluded_evidence(self.project)
            if exclusions:
                for native in pending:
                    if source_keys.get(native['source_id']) in exclusions:
                        native['exploration_status']='source_excluded'
                pending=[item for item in pending if item['exploration_status']!='source_excluded']
                if not pending:break
            if self.remaining_calls()<2:raise BudgetReached('model_call_budget_reached')
            size=min(self.config['mapping_batch_size'],self.config['candidate_budget']-len(self.tried));batch=pending[:size];pending=pending[size:]
            ids={n['native_id'] for n in batch};self.tried.update(ids)
            skeletons=[mapping_skeleton(native) for native in batch]
            self.checkpoint('mapping_skeletons_recorded',{'skeletons':skeletons,'round':round_number})
            recovered=False
            try:
                data=self.generated('extract_and_map',Synthesis,functions.SYNTHESIS_PROMPT,
                    {'brief':self.frozen['brief'],'confirmed_frame':frame_for_model(self.frozen['frame']),'agenda':self.agenda,
                     'candidate_budget':len(batch),'native_mechanisms':[
                         {key:native[key] for key in NativeMechanism.model_fields} for native in batch],
                     'mapping_skeletons':skeletons,
                     'sources':self.context_sources(batch)},9000)
            except ModelOutputError as exc:
                if authority_error(exc):raise
                data=functions.valid_synthesis_subset(exc.output)
                if not data:
                    for n in batch:n['exploration_status']='format_failed';n['exploration_reason']='本批输出格式仍未完成，继续评估其他机制。'
                    self.batches.append({'kind':'mapping','round':round_number,'native_ids':sorted(ids),'draft_ids':[],'outcome':'format_failed'})
                    self.gaps.append('一批迁移输出未满足格式契约，保留原始诊断并继续其他机制。')
                    self.checkpoint('mapping_batch_recorded',self.batches[-1]);continue
                recovered=True
                self.checkpoint('mapping_batch_recovered',{'native_ids':sorted(ids),'data':data})
            valid=[];seen=set()
            for p in data['candidates'][:len(batch)]:
                self.draft_seq+=1;p['draft_id']='P'+str(self.draft_seq)
                native=next((n for n in batch if n['native_id']==p['native_id']),None)
                if native is None or p['native_id'] in seen:
                    self.rejected.append({'draft_id':p['draft_id'],'title':p['title'],'reasons':['未绑定本批唯一原生机制'],'proposal':p,'error_kind':'source_binding'})
                    self.proposals.append(p);continue
                seen.add(p['native_id'])
                p['overlap']=bounded_claim(p['overlap'])
                p['proposed_increment']=bounded_claim(p['proposed_increment'])
                for key in ('prediction','competing_prediction','refutation'):
                    p['experiment'][key]=directional_text(p['experiment'][key])
                p=compile_mapping(native,p)
                if recovered_mapping:=recover_extra_slots(native,p):
                    compilation=p['mapping_compilation']
                    discarded={key:{identifier:p[key][identifier] for identifier in compilation[unknown]}
                               for key,unknown in (('entity_choices','unknown_entities'),('relation_choices','unknown_relations'))}
                    record={'kind':'extra_mapping_slots','outcome':'repaired','draft_id':p['draft_id'],
                            'native_id':native['native_id'],'discarded':discarded,'before_sha256':digest(p),
                            'after_sha256':digest(recovered_mapping),
                            'errors':['已隔离不在当前原生图中的槽位。保留项需独立通过映射与引文核对。']}
                    self.repairs.append(record)
                    self.checkpoint('repair_recorded',record)
                    p=recovered_mapping
                self.proposals.append(p)
                judgment=review(p,self.public_sources(),None,native,self.target)
                if judgment['accepted']:valid.append(p)
                else:
                    error_kind=judgment.get('error_kind','evidence_or_structure')
                    native['exploration_status']={'mapping_format':'format_failed','semantic_type':'semantic_mismatch',
                        'mapping_incomplete':'mapping_incomplete'}.get(error_kind,'traceability_failed')
                    self.rejected.append({'draft_id':p['draft_id'],'title':p['title'],'reasons':judgment['errors'],'proposal':p,
                                          'error_kind':error_kind})
            for native in batch:
                if native['native_id'] not in seen:
                    native['exploration_status']='format_failed' if recovered else 'not_proposed'
                    native['exploration_reason']=data['zero_candidate_reason'] or ('本方向未恢复合格格式。' if recovered else '本批模型未给出迁移，不据此判定无法类比。')
            self.gather_prior_work(valid)
            challenges=[]
            if valid and self.remaining_calls()>0:
                try:
                    out=self.generated('challenge_and_overlap',Challenges,functions.CHALLENGE_PROMPT,
                        {'brief':self.frozen['brief'],'proposals':valid,'sources':self.context_sources(batch,valid),
                         'prior_art_sources':{p['draft_id']:self.prior_source_ids(p) for p in valid},
                         'observables':self.frozen['frame'].get('observables',[]),
                         'search_log':self.public_search_log()},6900)
                    challenges=out['candidates']
                    for item in challenges:
                        item['overlap_assessment']=bounded_claim(item['overlap_assessment'])
                        for prediction in item['predictions']:
                            prediction['rationale']=directional_text(prediction['rationale'])
                    self.challenges.extend(challenges)
                except ModelOutputError as exc:
                    if authority_error(exc):raise
                    self.gaps.append('一批反向质疑未通过输出检查，保留已编译映射及补证状态。')
                if {c['draft_id'] for c in challenges}!={p['draft_id'] for p in valid}:self.gaps.append('批判轮没有准确覆盖本批候选；保留缺口，不当作独立评议。')
            for p in valid:
                native=next(n for n in batch if n['native_id']==p['native_id']);c=next((c for c in challenges if c['draft_id']==p['draft_id']),None)
                j=review(p,self.public_sources(),c,native,self.target)
                native['exploration_status']=j.get('exploration_status','needs_more_evidence') if j['accepted'] else 'traceability_failed'
            self.batches.append({'kind':'mapping','round':round_number,'native_ids':sorted(ids),'draft_ids':[p['draft_id'] for p in valid]})
            if recovered:self.batches[-1]['outcome']='format_recovered'
            self.checkpoint('mapping_batch_recorded',self.batches[-1]);self.checkpoint('mechanism_pool_updated',self.pool_snapshot())

    def restore_continuation(self):
        context=self.frozen.get('continuation')
        if not context:return False
        result=deepcopy(context['result'])
        if digest(result)!=context['parent_result_hash']:raise ValueError('续跑来源快照指纹异常')
        if result.get('discovery_version')!=DISCOVERY_VERSION:raise ValueError('不相容的续跑版本')
        self.agenda=result['agenda'];self.target=result['target_profile'];self.catalog=result['field_catalog']
        self.catalog_receipt=result.get('field_catalog_receipt')
        self.calls=result['model_calls'];self.logs=result['search_log'];self.natives=result['native_mechanisms']
        self.references=result['reference_mechanisms'];self.native_rejected=result['native_rejected']
        self.proposals=result['proposals'];self.challenges=result['challenges'];self.rejected=result['rejected']
        self.repairs=result['repairs'];self.batches=result['batches'];self.exploration=result['exploration']
        self.recall=deepcopy(result.get('recall',self.recall))
        self.prior_routes=deepcopy(result.get('prior_routes',{}))
        for source in result['sources']:
            source={k:v for k,v in source.items() if k not in ('sha256','routes')}
            source['_key']=public_source_key(source);self.sources.append(source)
        self.extracted={sid for b in self.batches if b['kind']=='extraction' for sid in b['source_ids']}
        self.tried={nid for b in self.batches if b['kind']=='mapping' for nid in b['native_ids']}
        self.draft_seq=max((int(p['draft_id'][1:]) for p in self.proposals if p['draft_id'].startswith('P') and p['draft_id'][1:].isdigit()),default=0)
        if self.recall['library']:
            cards=self.store.frozen_mechanism_cards(self.project,self.frozen.get('verified_mechanisms',{}))
            receipts={row['id']:row for row in self.recall['library']['records']}
            self.remember_library_origins(cards,receipts,{card['id']:self.store.public_mechanism_basis(card) for card in cards})
        self.checkpoint('continued_from_snapshot',{'parent_id':context['parent_id'],'parent_result_hash':context['parent_result_hash'],
            'inherited_calls':len(self.calls),'inherited_queries':len(self.logs),'remaining_model_calls':self.remaining_calls()})
        self.checkpoint('mechanism_pool_updated',self.pool_snapshot());return True

    def run(self):
        if not self.store.claim_discovery(self.project,self.run_id):return
        self.frozen=self.store.discovery(self.project,self.run_id)['input'];self.config=self.frozen['config']
        try:
            if self.frozen['policy_hash']!=POLICY_HASH:raise ValueError('判断规则已变更，请以新版本重新发起')
            if self.frozen.get('rule_code_hash') and self.frozen['rule_code_hash']!=digest(rule_code()):raise ValueError('判断实现已变更，需要以新版本重新发起')
            if not self.restore_continuation():
                self.checkpoint('discipline_catalog')
                options={'backoff':self.literature_backoff} if 'backoff' in signature(self.taxonomy).parameters else {}
                loaded=self.taxonomy(**options)
                if isinstance(loaded,tuple):
                    self.catalog,self.catalog_receipt=loaded
                else:
                    self.catalog=loaded
                self.checkpoint('discipline_catalog_recorded',{'fields':self.catalog,**(self.catalog_receipt or {})})
                self.agenda=self.generated('abstract_and_route',Agenda,functions.AGENDA_PROMPT,
                    {'brief':self.frozen['brief'],'confirmed_frame':frame_for_model(self.frozen['frame']),'field_catalog':self.catalog},3400)
                field=next(f for f in self.catalog if f['field_id']==self.agenda['target_field_id'])
                self.target={'field_id':field['field_id'],'field':{'id':'https://openalex.org/fields/'+str(field['field_id']),'display_name':field['name']},
                    'domain':field['domain'],'system_kind':self.agenda['target_system_kind'],'label':self.frozen['frame']['domain'],
                    'assignment':'model-selected catalog field; researcher confirmation of framing remains necessary'}
            queries=sorted(self.agenda['queries'],key=lambda q:0 if q['route'] in ('baseline','challenge') else 1);stop='exploration_round_budget_reached'
            for round_number in range(len(self.exploration)+1,self.config['exploration_rounds']+1):
                before=len(self.sources);native_before=len(self.natives)
                for q in queries:
                    if len(self.logs)<self.config['query_budget']-1:self.gather(q)
                if not self.recall['library'] and round_number==1:self.reuse_mechanisms(round_number)
                self.extract_batches(round_number);self.map_batches(round_number)
                needs=[n for n in self.natives if n.get('exploration_status')!='ready_for_comparison']
                self.exploration.append({'round':round_number,'new_sources':len(self.sources)-before,'new_mechanisms':len(self.natives)-native_before,
                    'needs_further_exploration':len(needs),'reason':'映射缺口、证据不足或尚未评估；继续探索不等于否定已有草案。'})
                self.checkpoint('exploration_round_recorded',self.exploration[-1])
                if self.natives and not needs:stop='comparison_set_ready';break
                if len(self.tried)>=self.config['candidate_budget']:stop='mapping_budget_reached';break
                if len(self.natives)>=self.config['native_budget']:stop='mechanism_pool_budget_reached';break
                if len(self.logs)>=self.config['query_budget']-1:stop='query_budget_reached';break
                if len(self.sources)>=self.config['source_budget']:stop='source_budget_reached';break
                if round_number==self.config['exploration_rounds']:break
                if self.remaining_calls()<4:stop='model_call_budget_reached';break
                expansion=self.generated('plan_expansion',ExpansionPlan,functions.EXPANSION_PROMPT,
                    {'brief':self.frozen['brief'],'agenda':self.agenda,'field_catalog':self.catalog,'search_log':self.public_search_log(),
                     'mechanism_pool':[{'native_id':n['native_id'],'title':n['title'],'field':n['qualification'].get('source_field'),'status':n.get('exploration_status')} for n in self.natives+self.references],
                     'mapping_failures':[{'title':r['title'],'reasons':r['reasons']} for r in self.rejected],
                    'evidence_gaps':[{'draft_id':c['draft_id'],'assessment':c['evidence_assessment'],'gaps':c['evidence_gaps']} for c in self.challenges],
                    'type_questions':self.type_questions()},2600)
                self.exploration[-1]['expansion_reason']=expansion['reason'];self.checkpoint('expansion_planned',expansion)
                queries=[q for q in expansion['queries'] if not any(l['query'].casefold()==q['query'].casefold() for l in self.logs)]
                if not queries:stop='no_new_search_plan';break
            return self.finish(stop)
        except DiscoveryCancelled:return
        except BudgetReached as exc:return self.finish(str(exc))
        except Exception as exc:
            if self.natives and isinstance(exc,(ModelOutputError,httpx.HTTPError)):
                self.gaps.append('后续调用未完成，机制池及已有草案已保留；技术失败不是科学反证。');return self.finish('external_or_contract_failure')
            if isinstance(exc,httpx.RequestError):
                offline=self.local_search_snapshot(self.frozen['brief']['question'])
                self.logs.append({'route':'baseline','domain':'local_materials','query':self.frozen['brief']['question'],
                    'attempts':[],'new_sources':0,'returned_count':0,'local_fallback':offline})
                self.checkpoint('local_materials_retrieved',offline)
                self.gaps.append('外部检索或模型不可达。本轮保留授权本机材料的定位，等待恢复后继续查找外学科来源。')
                return self.finish('local_materials_only')
            message=str(exc) if isinstance(exc,ModelOutputError) else ('外部检索或模型服务不可用；未自动重复付费调用。' if isinstance(exc,httpx.HTTPError) else '主动发现未完成契约检查；中间步骤与调用用量已保留。')
            self.store.fail_discovery(self.project,self.run_id,message)

    def type_questions(self):
        index={native['native_id']:native for native in self.natives}
        rejected={draft['draft_id'] for draft in self.rejected}
        questions=[]
        for proposal in self.proposals:
            if proposal['draft_id'] in rejected or not proposal.get('mapping_compilation'):continue
            pending=type_check(proposal,index[proposal['native_id']])['pending']
            if pending:questions.append({'draft_id':proposal['draft_id'],'questions':pending[:3]})
        return questions

    def finish(self,stop_reason):
        self.checkpoint('judgment_review');sources=self.public_sources();index={s['id']:s for s in sources};accepted=[];rejected_ids={p['draft_id'] for p in self.rejected}
        for p in self.proposals:
            if p['draft_id'] in rejected_ids:continue
            challenge=next((c for c in self.challenges if c['draft_id']==p['draft_id']),None);native=next((n for n in self.natives if n['native_id']==p['native_id']),None)
            judgment=review(p,sources,challenge,native,self.target)
            if not judgment.get('accepted'):
                self.rejected.append({'draft_id':p['draft_id'],'title':p['title'],'reasons':judgment.get('errors',[]),'proposal':p,'error_kind':judgment.get('error_kind','evidence_or_structure')});continue
            origin=next(e for e in p['evidence'] if e['role']=='origin');source=index[origin['source_id']]
            sl={e['entity_id']:e['label'] for e in native['entities']};tl={e['entity_id']:e['label'] for e in p['target_entities']}
            prior_work=self.prior_work_for(p,challenge,sources)
            claims=(challenge or {}).get('predictions',[])
            supporting={sid:index[sid] for sid in ({a['source_id'] for a in p['evidence']} | set(p['prior_work_ids']) |
                {row['source_id'] for row in prior_work['matrix'] if row.get('anchor')}) if sid in index}
            study=evaluate_predictions(p,claims,self.frozen['frame'],[valid_public_anchor(c['anchor'],supporting) for c in claims])
            accepted.append({'origin':'active_discovery','discovery_id':self.run_id,'draft_id':p['draft_id'],
                'mechanism':{'id':self.run_id+':'+p['draft_id'],'title':native['title'],'domain':judgment['cross_domain']['source_field']['display_name'],
                    'equation':'原生机制 → 目标迁移','summary':native['mechanism'],'conditions':p['conditions'],'failures':p['failures'],'url':source['url'],'source_title':source['title'],'locator':source['retrieval_scope']},
                'mapping':[{'role':m['source_entity_id'],'source_name':sl[m['source_entity_id']],'target_name':tl[m['target_entity_id']],
                            'source_unit':'结构角色','target_unit':'结构角色',**m} for m in p['mapping']],
                'source_relation':judgment['cross_domain']['classification'],'proposal':p,'judgment':judgment,'challenge':challenge,
                'native_mechanism':native,'target_profile':self.target,'priority':judgment['priority'],'priority_scope':self.frozen['policy']['priority_basis'],
                'prior_work':prior_work,'study':study,
                'gates':{'formal_status':'unknown','judgment_status':'needs_evidence','results':{},'gaps':judgment['gaps'],'auto_execute':False,'domain_review':'not_run'},
                'increment':{'status':'unknown','statement':p['overlap']+' '+p['proposed_increment']},'recommended_prediction':p['experiment']['prediction'],
                'recommended_refutation':p['experiment']['refutation'],'validation_adapter':'not_connected','policy_hash':POLICY_HASH})
        accepted.sort(key=lambda c:c['priority'],reverse=True);fields={c['judgment']['cross_domain']['source_field']['id'] for c in accepted}
        native_fields={n['qualification']['source_field']['id'] for n in self.natives}
        coverage={'source_fields':len(fields),'native_source_fields':len(native_fields),'minimum_fields':2,'status':'met' if len(fields)>=2 else 'partial','scope':'候选学科覆盖；不证明科学等价、原创性或迁移有效'}
        if len(fields)<2:self.gaps.append('未达到两个外学科的闭合映射覆盖；机制池与缺口保留，不以相邻方法补齐。')
        if not self.sources:self.gaps.append('公开检索未取得资料，不生成无来源候选。')
        source_index = {native['native_id']:native for native in self.natives}
        compiled = [p for p in self.proposals if p.get('mapping_compilation') and p['native_id'] in source_index]
        closed = [p for p in compiled if closure(p,source_index[p['native_id']])['accepted']]
        types=[c['judgment'].get('semantic_types',{}).get('status') for c in accepted]
        comparison={'compiled_drafts':len(compiled),'id_closed_drafts':len(closed),
                    'all_slots_mapped':sum(not (p['unmapped_entities'] or p['unmapped_relations']) for p in closed),
                    'role_type_compatible':types.count('compatible'),'role_type_unresolved':types.count('unresolved'),
                    'role_type_bridge_proposed':types.count('bridge_proposed'),'role_type_bridge_required':types.count('bridge_required'),
                    'role_type_rejected':sum(r.get('error_kind')=='semantic_type' for r in self.rejected)}
        works=[[sources[i]['id'] for i in group] for group in literature_groups(sources)]
        result={'agenda':self.agenda,'sources':sources,'literature_groups':works,'search_log':self.logs,'proposals':self.proposals,'discovery_version':DISCOVERY_VERSION,
            'mapping_comparison':comparison,'recall':self.recall,'prior_routes':self.prior_routes,
            'continuation':{k:v for k,v in self.frozen.get('continuation',{}).items() if k!='result'},
            'target_profile':self.target,'field_catalog':self.catalog,**self.pool_snapshot(),'coverage':coverage,'batches':self.batches,'repairs':self.repairs,
            'exploration':self.exploration,'stop_reason':stop_reason,'budget':self.config,'judgments':[{'draft_id':c['draft_id'],**c['judgment']} for c in accepted],
            'challenges':self.challenges,'rejected':self.rejected,'gaps':list(dict.fromkeys(self.gaps)),'model_calls':self.calls,
            'counts':{'queries':len(self.logs),'sources':len(sources),'mechanisms':len(self.natives),'candidates':len(accepted),'model_calls':len(self.calls),
                      'references':len(self.references),'repairs':len(self.repairs),'mapping_attempts':len(self.tried)},
            'scientific_review':'not_run','experiment_status':'proposed_not_executed','auto_execute':False,'policy_hash':POLICY_HASH,'policy':self.frozen['policy']}
        if self.catalog_receipt:
            result['field_catalog_receipt']=self.catalog_receipt
        return self.store.finish_discovery(self.project,self.run_id,result,accepted)
