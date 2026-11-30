"""Store researcher-authored verification plans against a particular mapping version."""
import json
import re
import time
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field

from app.crossover.contracts import DiscriminatingPrediction, OutcomeDirection
from app.crossover.increment import assess_increment, contrast_keys
from app.crossover.publication_identity import match_publication, material_identity, publication_identifier
from app.crossover.joint_design import compile_joint_design, joint_template
from app.crossover.study import ORIGINALITY_CLAIM, evaluate_predictions
from app.crossover.transfer_contracts import ReviewAnchor
from app.evidence import candidate_source_ids, normalized_text, public_source_key
from app.schemas import StrictModel
from app.serialization import canonical, digest


class ReportedMagnitude(StrictModel):
    low: float
    high: float
    unit: str = Field(min_length=1,max_length=80)


class ResearchPrediction(DiscriminatingPrediction):
    source_scope: Literal['project_material','discovery_source']
    magnitude: ReportedMagnitude | None = None


class StudyEffort(StrictModel):
    hours: float = Field(gt=0,le=100000)
    compute: str = Field(min_length=2,max_length=280)
    equipment: str = Field(min_length=2,max_length=280)
    opportunity_cost: str = Field(min_length=4,max_length=600)
    stop_rule: str = Field(min_length=5,max_length=600)


class JointContrast(StrictModel):
    expected: OutcomeDirection
    competing: OutcomeDirection
    falsifier: OutcomeDirection


class JointInterfaceCheck(StrictModel):
    comparator: str = Field(min_length=1,max_length=80)
    failure_condition: str = Field(min_length=5,max_length=800)


class JointDesign(StrictModel):
    prediction_index: int = Field(ge=0,le=3)
    shared_conditions: str = Field(min_length=8,max_length=1200)
    protocols: dict[str,Annotated[str,Field(min_length=5,max_length=800)]] = Field(max_length=8)
    contrasts: dict[str,JointContrast] = Field(max_length=8)
    interface_checks: dict[str,JointInterfaceCheck] = Field(max_length=12)


class TrialSpecification(StrictModel):
    prediction_index: int = Field(ge=0,le=3)
    unit: str = Field(min_length=1,max_length=80)
    minimum_effect: float = Field(gt=0,le=1e100)
    minimum_samples: int = Field(ge=2,le=512)
    max_compute_hours: float = Field(ge=0,le=100000)
    max_equipment_hours: float = Field(ge=0,le=100000)


class PriorContrast(StrictModel):
    prior_source_id: str = Field(min_length=1,max_length=80)
    relation: Literal['same_method','distinct']
    increment: Literal['explanation','prediction','robustness','cost','replication','counterexample','undetermined']
    prior_method: str = Field(min_length=5,max_length=1200)
    research_difference: str = Field(min_length=8,max_length=1600)
    remaining_question: str = Field(min_length=6,max_length=1200)
    prediction_index: int | None = Field(default=None,ge=0,le=3)
    version_note: str = Field(default='',max_length=1200)
    evidence: ReviewAnchor


class StudyRevision(StrictModel):
    expected_mapping_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    expected_version: int = Field(ge=0)
    purpose: Literal['new_exploration','known_reconstruction'] = 'new_exploration'
    reconstruction_source_id: str | None = Field(default=None,max_length=80)
    hypothesis: str = Field(min_length=8,max_length=1400)
    competing_hypothesis: str = Field(min_length=8,max_length=1400)
    minimum_experiment: str = Field(min_length=8,max_length=2200)
    resources: str = Field(min_length=4,max_length=1200)
    predictions: list[ResearchPrediction] = Field(min_length=1,max_length=4)
    joint_component_ids: list[str] = Field(default_factory=list,max_length=4)
    joint_design: JointDesign | None = None
    trial_specification: TrialSpecification | None = None
    effort: StudyEffort | None = None
    prior_contrasts: list[PriorContrast] = Field(default_factory=list,max_length=12)


class StudyWorkspace:
    def init_study_workspace(self):
        self.db.executescript('''CREATE TABLE IF NOT EXISTS research_study_versions(
            project TEXT NOT NULL,candidate TEXT NOT NULL,version INTEGER NOT NULL,mapping_sha256 TEXT NOT NULL,
            payload TEXT NOT NULL,sha256 TEXT NOT NULL,created REAL NOT NULL,
            PRIMARY KEY(project,candidate,version));''')

    def _saved_study_versions(self,project,cid):
        versions=[]
        for row in self.db.execute('SELECT * FROM research_study_versions WHERE project=? AND candidate=? ORDER BY version DESC',(project,cid)):
            payload=json.loads(row['payload'])
            if digest(payload)!=row['sha256']:
                raise ValueError('预测方案版本指纹异常')
            versions.append({**payload,'version':row['version'],'sha256':row['sha256'],
                             'mapping_sha256':row['mapping_sha256'],'created':row['created']})
        return versions

    def overlay_study(self,project,candidate):
        mapping=candidate.get('transfer_sha256')
        if not mapping:
            return candidate
        versions=self._saved_study_versions(project,candidate['id'])
        latest=next((item for item in versions if item['mapping_sha256']==mapping),None)
        original=candidate.get('study') or {}
        authored=latest or (original if candidate['transfer_version']==1 else {})
        records=authored.get('predictions',[])
        if not versions and not original:
            return candidate
        exclusions=self.excluded_evidence(project)
        frame=self.frame(project,candidate['frame_id'])
        anchors=[item.get('anchor') for item in records]
        anchors=[anchor if anchor and anchor.get('source_key') not in exclusions else None for anchor in anchors]
        purpose=authored.get('purpose','new_exploration')
        composition=candidate.get('composition')
        assessment=evaluate_predictions(candidate['proposal'],records,frame,anchors,
            assessment=candidate.get('transfer_assessment'),purpose=purpose,joint=bool(composition))
        if composition:
            joint=compile_joint_design(composition,authored.get('joint_design'),records)
            assessment['joint_plan']=joint
            if joint['state']!='ready_for_comparison':
                assessment['state']='needs_exploration'
            try:
                self.check_composition_access(project,candidate)
            except (KeyError,ValueError):
                assessment['reason']='joint_component_changed'
                assessment['state']='needs_exploration'
        if candidate['transfer_version']>1 and not latest:
            assessment['reason']='mapping_changed'
        if latest:
            assessment['plan']=latest
        if contrasts:=authored.get('prior_contrasts'):
            blocked=sorted({key for row in contrasts for key in contrast_keys(row['evidence'])
                            if key in exclusions})
            assessment['increment_comparison']=assess_increment(candidate['prior_work'],contrasts,assessment['predictions'],blocked)
            assessment['increment_exclusions']=blocked
        state_key=candidate.get('transfer_state_key')
        if latest:
            state=[state_key,latest['sha256'],assessment['availability'],assessment['state']]
            if 'increment_comparison' in assessment:
                state.extend([assessment['increment_comparison'],assessment['increment_exclusions']])
            state_key=digest(state)
        return {**candidate,'study':assessment,'transfer_state_key':state_key,'study_revision':versions[0]['version'] if versions else 0}

    def study_workspace(self,project,cid):
        candidate=self.candidate(project,cid)
        if not candidate.get('transfer_sha256'):
            raise ValueError('当前候选缺少可绑定的映射版本')
        frame=self.frame(project,candidate['frame_id'])
        allowed=candidate_source_ids(candidate)
        prior_ids={row['source_id'] for row in (candidate.get('prior_work') or {}).get('matrix',[])}
        allowed.update(prior_ids)
        result=self.discovery(project,candidate['discovery_id'])['result'] or {}
        return {'study':candidate.get('study'), 'history':self._saved_study_versions(project,cid),
            'editable':self.frame(project)['id']==frame['id'],'mapping_sha256':candidate['transfer_sha256'],
            'joint_template':joint_template(candidate.get('composition')),
            'targets':candidate['proposal']['target_entities'],'observables':list(dict.fromkeys([
                *frame.get('observables',[]),*(entry['label'] for entry in frame.get('review_items',[]) if entry['kind']=='observable')])),
            'sources':[{key:row[key] for key in ('id','title','abstract') if key in row} for row in result['sources'] if row['id'] in allowed and row.get('abstract')],
            'prior_publications':[{'id':row['id'],'title':row['title'],'doi':row.get('doi'),'identifier':identifier}
                                  for row in result['sources'] if row['id'] in prior_ids
                                  and (identifier:=publication_identifier(row)[1])]}

    def _prior_contrasts(self,project,candidate,contrasts,predictions):
        run=self.discovery(project,candidate['discovery_id'])['result'] or {}
        prior_ids={row['source_id'] for row in (candidate.get('prior_work') or {}).get('matrix',[])}
        index={row['id']:row for row in run.get('sources',[]) if row['id'] in prior_ids}
        if len({row['prior_source_id'] for row in contrasts})!=len(contrasts):
            raise ValueError('同一篇已有工作只可登记一条对照')
        exclusions=self.excluded_evidence(project)
        for row in contrasts:
            work=index.get(row['prior_source_id'])
            evidence=row['evidence']
            if not work or not publication_identifier(work)[1] or evidence['scope']!='project_material':
                raise ValueError('请选择差异表中有可核查标识的工作，并引用本课题的原文')
            key=public_source_key(work)
            source=self.source(project,evidence['source_id'])
            identity_input=material_identity(source)
            match=match_publication(work,identity_input,run['sources'])
            if not match or key in exclusions or match['edition_key'] in exclusions:
                raise ValueError('原文须具有可核查的出版标识或版本关系，且仍可使用')
            if match['related_version'] and len(row.get('version_note','').strip())<8:
                raise ValueError('引用关联版本时，请说明核对过的方法及其适用范围')
            anchor=self._anchor_transfer_evidence(project,candidate,evidence,original=True)
            reference=next(page['text'] for page in source['pages'] if page['locator']==anchor['locator'])
            if ORIGINALITY_CLAIM.search(row['research_difference']):
                raise ValueError('比较记录仅能描述当前范围内的具体差异')
            if row['relation']=='distinct':
                position=row['prediction_index']
                if (row['increment']=='undetermined' or position is None or position>=len(predictions) or
                    normalized_text(row['prior_method'])!=normalized_text(predictions[position]['control'])):
                    raise ValueError('拟议差异须选择增量类型，并用同一预测的对照复现已有做法')
            elif row['prediction_index'] is not None or row['increment']!='undetermined':
                raise ValueError('同一方法的重合记录不登记新增预测')
            row['evidence']={**anchor,'publication_key':key,'location_text':reference,'source_sha256':source['sha256'],
                             'publication_identity':match,'identity_input':identity_input}

    def revise_study(self,project,cid,body):
        with self.lab.tx():
            candidate=self.candidate(project,cid)
            if not candidate.get('transfer_sha256') or candidate['transfer_sha256']!=body['expected_mapping_sha256'] or (
                candidate['frame_id']!=self.frame(project)['id']
            ):
                raise ValueError('映射或问题结构已更新，请重新打开验证方案')
            versions=self._saved_study_versions(project,cid)
            current=versions[0]['version'] if versions else 0
            if current!=body['expected_version']:
                raise ValueError('验证方案已更新，请重新打开')
            if normalized_text(body['hypothesis'])==normalized_text(body['competing_hypothesis']):
                raise ValueError('主假设和竞争解释必须可区分')
            components={entry['id'] for entry in (candidate.get('composition') or {}).get('components',[])}
            if components!=set(body['joint_component_ids']) or len(components)!=len(body['joint_component_ids']):
                raise ValueError('组合的验证方案需明确覆盖每一个组件')
            self.check_composition_access(project,candidate)
            compile_joint_design(candidate.get('composition'),body.get('joint_design'),body['predictions'])
            if trial:=body.get('trial_specification'):
                if (trial['prediction_index']>=len(body['predictions']) or not trial['unit'].strip() or (
                    components and (not body.get('joint_design') or body['joint_design']['prediction_index']!=trial['prediction_index'])
                )):
                    raise ValueError('试次测量须使用冻结方案的有效预测和单位')
            prior=candidate.get('prior_work') or {}
            prior_ids={entry['source_id'] for entry in prior.get('matrix',[]) if entry.get('anchor')}
            allowed=candidate_source_ids(candidate)|prior_ids
            excluded=self.excluded_evidence(project)
            plan={key:value for key,value in body.items() if not key.startswith('expected_')}
            if not plan.get('prior_contrasts'):
                plan.pop('prior_contrasts',None)
            else:
                if body['purpose']!='new_exploration':
                    raise ValueError('已知案例重建使用独立声明')
                self._prior_contrasts(project,candidate,plan['prior_contrasts'],plan['predictions'])
            for prediction in plan['predictions']:
                anchor=prediction['anchor']
                external=prediction['source_scope']=='discovery_source'
                discovery_id=candidate['discovery_id'] if external else None
                if external and (anchor['source_id'] not in allowed or anchor['locator']!='abstract'):
                    raise ValueError('预测需要引用当前候选关联的摘要或本机证据')
                key,locations=self.evidence_reference(project,anchor['source_id'],discovery_id)
                quote=normalized_text(anchor['quote'])
                text=locations.get(anchor['locator'],'')
                if key in excluded or not quote or quote not in normalized_text(text):
                    raise ValueError('证据原文未在有效来源的指定位置找到')
                if magnitude:=prediction.get('magnitude'):
                    quantities={Decimal(token) for token in re.findall(r'(?<![\w.])[+-]?\d+(?:\.\d+)?(?:e[+-]?\d{1,4})?(?!\w)',quote)}
                    bounds=[Decimal(str(magnitude[key])) for key in ('low','high')]
                    unit=normalized_text(magnitude['unit'])
                    if bounds[0]>bounds[1] or any(value not in quantities for value in bounds) or unit not in quote:
                        raise ValueError('数量级上下限和单位需明确出现在所选引文中')
                reading_scope='abstract_only' if external else 'local_fulltext'
                if not external and self.source(project,anchor['source_id'])['nature'] in ('bibliographic_metadata','synthetic_demo'):
                    raise ValueError('预测依据需要实际材料，书目和合成示例仅供参考')
                prediction['anchor']={**anchor,'source_key':key,'reading_scope':reading_scope,
                    'discovery_id':discovery_id,'source_text_sha256':digest(text),'basis':'local_researcher_quote'}
            if body['purpose']=='known_reconstruction' and not any(item['source_scope']=='discovery_source' and
                    item['anchor']['source_id']==body['reconstruction_source_id'] and item['anchor']['source_id'] in (prior_ids|set(candidate['proposal']['prior_work_ids']))
                    for item in plan['predictions']):
                raise ValueError('重建已知案例需定位对应的公开工作')
            seq=current+1
            self.db.execute('INSERT INTO research_study_versions VALUES (?,?,?,?,?,?,?)',(project,cid,seq,
                candidate['transfer_sha256'],canonical(plan),digest(plan),time.time()))
            self.event(project,'study.revised',{'candidate_id':cid,'version':seq,'mapping_sha256':candidate['transfer_sha256']})
        return self.study_workspace(project,cid)
