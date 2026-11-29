"""Recover scoped negative results and track evidence-triggered review work."""
import json
import time
import uuid
from typing import Literal

from pydantic import Field

from app.crossover.decision_memory import (
    FAILURE_SIGNATURE_VERSION, mapping_signature, related_failure_profile, structural_scope_signature,
)
from app.crossover.increment import contrast_keys
from app.crossover.material_relevance import match_watch_condition, material_passages
from app.evidence import candidate_source_ids, local_source_key, normalized_text, public_source_key
from app.frame_structure import effective_frame, frame_content
from app.schemas import StrictModel
from app.serialization import canonical, digest


class NegativeFinding(StrictModel):
    candidate_id: str = Field(min_length=1,max_length=80)
    source_id: str = Field(min_length=1,max_length=80)
    locator: str = Field(min_length=1,max_length=240)
    quote: str = Field(min_length=8,max_length=2000)
    reason: str = Field(min_length=5,max_length=2000)
    conditions: str = Field(min_length=5,max_length=2000)
    revisit_when: str = Field(min_length=2,max_length=2000)
    useful_example: bool = False
    same_conditions: bool = False


class RevisitAction(StrictModel):
    outcome: Literal['retain','new_branch']
    reason: str = Field(min_length=5,max_length=2000)


class NegativeTag(StrictModel):
    useful_example: bool
    reason: str = Field(min_length=2,max_length=1200)


class RevisitMaterial(StrictModel):
    candidate_id: str = Field(min_length=1,max_length=80)
    source_id: str = Field(min_length=1,max_length=80)
    locator: str = Field(min_length=1,max_length=240)
    quote: str = Field(min_length=8,max_length=2000)
    reason: str = Field(min_length=5,max_length=2000)


def frame_changes(before,after):
    older,newer=frame_content(before),frame_content(after)
    old_conditions,new_conditions=dict(older['applicability']),dict(newer['applicability'])
    conditions=[{'key':key,'before':old_conditions.get(key,'unknown'),'after':new_conditions.get(key,'unknown')}
                for key in sorted(set(old_conditions)|set(new_conditions))
                if old_conditions.get(key,'unknown')!=new_conditions.get(key,'unknown')]
    return {'fields':sorted(key for key in older.keys()|newer.keys() if older.get(key)!=newer.get(key)),
            'applicability':conditions}


class RevisitWorkspace:
    def init_revisit_workspace(self):
        self._public_source_cache={}
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS research_negative_findings(
            project TEXT NOT NULL,id TEXT NOT NULL,origin TEXT NOT NULL,payload TEXT NOT NULL,
            sha256 TEXT NOT NULL,created REAL NOT NULL,PRIMARY KEY(project,id),UNIQUE(project,origin));
        CREATE TABLE IF NOT EXISTS research_revisit_tasks(
            project TEXT NOT NULL,id TEXT NOT NULL,candidate TEXT NOT NULL,trigger TEXT NOT NULL,
            payload TEXT NOT NULL,created REAL NOT NULL,resolution TEXT,
            PRIMARY KEY(project,id),UNIQUE(project,candidate,trigger));
        CREATE TABLE IF NOT EXISTS research_negative_tags(
            seq INTEGER PRIMARY KEY,project TEXT NOT NULL,finding TEXT NOT NULL,
            useful INTEGER NOT NULL,reason TEXT NOT NULL,created REAL NOT NULL);
        CREATE INDEX IF NOT EXISTS research_negative_tag_lookup ON research_negative_tags(project,finding,seq DESC);
        CREATE INDEX IF NOT EXISTS research_negative_candidate_lookup
          ON research_negative_findings(project,json_extract(payload,'$.candidate_id'));
        ''')

    def _findings(self,project,candidate=None):
        results=[]
        query='SELECT * FROM research_negative_findings WHERE project=?'
        args=(project,)
        if candidate:
            query+=" AND json_extract(payload,'$.candidate_id')=?"
            args+=(candidate,)
        for row in self.db.execute(query+' ORDER BY created DESC,id',args):
            data=json.loads(row['payload'])
            if digest(data)!=row['sha256']:raise ValueError('负例记录指纹异常')
            results.append({'id':row['id'],'sha256':row['sha256'],'created':row['created'],**data})
        return results

    def _present_findings(self,project,findings,excluded):
        for finding in findings:
            if finding.get('evidence'):
                finding['evidence_eligible']=self._finding_eligible(project,finding,excluded)
            tag=self.db.execute('''SELECT useful,reason FROM research_negative_tags WHERE project=? AND finding=?
                ORDER BY seq DESC LIMIT 1''',(project,finding['id'])).fetchone()
            if tag:
                finding['tag']={'useful_example':bool(tag['useful']),'reason':tag['reason']}
        return findings

    def candidate_findings(self,project,candidate):
        findings=self._findings(project,candidate)
        return self._present_findings(project,findings,self.excluded_evidence(project)) if findings else []

    def failure_notice_eligible(self,project,notice):
        if not notice.get('finding_id'):
            return True
        related=self._findings(project,notice.get('candidate_id'))
        return any(item['id']==notice['finding_id'] and self._finding_eligible(project,item,self.excluded_evidence(project))
                   for item in related)

    def revisit_workspace(self,project):
        self.project(project)
        unrecorded=self.db.execute('''SELECT r.job FROM research_run_refs r JOIN jobs j ON j.id=r.job
            WHERE r.project=? AND j.state='completed' AND json_extract(j.result,'$.outcome')='against_model'
              AND NOT EXISTS(SELECT 1 FROM research_negative_findings n WHERE n.project=r.project AND n.origin='run:'||r.job)
        ''',(project,)).fetchall()
        for row in unrecorded:
            self.record_run_negative(project,row['job'])
        unrecorded_trials=self.db.execute('''SELECT a.candidate,a.id FROM research_trial_admissions a
            JOIN research_trial_submissions s ON a.project=s.project AND a.id=s.id
            WHERE a.project=? AND s.validated IS NOT NULL
              AND json_extract(s.payload,'$.analysis.outcome') IN ('supports_competing','refutes_main')
              AND json_extract(s.payload,'$.within_authorization')=1
              AND json_extract(s.payload,'$.within_resource_limits')=1
              AND COALESCE(json_extract(s.payload,'$.reuses_observations'),0)=0
              AND NOT EXISTS(SELECT 1 FROM research_negative_findings n WHERE n.project=a.project AND n.origin='trial:'||a.id)
        ''',(project,)).fetchall()
        for row in unrecorded_trials:
            with self.lab.tx():
                self.record_trial_negative(project,row['candidate'],row['id'])
        tasks=[{'id':row['id'],'candidate_id':row['candidate'],'created':row['created'],**json.loads(row['payload']),
                'resolution':json.loads(row['resolution']) if row['resolution'] else None}
               for row in self.db.execute('SELECT * FROM research_revisit_tasks WHERE project=? ORDER BY created DESC',(project,))]
        watches=[]
        for row in self.db.execute('''SELECT id,frame,decision,reason,json_extract(payload,'$.mechanism.title') AS title,
            json_extract(payload,'$.discovery_id') AS discovery_id FROM research_candidates
            WHERE project=? AND decision IN ('park','reject','needs_evidence') ORDER BY created DESC''',(project,)):
            last=self.last_decision_receipt(project,row['id']) or {}
            watches.append({**dict(row),'revisit_when':last.get('revisit_when','')})
        findings=self._findings(project)
        exclusions=self.excluded_evidence(project)
        for task in tasks:
            if task.get('material'):
                task['material_eligible']=task['material']['source_key'] not in exclusions
        return {'findings':self._present_findings(project,findings,exclusions),'tasks':tasks,'watched':watches}

    def tag_negative(self,project,finding_id,body):
        self.project(project)
        with self.lab.tx():
            if not self.db.execute('SELECT 1 FROM research_negative_findings WHERE project=? AND id=?',(project,finding_id)).fetchone():
                raise KeyError('负例不存在')
            self.db.execute('INSERT INTO research_negative_tags(project,finding,useful,reason,created) VALUES (?,?,?,?,?)',
                            (project,finding_id,int(body['useful_example']),body['reason'],time.time()))
            self.event(project,'negative.tagged',{'finding_id':finding_id,**body})
        return self.revisit_workspace(project)

    def _insert_finding(self,project,origin,candidate,frame,document):
        native=candidate.get('native_mechanism') or {}
        mechanism_context={'native_id':native.get('native_id'),'registry_ref':native.get('registry_ref')}
        payload={'candidate_id':candidate['id'],'frame_id':frame['id'],'frame_key':effective_frame(frame),
                 'title':candidate['mechanism']['title'],'discovery_id':candidate.get('discovery_id'),
                 'scope':'mechanism_target_conditions','signature':mapping_signature(candidate,frame),
                 'structural_scope':structural_scope_signature(candidate),
                 'mechanism_id':candidate['mechanism']['id'],'mapping_version':candidate.get('transfer_version'),
                 'mechanism_context':mechanism_context,
                 'signature_version':FAILURE_SIGNATURE_VERSION,'related_profile':self._failure_profile(project,candidate,frame),
                 **document}
        key=uuid.uuid4().hex
        changed=self.db.execute('INSERT OR IGNORE INTO research_negative_findings VALUES (?,?,?,?,?,?)',
                                (project,key,origin,canonical(payload),digest(payload),time.time())).rowcount
        if changed:self.event(project,'negative.recorded',{'finding_id':key,'candidate_id':candidate['id'],'kind':document['kind']})

    def record_decision_negative(self,project,candidate,frame,decision,sequence):
        self._insert_finding(project,f'decision:{sequence}',candidate,frame,{'kind':'decision',
            'reason':decision['reason'],'revisit_when':decision.get('revisit_when',''),'useful_example':False,
            'conditions':(candidate.get('proposal') or {}).get('conditions',[]),'evidence':None})

    def record_run_negative(self,project,job):
        run=self.run(project,job)
        if run['state']!='completed' or (run['result'] or {}).get('outcome')!='against_model':
            return
        plan=self.plan(project,run['plan_id'])
        candidate=plan['candidate_snapshot']
        frame=self.frame(project,plan['frame_ref'])
        source=self.source(project,plan['dataset_id'])
        with self.lab.tx():
            self._insert_finding(project,f'run:{job}',candidate,frame,{'kind':'run','run_id':job,
                'fixture':source['nature']=='synthetic_demo','useful_example':False,
                'reason':'；'.join(run['result']['failures']),'revisit_when':'新数据或适用条件变化后复核。',
                'conditions':{'baseline':plan['baseline'],'holdout_fraction':plan['holdout_fraction'],
                              'relative_rmse_limit':plan['relative_rmse_limit'],'prediction':plan['prediction'],
                              'refutation':plan['refutation']},
                'evidence':{'source_id':source['id'],'source_key':local_source_key(source),'dataset_sha256':source['sha256'],
                            'result_sha256':digest(run['result']),'plan_sha256':plan['sha256']}})

    def record_manual_negative(self,project,data):
        with self.lab.tx():
            candidate=self.candidate(project,data['candidate_id'])
            frame=self.frame(project,candidate['frame_id'])
            key,locations=self.evidence_reference(project,data['source_id'],None)
            source=self.source(project,data['source_id'])
            text=locations.get(data['locator'],'')
            quote=normalized_text(data['quote'])
            if source['nature'] in ('bibliographic_metadata','synthetic_demo') or key in self.excluded_evidence(project) or (
                not quote or quote not in normalized_text(text)
            ):
                raise ValueError('负结果需引用有效实验记录的准确位置')
            evidence={'source_id':data['source_id'],'source_key':key,'locator':data['locator'],
                      'quote':data['quote'],'source_text_sha256':digest(text)}
            origin='manual:'+digest([candidate['id'],candidate.get('transfer_sha256'),data['conditions'],evidence])
            self._insert_finding(project,origin,candidate,frame,{'kind':'manual','reason':data['reason'],
                'conditions':data['conditions'],'revisit_when':data['revisit_when'],'useful_example':data['useful_example'],
                'same_conditions':data['same_conditions'],'evidence':evidence})
        return self.revisit_workspace(project)

    def record_trial_negative(self,project,cid,identifier):
        """Capture observed counterevidence against the exact admitted plan."""
        receipt=self._trial_record(self._trial_admission(project,cid,identifier),self.excluded_evidence(project))
        observation=receipt['result']
        if not observation or not receipt['validated'] or not receipt['source_eligible'] or not (
            observation['within_authorization'] and observation['within_resource_limits'] and
            not observation.get('reuses_observations')
        ):
            return
        outcome=observation['analysis']['outcome']
        if outcome not in ('supports_competing','refutes_main'):
            return
        setup=receipt['admission']['setup']
        plan=next((version for version in self._saved_study_versions(project,cid)
                   if version['sha256']==setup['study_sha256']),None)
        if not plan:
            return
        original=self.candidate(project,cid,include_transfer=False)
        candidate=self._candidate_for_finding(project,{**original,'candidate_id':cid,'mapping_sha256':plan['mapping_sha256']})
        if not candidate:
            return
        frame=self.frame(project,candidate['frame_id'])
        evidence={**observation['evidence'],'result_sha256':receipt['record_sha256'],
                  'admission_sha256':observation['admission_sha256'],'plan_sha256':plan['sha256'],
                  'dataset_sha256':observation['data_sha256']}
        log=observation['log']
        self._insert_finding(project,f'trial:{identifier}',candidate,frame,{'kind':'trial','trial_id':identifier,'outcome':outcome,
            'reason':'试次观测支持竞争解释' if outcome=='supports_competing' else '试次观测达到反驳条件',
            'revisit_when':'在独立样本或不同边界下复核同一对照。','useful_example':False,
            'conditions':{'target_context':log['target_context'],'conditions':log['conditions'],
                          'boundary_or_constraint':log['boundary_or_constraint'],'observable':setup['observable'],
                          'scenario':receipt['admission']['scenario']},'trial_comparisons':observation['analysis']['comparisons'],
            'same_conditions':False,'evidence':evidence})

    def _finding_eligible(self,project,finding,excluded):
        if finding.get('fixture') or (finding.get('evidence') or {}).get('source_key') in excluded:
            return False
        if finding['kind']=='trial':
            try:
                record=self._trial_record(self._trial_admission(project,finding['candidate_id'],finding['trial_id']),excluded)
                return record['validated'] and record['source_eligible'] and record['record_sha256']==finding['evidence']['result_sha256']
            except KeyError:
                return False
        return True

    def negative_signatures(self,project,frame):
        effective=effective_frame(frame)
        excluded=self.excluded_evidence(project)
        result={}
        for finding in self._findings(project):
            if not finding.get('signature') or not self._finding_eligible(project,finding,excluded) or not self._same_failure_frame(project,finding,effective):
                continue
            # The observed trial context remains scoped until a researcher confirms correspondence.
            if finding['kind'] in ('trial','manual') and not finding.get('same_conditions'):
                continue
            signature=self._finding_signature(project,finding,exact=True)
            if not signature:
                continue
            result.setdefault(signature,{'finding_id':finding['id'],'candidate_id':finding['candidate_id'],
                'reason':finding['reason'],'revisit_when':finding['revisit_when']})
        return result

    def matching_negative(self,project,candidate,frame=None,signatures=None):
        if not candidate.get('discovery_id'):
            return None
        frame=frame or self.frame(project,candidate['frame_id'])
        signature=mapping_signature(candidate,frame)
        if not signature:
            return None
        matches=self.negative_signatures(project,frame) if signatures is None else signatures
        return matches.get(signature)

    def possible_negative_scopes(self,project,frame):
        effective=effective_frame(frame)
        excluded=self.excluded_evidence(project)
        scopes={}
        for item in self._findings(project):
            if not self._finding_eligible(project,item,excluded):
                continue
            signature=self._finding_signature(project,item,exact=False)
            if signature and self._same_failure_frame(project,item,effective):
                scopes.setdefault(signature,{'finding_id':item['id'],'candidate_id':item['candidate_id'],
                    'reason':item['reason'],'revisit_when':item['revisit_when'],'finding_kind':item['kind']})
        return scopes

    def _same_failure_frame(self,project,finding,effective):
        if finding['frame_key']==effective:
            return True
        return effective_frame(self.frame(project,finding['frame_id']))==effective

    def _candidate_for_finding(self,project,finding):
        if not finding.get('discovery_id'):
            return None
        try:
            candidate=self.candidate(project,finding['candidate_id'],include_transfer=False)
        except KeyError:
            return None
        version=finding.get('mapping_version')
        mapping=finding.get('mapping_sha256')
        if mapping and digest(candidate['proposal'])==mapping:
            return {**candidate,'transfer_version':1}
        if not mapping and (not version or version==1):
            return candidate
        for row in self._transfer_revision_rows(project,candidate['id']):
            if (row['sha256']==mapping if mapping else row['version']==version):
                revision=self._immutable_transfer_row(row)
                return {**candidate,'transfer_version':revision['version'],'proposal':revision['proposal'],'composition':revision['composition'],
                        'methods':revision['methods'],'calibrations':revision.get('calibrations',{})}
        return None

    def _finding_signature(self,project,finding,*,exact):
        field='signature' if exact else 'structural_scope'
        saved=finding.get(field)
        if not saved or (finding.get('signature_version') or 0)>=FAILURE_SIGNATURE_VERSION or not finding.get('discovery_id'):
            return saved
        # Resolve old terminology in the structure recorded at the time of the
        # finding. Later changes to the glossary cannot reinterpret that record.
        frame=self.frame(project,finding['frame_id']) if exact else None
        if exact and finding.get('signature_version')==3 and not any(
            row.get('target_aliases') for row in frame.get('review_items',[])
        ):
            return saved
        candidate=self._candidate_for_finding(project,finding)
        if not candidate:
            return None
        return mapping_signature(candidate,frame) if exact else structural_scope_signature(candidate)

    def _frozen_public_sources(self,project,discovery_id):
        key=project,discovery_id
        if key not in self._public_source_cache:
            result=self.discovery(project,discovery_id)['result'] or {}
            if not result:
                return {}
            self._public_source_cache[key]={row['id']:row for row in result.get('sources',[])}
        return self._public_source_cache[key]

    def _failure_profile(self,project,candidate,frame):
        if not candidate.get('discovery_id'):
            return None
        return related_failure_profile(candidate,frame,self._frozen_public_sources(project,candidate['discovery_id']))

    def semantic_failure_history(self,project):
        excluded=self.excluded_evidence(project)
        history=[]
        for finding in self._findings(project):
            if finding['kind'] not in ('manual','run','trial') or not self._finding_eligible(project,finding,excluded):
                continue
            profile=finding.get('related_profile')
            if (not profile or 'structural_context' not in profile) and (candidate:=self._candidate_for_finding(project,finding)):
                profile=self._failure_profile(project,candidate,self.frame(project,finding['frame_id']))
            if profile:
                history.append({'finding_id':finding['id'],'candidate_id':finding['candidate_id'],'reason':finding['reason'],
                                'revisit_when':finding['revisit_when'],'profile':profile,'finding_kind':finding['kind']})
        return history

    def _enqueue_revisit(self,project,candidate,trigger,note):
        payload={'title':candidate['mechanism']['title'],'frame_id':candidate['frame_id'],
                 'discovery_id':candidate.get('discovery_id'),'decision_at_creation':candidate['decision'],
                 'decision_reason':candidate.get('decision_reason',''),**note}
        task=uuid.uuid4().hex
        changed=self.db.execute('INSERT OR IGNORE INTO research_revisit_tasks VALUES (?,?,?,?,?,?,NULL)',
                                (project,task,candidate['id'],trigger,canonical(payload),time.time())).rowcount
        if changed:self.event(project,'revisit.queued',{'task_id':task,'candidate_id':candidate['id'],'kind':note['kind']})

    def _record_material_task(self,project,candidate,source,anchor,condition,*,finding=None):
        material={**anchor,'source_id':source['id'],'source_key':local_source_key(source),'source_sha256':source['sha256']}
        receipt=self.last_decision_receipt(project,candidate['id']) or {}
        version=(finding or {}).get('mapping_version') or receipt.get('transfer_version') or candidate.get('transfer_version')
        original=self._candidate_for_finding(project,{**candidate,'candidate_id':candidate['id'],'mapping_version':version})
        previous=(finding or {}).get('conditions') or ((original or candidate).get('proposal') or {}).get('conditions',[])
        self._enqueue_revisit(project,candidate,f'new_material:{source["id"]}',{'kind':'new_material',
            'source_id':source['id'],'material':material,'revisit_when':condition,'condition_state':'needs_comparison',
            'finding_id':(finding or {}).get('id'),'mapping_version':version,'previous_conditions':previous})

    def trigger_new_material(self,project,source_id):
        source=self.source(project,source_id)
        key=local_source_key(source)
        excluded=self.excluded_evidence(project)
        if source['nature'] in ('synthetic_demo','bibliographic_metadata') or key in excluded:
            return
        passages=list(material_passages(source))
        if not passages:
            return
        findings={}
        for finding in self._findings(project):
            if self._finding_eligible(project,finding,excluded):
                findings.setdefault(finding['candidate_id'],[]).append(finding)
        for row in self.db.execute('SELECT * FROM research_candidates WHERE project=?',(project,)).fetchall():
            if row['id'] not in findings and row['decision'] not in ('park','reject','needs_evidence'):
                continue
            candidate=self._candidate_record(row,include_transfer=False)
            history=findings.get(candidate['id'],[])
            watches=[*((item['revisit_when'],item) for item in history),(candidate['revisit_when'],None)]
            if source['nature']=='open_access_fulltext' and candidate.get('discovery_id'):
                indexed=self._frozen_public_sources(project,candidate['discovery_id'])
                public_work={public_source_key(indexed[sid]) for sid in candidate_source_ids(candidate) if sid in indexed}
                if key in public_work:
                    self._record_material_task(project,self._candidate_record(row),source,
                        {**passages[0],'basis':'same_publication'},candidate['revisit_when'],finding=history[0] if history else None)
                    continue
            for condition,finding in watches:
                if condition and (match:=match_watch_condition(passages,condition)):
                    self._record_material_task(project,self._candidate_record(row),source,match,condition,finding=finding)
                    break

    def link_revisit_material(self,project,body):
        with self.lab.tx():
            candidate=self.candidate(project,body['candidate_id'])
            source=self.source(project,body['source_id'])
            key,locations=self.evidence_reference(project,body['source_id'],None)
            text=locations.get(body['locator'],'')
            if source['nature'] in ('synthetic_demo','bibliographic_metadata') or key in self.excluded_evidence(project) or (
                not normalized_text(body['quote']) or normalized_text(body['quote']) not in normalized_text(text)
            ):
                raise ValueError('请从仍可使用的原始材料中选取可定位的原文')
            finding=next((item for item in self._findings(project) if item['candidate_id']==candidate['id'] and not item.get('fixture')),None)
            if candidate['decision'] not in ('park','reject','needs_evidence') and not finding:
                raise ValueError('请选择需要重看的候选或已登记的负例')
            anchor={key:body[key] for key in ('locator','quote','reason')}
            self._record_material_task(project,candidate,source,{**anchor,'page_sha256':digest(text),'basis':'researcher_link'},
                candidate['revisit_when'] or (finding or {}).get('revisit_when',''),finding=finding)
        return self.revisit_workspace(project)

    def trigger_new_frame(self,project,frame_id):
        new=self.frame(project,frame_id)
        findings={row['candidate_id'] for row in self._findings(project) if not row.get('fixture')}
        for row in self.db.execute('SELECT * FROM research_candidates WHERE project=?',(project,)).fetchall():
            if row['id'] not in findings and row['decision'] not in ('park','reject','needs_evidence'):
                continue
            candidate=self._candidate_record(row,include_transfer=False)
            changes=frame_changes(self.frame(project,candidate['frame_id']),new)
            if not changes['fields']:
                continue
            self._enqueue_revisit(project,candidate,f'frame:{frame_id}',{'kind':'conditions_changed','new_frame_id':frame_id,
                'revisit_when':candidate['revisit_when'],'condition_state':'needs_comparison','changes':changes})

    def trigger_source_review(self,project,source_id,key,action,revision):
        if action not in ('exclude','include'):return
        affected={finding['candidate_id'] for finding in self._findings(project)
                  if (finding.get('evidence') or {}).get('source_key')==key}
        affected.update(row[0] for row in self.db.execute('''SELECT DISTINCT candidate FROM research_revisit_tasks
            WHERE project=? AND json_extract(payload,'$.material.source_key')=?''',(project,key)))
        affected.update(row[0] for row in self.db.execute('''SELECT c.id FROM research_candidates c
            JOIN research_discoveries d ON d.project=c.project AND d.id=json_extract(c.payload,'$.discovery_id')
            WHERE d.project=? AND json_extract(d.input,'$.revisit_branch.evidence.source_key')=?''',(project,key)))
        affected.update(row[0] for row in self.db.execute('''SELECT DISTINCT candidate FROM research_plans
            WHERE project=? AND json_extract(payload,'$.dataset_id')=?''',(project,source_id)))
        for row in self.db.execute('SELECT * FROM research_candidates WHERE project=?',(project,)).fetchall():
            candidate=self._candidate_record(row)
            base=self._candidate_record(row,include_transfer=False)
            references=set()
            if candidate.get('discovery_id'):
                run=self.discovery(project,candidate['discovery_id'])['result'] or {}
                ids=candidate_source_ids(candidate)|candidate_source_ids(base)
                references.update(public_source_key(item) for item in run.get('sources',[]) if item['id'] in ids)
            study=(candidate.get('study') or {}).get('plan') or {}
            references.update(anchor['source_key'] for item in study.get('predictions',[]) if (anchor:=item.get('anchor')) and 'source_key' in anchor)
            references.update(key for item in study.get('prior_contrasts',[]) for key in contrast_keys(item['evidence']))
            references.update(item['evidence']['source_key'] for item in self._transfer_review_rows(project,candidate['id']) if item.get('evidence'))
            references.update(anchor['source_key'] for axis in candidate.get('calibrations',{}).values() for anchor in axis['anchors'])
            references.update(row['result']['evidence']['source_key'] for row in self.trial_records(project,candidate['id']) if row['result'])
            if key in references or row['id'] in affected:
                self._enqueue_revisit(project,candidate,f'evidence:{revision}',{'kind':'source_excluded' if action=='exclude' else 'source_restored',
                    'source_id':source_id,'source_key':key,'evidence_revision':revision,'condition_state':'needs_comparison'})

    def resolve_revisit(self,project,task_id,body):
        self.project(project)
        with self.lab.tx():
            row=self.db.execute('SELECT * FROM research_revisit_tasks WHERE project=? AND id=?',(project,task_id)).fetchone()
            if not row:raise KeyError('复核任务不存在')
            if row['resolution']:raise ValueError('复核任务已处理')
            original=json.loads(row['payload'])
            if body['outcome']=='new_branch' and (original.get('material') or {}).get('source_key') in self.excluded_evidence(project):
                raise ValueError('该复核材料已排除，请另行关联有效材料')
            current=self.frame(project)
            changes=frame_changes(self.frame(project,original['frame_id']),current)
            if body['outcome']=='new_branch' and (set(changes['fields'])<={'domain'} or not current['confirmed']):
                raise ValueError('请先修改有效研究条件并确认新的问题结构')
            resolution={**body,'recorded':time.time(),'branch_frame_id':current['id'] if body['outcome']=='new_branch' else None}
            if body['outcome']=='new_branch':
                resolution['changes']=changes
            self.db.execute('UPDATE research_revisit_tasks SET resolution=? WHERE project=? AND id=?',
                            (canonical(resolution),project,task_id))
            self.event(project,'revisit.resolved',{'task_id':task_id,**resolution})
        return self.revisit_workspace(project)

    def discovery_branch(self,project,task_id,frame):
        row=self.db.execute('''SELECT candidate,payload,resolution FROM research_revisit_tasks
            WHERE project=? AND id=?''',(project,task_id)).fetchone()
        if not row:
            raise KeyError('复核任务不存在')
        resolution=json.loads(row['resolution']) if row['resolution'] else {}
        if resolution.get('outcome')!='new_branch':
            raise ValueError('请先在复核任务中登记新分支')
        if (resolution['branch_frame_id']!=frame['id'] or self.frame(project)['id']!=frame['id'] or not frame['confirmed']):
            raise ValueError('分支所用的结构已换版，请按当前结构登记新的复核分支')
        original=json.loads(row['payload'])
        parent=self.frame(project,original['frame_id'])
        changes=frame_changes(parent,frame)
        if set(changes['fields'])<={'domain'}:
            raise ValueError('请先修改有效研究条件并确认新的问题结构')
        material=original.get('material')
        if material and material['source_key'] in self.excluded_evidence(project):
            raise ValueError('该复核材料已排除，请另行关联有效材料')
        receipt={'task_id':task_id,'trigger':original['kind'],'original_candidate_id':row['candidate'],
                 'original_title':original['title'],
                 'original_discovery_id':original.get('discovery_id'),'original_decision':original['decision_at_creation'],
                 'original_mapping_version':original.get('mapping_version'),
                 'original_frame_id':parent['id'],'original_frame_version':parent['version'],
                 'frame_id':frame['id'],'frame_version':frame['version'],'frame_sha256':digest(frame),
                 'changes':changes,'reason':resolution['reason'],'recorded':resolution['recorded'],
                 'evidence':{key:material[key] for key in ('source_id','locator','source_sha256','source_key')} if material else None}
        return {**receipt,'sha256':digest(receipt)}
