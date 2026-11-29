"""Asset layer: frozen inputs, durable attempts, immutable migration packages.

This repository never declares a mechanism valid. Scientific and execution
states are produced by the judgment policy, not SQL completion states.
"""
import json
import time
import uuid
from pathlib import Path
from app.serialization import canonical,digest
from app.crossover.judgment import POLICY,POLICY_HASH
from app.evidence import candidate_source_ids, public_source_key
from app.crossover.decision_memory import (
    FAILURE_SIGNATURE_VERSION, find_related_failures, mapping_signature, related_failure_profile,
    structural_scope_signature, with_failure_origin,
)
from app.crossover.boundaries import evaluate_transfer
from app.frame_structure import mapping_frame_bindings
from app.embeddings import semantic_scores
from app.crossover.selection import rank_for_comparison, score_candidate
from app import VERSION


class DiscoveryCancelled(Exception):pass


def rule_code():
    root=Path(__file__).resolve().parents[2]
    return {name:(root/name).read_text(encoding='utf-8') for name in (
        'app/__init__.py','app/serialization.py','app/crossover/__init__.py','app/crossover/judgment.py',
        'app/crossover/discipline.py','app/crossover/graph.py','app/crossover/mapping.py','app/crossover/public_requirements.py')}


def candidate_discovery_snapshot(run, candidate):
    """Keep the selected judgment and its evidence, with round-level provenance."""
    original=run['result']
    proposal=candidate['proposal']
    native=candidate.get('native_mechanism')
    challenge=candidate.get('challenge')
    source_ids=candidate_source_ids(candidate)
    contrasts=((candidate.get('study') or {}).get('plan') or {}).get('prior_contrasts',[])
    source_ids.update(row['prior_source_id'] for row in contrasts)
    source_ids.update(identifier for row in contrasts if (
        identifier:=(row['evidence'].get('publication_identity') or {}).get('edition_source_id')
    ))
    sources=[source for source in original['sources'] if source['id'] in source_ids]
    result={key:original[key] for key in (
        'agenda','discovery_version','target_profile','field_catalog','field_catalog_receipt','search_log','model_calls',
        'stop_reason','budget','scientific_review','experiment_status','policy_hash'
    ) if key in original}
    result['round_counts']=original['counts']
    slot_repairs=[row for row in original.get('repairs',[]) if row.get('kind')=='extra_mapping_slots'
                  and row.get('draft_id')==proposal.get('draft_id')]
    if slot_repairs:
        original_proposal=next(row for row in original['proposals'] if row['draft_id']==proposal['draft_id'])
        result['repairs']=[{**row,'proposal_at_recovery':original_proposal} if proposal!=original_proposal else row
                           for row in slot_repairs]
    result['search_log']=[{key:value for key,value in entry.items() if key!='local_fallback'}
                          for entry in result.get('search_log',[])]
    result['counts']={'candidates':1,'sources':len(sources),'mechanisms':int(bool(native))}
    result.update(sources=sources,proposals=[proposal],judgments=[candidate['judgment']],
        challenges=[challenge] if challenge else [],native_mechanisms=[native] if native else [],
        reference_mechanisms=[],rejected=[],published_candidate_ids=[candidate['id']])
    frozen={**run['input']}
    frozen.pop('rejected_mappings', None)
    frozen.pop('verified_mechanisms', None)
    if 'continuation' in frozen:
        frozen['continuation']={key:value for key,value in frozen['continuation'].items() if key!='result'}
    return {**run,'input':frozen,'result':result,'sha256':digest(result),'original_result_sha256':run['sha256']}


class DiscoveryAssets:
    def init_discoveries(self):
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS research_discoveries(
            id TEXT PRIMARY KEY,project TEXT,frame TEXT,idem TEXT,input_hash TEXT,
            input TEXT,state TEXT,stage TEXT,result TEXT,sha256 TEXT,error TEXT,
            created REAL,updated REAL,UNIQUE(project,idem));
        CREATE TABLE IF NOT EXISTS research_discovery_steps(
            run TEXT,seq INTEGER,stage TEXT,payload TEXT,sha256 TEXT,created REAL,PRIMARY KEY(run,seq));
        ''');self.db.commit()

    def discovery(self,project,run_id):
        self.project(project)
        row=self.db.execute('SELECT * FROM research_discoveries WHERE project=? AND id=?',(project,run_id)).fetchone()
        if not row:raise KeyError('主动发现任务不存在或不可访问')
        result=json.loads(row['result']) if row['result'] else None
        if result is not None and digest(result)!=row['sha256']:raise ValueError('主动发现结果指纹异常')
        progress=self.db.execute("SELECT payload FROM research_discovery_steps WHERE run=? AND stage='mechanism_pool_updated' ORDER BY seq DESC LIMIT 1",(run_id,)).fetchone()
        return {'id':row['id'],'frame_id':row['frame'],'state':row['state'],'stage':row['stage'],
                'progress':json.loads(progress['payload']) if progress and result is None else None,
                'input':json.loads(row['input']),'input_hash':row['input_hash'],'result':result,
                'sha256':row['sha256'],'error':row['error'],'created':row['created'],'updated':row['updated'],
                'checkpoints':[dict(r) for r in self.db.execute('SELECT seq,stage,sha256,created FROM research_discovery_steps WHERE run=? ORDER BY seq',(run_id,))]}

    def discoveries(self,project):
        return [self.discovery(project,r[0]) for r in self.db.execute(
            'SELECT id FROM research_discoveries WHERE project=? ORDER BY created DESC LIMIT 8',(project,))]

    def discovery_history(self,project):
        self.project(project)
        rows=self.db.execute(
            '''SELECT d.id,d.frame AS frame_id,d.state,d.created,f.seq AS frame_version,
                      json_extract(d.input,'$.revisit_branch.task_id') AS revisit_task_id
               FROM research_discoveries d
               JOIN research_frames f ON f.id=d.frame AND f.project=d.project
               WHERE d.project=? ORDER BY d.created DESC''',(project,))
        return [dict(row) for row in rows]

    def start_discovery(self,project,config,key, *, model_connection=None,revisit_task_id=None):
        brief=self.project(project);frame=self.frame(project)
        if not config['consent_to_external_discovery']:raise ValueError('请先同意外部模型与公开索引检索；上传材料不会外发')
        if not frame['confirmed']:raise ValueError('请先确认问题结构')
        if not key or len(key)>200:raise ValueError('主动发现请求需要有效幂等键')
        version=self.db.execute('SELECT id,seq FROM research_briefs WHERE project=? ORDER BY seq DESC LIMIT 1',(project,)).fetchone()
        # Repeat requests bind only to the explicit current question/frame and
        # budget, not to mutable later decisions or wall-clock time.
        identity={'brief_ref':version['id'],'frame_ref':frame['id'],'config':config,'policy_hash':POLICY_HASH}
        continuation=None
        parent_branch=None
        if config.get('continue_from'):
            parent=self.discovery(project,config['continue_from'])
            if parent['state']!='completed' or not parent['result'] or parent['result'].get('stop_reason')!='external_or_contract_failure':
                raise ValueError('只能显式续跑保留了结果的技术中断轮次')
            if parent['frame_id']!=frame['id'] or parent['input']['policy_hash']!=POLICY_HASH:
                raise ValueError('问题版本或判断规则已变，不能复用旧轮次续跑')
            expected={'recommendation_budget':3,**{k:v for k,v in parent['input']['config'].items() if k!='continue_from'}}
            if expected!={'recommendation_budget':3,**{k:v for k,v in config.items() if k!='continue_from'}}:
                raise ValueError('续跑沿用原预算，不能通过续跑重新分配调用或检索额度')
            if len(parent['result']['model_calls'])>=config['model_call_budget']:raise ValueError('原轮次模型预算已用尽')
            continuation={'parent_id':parent['id'],'parent_result_hash':parent['sha256'],'result':parent['result'],
                          'scope':'reuse frozen generated pool; inherited calls count against the same original budget'}
            identity['parent_result_hash']=parent['sha256']
            parent_branch=parent['input'].get('revisit_branch')
            linked_task=(parent_branch or {}).get('task_id')
            if revisit_task_id and revisit_task_id!=linked_task:
                raise ValueError('续跑只能使用原轮次登记的复核分支')
            revisit_task_id=linked_task
        with self.lab.tx():
            branch=self.discovery_branch(project,revisit_task_id,frame) if revisit_task_id else None
            if branch:
                if continuation and branch!=parent_branch:
                    raise ValueError('复核分支依据已变更，请发起新一轮探索')
                identity['revisit_branch_sha256']=branch['sha256']
            input_hash=digest(identity)
            old=self.db.execute('SELECT id,input_hash FROM research_discoveries WHERE project=? AND idem=?',(project,key)).fetchone()
            if old:
                if old['input_hash']!=input_hash:raise ValueError('幂等键与另一问题版本或预算冲突')
                return self.discovery(project,old['id'])
            if self.db.execute("SELECT 1 FROM research_discoveries WHERE project=? AND state IN ('queued','running')",(project,)).fetchone():
                raise ValueError('当前课题已有主动发现任务，请等待完成或取消')
            if continuation:
                excluded=self.excluded_evidence(project)
                if any(public_source_key(source) in excluded for source in continuation['result']['sources']):
                    raise ValueError('原轮次有已排除证据，请发起新一轮探索')
                siblings=self.db.execute('SELECT input FROM research_discoveries WHERE project=?',(project,)).fetchall()
                if any(json.loads(r['input']).get('continuation',{}).get('parent_id')==continuation['parent_id'] for r in siblings):
                    raise ValueError('该快照已有续跑任务，请沿用该任务，不能分叉复用同一预算')
            prior=[{'decision':r['decision'],'reason':r['reason'],'title':json.loads(r['payload'])['mechanism']['title']}
                   for r in self.db.execute("SELECT payload,decision,reason FROM research_candidates WHERE project=? AND decision!='undecided' ORDER BY created DESC LIMIT 12",(project,))]
            frozen={'brief':{k:brief[k] for k in ('title','question','goal','baseline','constraints')},
                    'brief_ref':version['id'],'brief_version':version['seq'],'frame':frame,
                    'config':config,'policy':POLICY,'policy_hash':POLICY_HASH,'prior_decisions':prior,
                    'excluded_evidence':self.excluded_evidence(project),
                    'rejected_mappings':self.rejected_mappings(project,frame['id']),
                    'failure_signature_version':FAILURE_SIGNATURE_VERSION,
                    'verified_mechanisms':self.verified_mechanism_refs(project),
                    'ranking':self.ranking_versions(project)[0],
                    'external_scope':'question, confirmed structure, prior migration decisions and public scholarly metadata/abstracts; no uploaded materials'}
            if continuation:frozen['continuation']=continuation
            if branch:frozen['revisit_branch']=branch
            if model_connection:frozen['model_connection']=model_connection
            frozen['rule_code']=rule_code();frozen['rule_code_hash']=digest(frozen['rule_code'])
            run_id=uuid.uuid4().hex;now=time.time()
            self.db.execute('INSERT INTO research_discoveries VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)',
                (run_id,project,frame['id'],key,input_hash,canonical(frozen),'queued','queued',None,None,'',now,now))
            event={'discovery_id':run_id,'input_hash':input_hash,'policy_hash':POLICY_HASH,'budget':config}
            if branch:event['revisit_task_id']=branch['task_id']
            self.event(project,'discovery.queued',event)
        return self.discovery(project,run_id)

    def claim_discovery(self,project,run_id):
        with self.lab.tx():
            run=self.discovery(project,run_id)
            if run['state']!='queued':return False
            if error:=self._discovery_branch_error(project,run['input']):
                self.db.execute("UPDATE research_discoveries SET state='failed',stage='failed',error=?,updated=? WHERE project=? AND id=?",
                                (error,time.time(),project,run_id))
                self.event(project,'discovery.failed',{'discovery_id':run_id,'error':error,'scientific_conclusion':'none'})
                return False
            changed=self.db.execute("UPDATE research_discoveries SET state='running',stage='agenda',updated=? WHERE id=? AND project=? AND state='queued'",(time.time(),run_id,project)).rowcount
        return bool(changed)

    def _discovery_branch_error(self,project,frozen):
        branch=frozen.get('revisit_branch')
        if not branch:return ''
        try:
            if self.discovery_branch(project,branch['task_id'],frozen['frame'])==branch:
                return ''
        except (KeyError,ValueError) as exc:
            return exc.args[0]
        return '复核分支依据已变更，请发起新一轮探索'

    def rejected_mappings(self,project,frame_id):
        frame=self.frame(project,frame_id)
        records={}
        for row in self.db.execute("""
            SELECT * FROM research_candidates WHERE project=? AND frame=? AND decision='reject'
            ORDER BY created
        """,(project,frame_id)):
            candidate=self._candidate_record(row)
            key=mapping_signature(candidate,frame)
            if key:
                records[key]={'candidate_id':candidate['id'],'reason':candidate['decision_reason'],
                              'revisit_when':candidate['revisit_when']}
        return records

    def discovery_progress(self,project,run_id,stage,detail=None):
        if self.discovery(project,run_id)['state']!='running':raise DiscoveryCancelled()
        with self.lab.tx():
            changed=self.db.execute("UPDATE research_discoveries SET stage=?,updated=? WHERE id=? AND project=? AND state='running'",(stage,time.time(),run_id,project)).rowcount
            if not changed:raise DiscoveryCancelled()
            seq=self.db.execute('SELECT COALESCE(MAX(seq),0)+1 FROM research_discovery_steps WHERE run=?',(run_id,)).fetchone()[0]
            self.db.execute('INSERT INTO research_discovery_steps VALUES (?,?,?,?,?,?)',
                (run_id,seq,stage,canonical(detail or {}),digest(detail or {}),time.time()))
            self.event(project,'discovery.progress',{'discovery_id':run_id,'stage':stage,**(detail or {})})

    def cancel_discovery(self,project,run_id):
        self.discovery(project,run_id)
        with self.lab.tx():
            changed=self.db.execute("UPDATE research_discoveries SET state='cancelled',stage='cancelled',updated=? WHERE id=? AND project=? AND state IN ('queued','running')",(time.time(),run_id,project)).rowcount
            if changed:self.event(project,'discovery.cancelled',{'discovery_id':run_id,'scope':'stop between external calls; in-flight call may be billable'})
        return self.discovery(project,run_id)

    def finish_discovery(self,project,run_id,result,candidates):
        frozen=self.discovery(project,run_id)['input']
        source_index={item['id']:item for item in result['sources']}
        candidates=[with_failure_origin(item,source_index.get((item.get('native_mechanism') or {}).get('source_id')))
                    for item in candidates]
        related=self.semantic_failure_history(project) if candidates else []
        similar=find_related_failures({item['draft_id']:related_failure_profile(item,frozen['frame'],source_index)
                                       for item in candidates},related,semantic_scores) if related else {}
        with self.lab.tx():
            current=self.discovery(project,run_id)
            if current['state']!='running':raise DiscoveryCancelled()
            branch_error=self._discovery_branch_error(project,frozen)
            stale=self.frame(project)['id']!=frozen['frame']['id'] or bool(branch_error)
            exclusions={**frozen.get('excluded_evidence', {}), **self.excluded_evidence(project)}
            frozen_rejections=frozen.get('rejected_mappings',{}) if (
                frozen.get('failure_signature_version')==FAILURE_SIGNATURE_VERSION
            ) else {}
            rejected_mappings={**frozen_rejections,**self.rejected_mappings(project,frozen['frame']['id']),
                               **self.negative_signatures(project,frozen['frame'])}
            related_failures=self.possible_negative_scopes(project,frozen['frame'])
            blocked_sources={source['id']: exclusions[public_source_key(source)]
                             for source in result['sources'] if public_source_key(source) in exclusions}
            current_mechanisms=self.verified_mechanism_refs(project) if frozen.get('verified_mechanisms') else {}
            blocked_drafts={}
            for candidate in candidates:
                blocked=sorted(candidate_source_ids(candidate) & blocked_sources.keys())
                if blocked:
                    blocked_drafts[candidate['draft_id']]={
                        'draft_id':candidate['draft_id'],'title':candidate['proposal']['title'],
                        'error_kind':'source_excluded','reasons':['候选引用了已排除证据：'+', '.join(blocked)],
                        'evidence_reviews':{sid: blocked_sources[sid] for sid in blocked},
                    }
                elif (ref:=(candidate.get('native_mechanism') or {}).get('registry_ref')) and (
                    current_mechanisms.get(ref['id'])!={key:ref[key] for key in ('version','sha256')}
                ):
                    blocked_drafts[candidate['draft_id']]={
                        'draft_id':candidate['draft_id'],'title':candidate['proposal']['title'],
                        'error_kind':'mechanism_changed','reasons':['引用的机制卡已修订、撤回或失去访问权限'],
                        'mechanism_ref':ref,
                    }
                elif prior := rejected_mappings.get(mapping_signature(candidate,frozen['frame'])):
                    blocked_drafts[candidate['draft_id']]={
                        'draft_id':candidate['draft_id'],'title':candidate['proposal']['title'],
                        'error_kind':'previously_rejected','reasons':['同一结构与条件下已记录负例或否决',prior['reason']],
                        'prior_decision':prior,
                    }
            if blocked_drafts:
                candidates=[candidate for candidate in candidates if candidate['draft_id'] not in blocked_drafts]
                remaining_natives={(c.get('native_mechanism') or {}).get('native_id') for c in candidates}
                blocked_natives={p.get('native_id'):blocked_drafts[p['draft_id']] for p in result['proposals']
                                 if p['draft_id'] in blocked_drafts and p.get('native_id') not in remaining_natives}
                native_mechanisms=[{**native,'exploration_status':notice['error_kind'],'exploration_reason':notice['reasons'][0]}
                    if (notice:=blocked_natives.get(native.get('native_id'))) else native
                    for native in result.get('native_mechanisms', [])]
                result={**result, 'judgments':[item for item in result['judgments'] if item['draft_id'] not in blocked_drafts],
                        'native_mechanisms':native_mechanisms,
                        'counts':{**result['counts'],'candidates':len(candidates)},
                        'rejected':[*result['rejected'],*blocked_drafts.values()]}
                if result.get('stop_reason') == 'comparison_set_ready':
                    result['stop_reason']='evidence_or_decision_changed'
                if result.get('coverage'):
                    fields={candidate['judgment']['cross_domain']['source_field']['id'] for candidate in candidates}
                    coverage=result['coverage']
                    result['coverage']={**coverage,'source_fields':len(fields),
                        'status':'met' if len(fields)>=coverage['minimum_fields'] else 'partial'}
            published=[]
            if not stale:
                for candidate in candidates:
                    if possible:=related_failures.get(structural_scope_signature(candidate)) or similar.get(candidate['draft_id']):
                        candidate['possible_negative_repeat']=possible
                    cid=uuid.uuid4().hex;published.append(cid)
                    self.db.execute('INSERT INTO research_candidates VALUES (?,?,?,?,?,?,?)',
                        (cid,project,frozen['frame']['id'],canonical(candidate),'undecided','',time.time()))
            weights=frozen.get('ranking') or self.ranking_versions(project)[-1]
            condition_profile=self.condition_profile(project,frozen['frame']['id']) if published else None
            condition_exclusions=self.condition_exclusions(project,condition_profile)
            scores=[]
            for cid,candidate in zip(published,candidates):
                native=candidate.get('native_mechanism')
                transfer=evaluate_transfer(native,candidate['proposal'],candidate['judgment'],
                    native.get('recall_preconditions',[]),{},[],None,
                    frame_binding=mapping_frame_bindings(candidate['proposal'],frozen['frame']),
                    condition_profile=condition_profile,condition_exclusions=condition_exclusions
                    ) if native and candidate['proposal'].get('mapping_compilation') else None
                scores.append({'id':cid,'assessment':score_candidate({**candidate,'transfer_assessment':transfer},weights)})
            ordered=rank_for_comparison(scores)
            linked=self.linked_failure_reviews(project,candidates,frame=frozen['frame']) if published else {}
            comparable={cid for cid,c in zip(published,candidates) if c['judgment'].get('exploration_status')=='ready_for_comparison'
                        and ('study' not in c or c['study']['state']=='ready_for_comparison')
                        and (c.get('possible_negative_repeat') or {}).get('finding_kind') not in ('manual','run','trial')
                        and c['draft_id'] not in linked}
            ready=[entry['id'] for entry in ordered if entry['id'] in comparable and entry['assessment']['gate']!='blocked']
            recommendation_budget=frozen['config'].get('recommendation_budget',3)
            snapshot={**result,'published_candidate_ids':published,'stale':stale,'comparison_snapshot':ordered,
                      'recommendations':{'limit':recommendation_budget,'candidate_ids':ready[:recommendation_budget]}}
            if linked:
                snapshot['linked_failure_reviews']={cid:linked[c['draft_id']] for cid,c in zip(published,candidates)
                                                     if c['draft_id'] in linked}
            if condition_profile:
                snapshot['comparison_condition_profile']={name:condition_profile[name] for name in (
                    'frame_id','version','sha256')}
            state='stale' if stale else 'completed'
            self.db.execute('UPDATE research_discoveries SET state=?,stage=?,result=?,sha256=?,updated=?,error=? WHERE id=?',
                (state,state,canonical(snapshot),digest(snapshot),time.time(),branch_error,run_id))
            self.event(project,'discovery.completed',{'discovery_id':run_id,'candidate_count':len(published),
                'rejected_count':len(result.get('rejected',[])),'state':state,'scientific_review':'not_run','auto_execute':False})
        return self.discovery(project,run_id)

    def fail_discovery(self,project,run_id,message):
        with self.lab.tx():
            changed=self.db.execute("UPDATE research_discoveries SET state='failed',stage='failed',error=?,updated=? WHERE id=? AND project=? AND state='running'",(message,time.time(),run_id,project)).rowcount
            if changed:self.event(project,'discovery.failed',{'discovery_id':run_id,'error':message,'scientific_conclusion':'none'})

    def recover_discoveries(self):
        # Never automatically replay a potentially billable interrupted call.
        with self.lab.tx():
            interrupted={r[0] for r in self.db.execute("SELECT id FROM research_discoveries WHERE state='running'")}
            for row in self.db.execute("SELECT detail FROM research_events WHERE kind='discovery.model_started'").fetchall():
                record=json.loads(row['detail'])
                if record['discovery_id'] in interrupted:
                    self.db.execute("UPDATE research_model_calls SET state='interrupted',duration_ms=NULL,error=? WHERE id=? AND state='running'",
                        ('服务中断；在途调用可能已计费，用量与耗时未知，未自动重试。',record['call_id']))
            self.db.execute("UPDATE research_discoveries SET state='interrupted',stage='interrupted',error='服务重启中断；未自动重复外部调用，请检查用量后重新发起。',updated=? WHERE state='running'",(time.time(),))
        return [(r['project'],r['id']) for r in self.db.execute("SELECT project,id FROM research_discoveries WHERE state='queued'")]

    def save_discovery_asset(self,project,run_id,data):
        run=self.discovery(project,run_id)
        if run['state'] not in ('completed','stale'):raise ValueError('请等待主动发现完成；技术失败不保存为迁移结论')
        candidate_id=data.get('candidate_id')
        published=run['result']['published_candidate_ids']
        if candidate_id and candidate_id not in published:raise KeyError('本轮没有这个迁移候选')
        asset_run='discovery:'+run_id
        if candidate_id:asset_run+=':candidate:'+candidate_id
        with self.lab.tx():
            selected=[self.candidate(project,cid,include_transfer=bool(candidate_id)) for cid in ([candidate_id] if candidate_id else published)]
            if not candidate_id:
                review_by_candidate=self.linked_failure_reviews(project,selected,frame=run['input']['frame'])
                for item in selected:
                    if notice:=review_by_candidate.get(item['id']):
                        item['linked_negative_repeat']=notice
            transfer={}
            if candidate_id and (key:=selected[0].get('transfer_state_key')):
                asset_run+=':transfer:'+key
                transfer=self.transfer_workspace(project,candidate_id)
            if candidate_id and (trial_key:=selected[0].get('trial_state_key')):
                asset_run+=':trials:'+trial_key
            if candidate_id and (negative_key:=selected[0].get('negative_state_key')):
                asset_run+=':negative:'+negative_key
            linked_reviews=[self.linked_failure_snapshot(project,item) for item in selected if item.get('linked_negative_repeat')]
            if linked_reviews:
                asset_run+=':mechanism-links:'+digest([item['notice'] for item in linked_reviews])
            old=self.db.execute('SELECT id FROM research_assets WHERE project=? AND run=?',(project,asset_run)).fetchone()
            if old:return self.asset(project,old['id'])
            discovery=candidate_discovery_snapshot(run,selected[0]) if candidate_id else run
            snapshot={'kind':'migration_package','title':data['title'],'note':data['note'],
                'package_scope':'candidate' if candidate_id else 'discovery','candidate_id':candidate_id,
                'brief':run['input']['brief'],'frame':run['input']['frame'],'discovery':discovery,
                'candidates':selected,'sources':discovery['result']['sources'],'scientific_status':'needs_evidence',
                'experiment_status':'proposed_not_executed','visibility':'private',
                'prototype_version':VERSION,'created':time.time()}
            if transfer:
                snapshot['transfer']={key:value for key,value in transfer.items() if key not in ('editable','public_sources')}
                snapshot['transfer_state_key']=selected[0]['transfer_state_key']
                boundary_code=Path(__file__).with_name('boundaries.py').read_text(encoding='utf-8')
                snapshot['transfer_rule_code']=boundary_code
                snapshot['transfer_rule_sha256']=digest(boundary_code)
                direction=(transfer['current'].get('composition') or {}).get('direction_check')
                if transfer.get('condition_profile') or transfer['assessment'].get('frame_binding') or direction:
                    root=Path(__file__).resolve().parents[2]
                    files=['app/evidence.py','app/frame_structure.py']
                    if direction:
                        files.append('app/crossover/composition.py')
                    scope_code={name:(root/name).read_text(encoding='utf-8') for name in files}
                    snapshot.update(condition_scope_code=scope_code,condition_scope_code_sha256=digest(scope_code))
            if candidate_id:
                snapshot['decision_receipt']=self.last_decision_receipt(project,candidate_id)
                snapshot['authority_at_export']=self.authority_summary(project,selected[0])
                if negative_key:
                    snapshot.update(negative_state_key=negative_key,negative_findings=self.candidate_findings(project,candidate_id))
                if (selected[0].get('study') or {}).get('increment_comparison'):
                    root=Path(__file__).resolve().parents[2]
                    code={name:(root/name).read_text(encoding='utf-8') for name in
                          ('app/evidence.py','app/crossover/increment.py','app/crossover/publication_identity.py')}
                    snapshot.update(increment_rule_code=code,increment_rule_sha256=digest(code),
                                    selection_at_export=self.selection_assessment(project,selected[0]))
                if trial_key:
                    trials=self.trial_records(project,candidate_id)
                    rule=Path(__file__).with_name('trial_result.py').read_text(encoding='utf-8')
                    snapshot.update(trial_state_key=trial_key,trials=trials,trial_rule_code=rule,trial_rule_sha256=digest(rule),
                                    selection_at_export=self.selection_assessment(project,selected[0]))
                    if any(item['validated'] for item in trials):
                        snapshot['experiment_status']='manual_observations_recorded'
                if (selected[0].get('study') or {}).get('joint_plan'):
                    code=Path(__file__).with_name('joint_design.py').read_text(encoding='utf-8')
                    snapshot['joint_rule_code']=code
                    snapshot['joint_rule_sha256']=digest(code)
            if linked_reviews:
                root=Path(__file__).resolve().parents[2]
                modules=['app/crossover/link_scope.py','app/frame_structure.py','app/evidence.py']
                code={name:(root/name).read_text(encoding='utf-8') for name in modules}
                snapshot.update(mechanism_link_reviews=linked_reviews,mechanism_link_rule_code=code,
                                mechanism_link_rule_sha256=digest(code))
                if candidate_id:
                    snapshot['linked_negative_state_key']=selected[0]['linked_negative_state_key']
            snapshot['rule_code']=run['input'].get('rule_code') or rule_code()
            snapshot['rule_code_hash']=digest(snapshot['rule_code'])
            snapshot['rule_code_capture']='task_start' if run['input'].get('rule_code') else 'asset_save_compatibility'
            aid=uuid.uuid4().hex
            version=self.db.execute('SELECT COUNT(*) FROM research_assets WHERE project=?',(project,)).fetchone()[0]+1
            self.db.execute('INSERT INTO research_assets VALUES (?,?,?,?,?,?,?)',
                (aid,project,asset_run,version,canonical(snapshot),digest(snapshot),time.time()))
            self.event(project,'migration.version_saved',{'asset_id':aid,'discovery_id':run_id,'candidate_id':candidate_id,
                'version':version,'sha256':digest(snapshot)})
        return self.asset(project,aid)
