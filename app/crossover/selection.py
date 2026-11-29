"""Candidate comparison and decision receipts, independent of execution."""
import json
import time

from pydantic import Field, model_validator

from app.crossover.increment import increment_verdict
from app.crossover.trial_result import trial_maturity
from app.schemas import StrictModel
from app.serialization import canonical, digest


RUBRIC='research_selection_v1'
AXES=('structure','increment','testability','cost')
DEFAULT_WEIGHTS={'structure':3,'increment':3,'testability':3,'cost':1}
RUBRIC_ANCHORS={
    'structure':['表面联想或只列部分角色','逐项标出角色、关系和变换','关键对应有领域评议支持','独立目标条件下重复支持'],
    'increment':['初步差异或组合想法','有定位的拟议差异与影响','近期工作和最小验证支持差异','独立重复和边界有记录'],
    'testability':['实验提纲','对照、观测、反驳和资源齐全','最小试次可区分解释','独立人员按方案可复核'],
    'cost':['仅列资源类别','已登记时间、资源、机会成本和停止线','关键资源有试次数据','经多批任务及压力校验'],
}


class RankingWeights(StrictModel):
    expected_version: int = Field(ge=1)
    structure: int = Field(ge=0,le=10)
    increment: int = Field(ge=0,le=10)
    testability: int = Field(ge=0,le=10)
    cost: int = Field(ge=0,le=10)
    reason: str = Field(min_length=2,max_length=1200)

    @model_validator(mode='after')
    def validate_sum(self):
        if not any(getattr(self,key) for key in AXES):
            raise ValueError('至少一项排序权重必须大于零')
        return self


def decision_rules(candidate):
    active=candidate.get('origin')=='active_discovery'
    result={f'DN{i:02d}':'unknown' for i in range(9)}
    if active:
        judgment=candidate.get('judgment') or {}
        transfer=candidate.get('transfer_assessment') or {}
        closure=judgment.get('mapping_closure')
        if closure:
            result['DN00']='met' if closure['accepted'] else 'not_met'
        result.update(transfer.get('rules',{}))
        if transfer.get('action')=='blocked' and 'not_met' not in result.values():
            result['DN04']='not_met'
        study=candidate.get('study') or {}
        if study.get('state')=='ready_for_comparison':result['DN05']='met'
        increment_review=transfer.get('methods',{}).get('increment_review',{})
        increment=increment_review.get('status')
        result['DN06']=increment_verdict(study,increment_review)
        if (study.get('purpose')=='known_reconstruction' and result['DN05']=='met' and result['DN06']!='not_met'
            and (not candidate.get('composition') or increment=='met')):
            result['DN06']='met'
    else:
        result.update({key:value for key,value in candidate.get('gates',{}).get('results',{}).items() if key in result})
    # Authority values are resolved independently from the candidate payload.
    result['DN07']='unknown';result['DN08']='unknown'
    return result


def score_candidate(candidate, version):
    rules=decision_rules(candidate)
    formal=[rules[f'DN{i:02d}'] for i in range(7)]
    gate='blocked' if 'not_met' in formal else 'needs_evidence' if 'unknown' in formal else 'needs_review'
    study=candidate.get('study') or {}
    prior=candidate.get('prior_work') or {}
    judgment=candidate.get('judgment') or {}
    raw=candidate.get('proposal') or {}
    mapped=bool(candidate.get('mapping'))
    complete=mapped and (not raw or bool(raw.get('relations')))
    structure=2 if complete else 1 if mapped else None
    increment=2 if any(row.get('assessment')=='tentative_difference' and row.get('anchor') for row in prior.get('matrix',[])) else 1 if raw else None
    if prior.get('state')=='overlap_to_verify' and study.get('purpose')!='known_reconstruction':increment=1
    if (study.get('increment_comparison') or {}).get('state')=='documented_difference':
        increment=2
    testability=2 if study.get('state')=='ready_for_comparison' else 1 if raw.get('experiment') else None
    plan=study.get('plan') or {}
    effort=plan.get('effort')
    cost=2 if effort else 1 if plan.get('resources') or (raw.get('experiment') or {}).get('resources') else None
    anchors={'structure':{'level':structure,'basis':'mapped_roles_and_edges' if complete else 'mapping_only' if mapped else 'missing'},
             'increment':{'level':increment,'basis':'anchored_difference' if increment==2 else 'proposed_difference' if raw else 'missing'},
             'testability':{'level':testability,'basis':'observable_contrast_and_resources' if testability==2 else 'experiment_outline' if testability else 'missing'},
             'cost':{'level':cost,'basis':'declared_resources_and_stop_rule' if effort else 'resource_category' if cost else 'missing'}}
    suggestion='reject' if gate=='blocked' else 'needs_evidence' if gate=='needs_evidence' else 'adopt'
    if gate=='needs_evidence' and 'not_met' in (study.get('availability') or {}).values():suggestion='park'
    return {'rubric':RUBRIC,'weight_version':version['version'],'weights':version['weights'],'rules':rules,
            'gate':gate,'advice':suggestion,'decision_scope':'exploration_only','auto_execute':False,
            'anchors':anchors,**weighted_anchors(anchors,version['weights']),
            'uncertainties':[key for key,value in rules.items() if value=='unknown'],
            'traceability_priority':judgment.get('priority')}


def weighted_anchors(anchors, weights):
    applicable=[(anchors[key]['level'],weights[key]) for key in AXES if anchors[key]['level'] is not None and weights[key]>0]
    coverage=sum(weight for _,weight in applicable)
    score=round(sum(level*weight for level,weight in applicable)/coverage,3) if coverage else None
    return {'weighted_coverage':coverage,'weighted_score':score}


def rank_for_comparison(items):
    order={'manual_authorized':0,'needs_review':1,'needs_evidence':2,'blocked':3}
    return sorted(items,key=lambda item:(order[item['assessment']['gate']],-item['assessment']['weighted_coverage'],
        -(item['assessment']['weighted_score'] or 0)))


class SelectionWorkspace:
    def init_selection_workspace(self):
        self.db.executescript('''CREATE TABLE IF NOT EXISTS research_ranking_versions(
            project TEXT NOT NULL,version INTEGER NOT NULL,payload TEXT NOT NULL,sha256 TEXT NOT NULL,
            created REAL NOT NULL,PRIMARY KEY(project,version));''')

    def ranking_versions(self,project):
        self.project(project)
        result=[]
        for row in self.db.execute('SELECT * FROM research_ranking_versions WHERE project=? ORDER BY version DESC',(project,)):
            payload=json.loads(row['payload'])
            if digest(payload)!=row['sha256']:raise ValueError('排序权重指纹异常')
            result.append({'version':row['version'],'created':row['created'],'sha256':row['sha256'],**payload})
        defaults={'weights':DEFAULT_WEIGHTS,'reason':''}
        return result+[{'version':1,'created':None,'sha256':digest(defaults),**defaults}]

    def update_ranking(self,project,change):
        with self.lab.tx():
            current=self.ranking_versions(project)[0]
            if current['version']!=change['expected_version']:
                raise ValueError('排序权重已更新，请重新打开')
            body={'weights':{key:change[key] for key in AXES},'reason':change['reason']}
            revision=1+current['version']
            self.db.execute('INSERT INTO research_ranking_versions VALUES (?,?,?,?,?)',
                             (project,revision,canonical(body),digest(body),time.time()))
            self.event(project,'ranking.versioned',{'version':revision,'sha256':digest(body)})
        return self.ranking_versions(project)

    def compare_candidates(self,project,discovery_id=None):
        weights=self.ranking_versions(project)
        if discovery_id:
            run=self.discovery(project,discovery_id)
            candidates=[self.candidate(project,cid) for cid in (run['result'] or {}).get('published_candidate_ids',[])]
        else:
            candidates=self.candidates(project)
        items=[{'id':c['id'],'title':c['mechanism']['title'],'decision':c['decision'],
                'assessment':self.selection_assessment(project,c,weights[0])} for c in candidates]
        return {'ranking':weights[0],'history':weights,'items':rank_for_comparison(items),'rubric_anchors':RUBRIC_ANCHORS}

    def selection_assessment(self,project,candidate,weights=None):
        state=score_candidate(candidate,weights or self.ranking_versions(project)[0])
        if candidate.get('discovery_id'):
            try:self.check_transfer_source_access(project,candidate)
            except ValueError:
                state['rules']['DN01']='not_met';state['gate']='blocked';state['advice']='reject'
        if negative:=self.matching_negative(project,candidate):
            state['gate']='blocked';state['advice']='reject';state['negative_match']=negative
        if linked:=candidate.get('linked_negative_repeat'):
            state['linked_negative_repeat']=linked
            if state['gate']!='blocked':
                state['advice']='needs_evidence'
        if candidate.get('origin')=='active_discovery':
            authority=self.authority_summary(project,candidate)
            state['rules'].update(DN07=authority['DN07'],DN08=authority['DN08'])
            state['uncertainties']=[key for key,value in state['rules'].items() if value=='unknown']
            state['manual_authorization_id']=authority['authorization_id']
            if authority['DN07']=='not_met':state['gate']='blocked';state['advice']='reject'
            if authority['DN07']=='met' and state['rules']['DN02']=='met':
                state['anchors']['structure']={'level':3,'basis':'reviewed_structural_correspondence'}
            if candidate.get('trial_state_key'):
                trials=self.trial_records(project,candidate['id'])
                comparison=(candidate.get('study') or {}).get('increment_comparison')
                used_predictions={row['prediction_index'] for row in comparison['rows'] if row['status']=='testable_difference'} if comparison else None
                improvements=trial_maturity(trials,authority['scope_sha256'],state['anchors'],state['rules'],
                                            increment_predictions=used_predictions)
                state['anchors'].update(improvements)
            state.update(weighted_anchors(state['anchors'],state['weights']))
            if authority['manual_validation'] and state['gate']!='blocked':
                state['gate']='manual_authorized';state['decision_scope']='manual_validation'
        return state

    def last_decision_receipt(self,project,cid):
        row=self.db.execute('''SELECT seq,detail,created FROM research_events WHERE project=?
          AND kind='candidate.decided' AND json_extract(detail,'$.candidate_id')=? ORDER BY seq DESC LIMIT 1''',(project,cid)).fetchone()
        return {'id':row['seq'],'time':row['created'],**json.loads(row['detail'])} if row else None
