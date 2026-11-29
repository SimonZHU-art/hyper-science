"""Versioned conditions on a confirmed problem structure."""
import json
import time
import uuid
from typing import Annotated, Literal

from pint.errors import PintError
from pydantic import Field

from app.crossover.boundaries import UREG, condition_measurement
from app.evidence import local_source_key, normalized_text
from app.schemas import FrameEvidence, StrictModel
from app.serialization import canonical, digest


class ConditionDeclaration(StrictModel):
    label: str = Field(min_length=4,max_length=500)
    check: Literal['necessary_conditions','scale','boundary','conservation_or_identification','measurement']
    minimum_evidence: str = Field(min_length=4,max_length=1000)
    role_id: str | None = Field(default=None,pattern=r'^[A-Za-z0-9_-]{1,50}$')


class RequiredFact(ConditionDeclaration):
    kind: Literal['fact']
    expected: Literal['present','absent']


class RequiredRange(ConditionDeclaration):
    kind: Literal['range']
    minimum: float = Field(strict=True,ge=-1e100,le=1e100)
    maximum: float = Field(strict=True,ge=-1e100,le=1e100)
    unit: str = Field(min_length=1,max_length=100)


class ConditionChange(StrictModel):
    expected_version: int = Field(ge=0)
    reason: str = Field(min_length=4,max_length=1000)


class AddCondition(ConditionChange):
    rule: Annotated[RequiredFact | RequiredRange,Field(discriminator='kind')]


class ConditionObservation(ConditionChange):
    value: Literal['present','absent'] | None = None
    evidence: FrameEvidence


class BoundaryWorkspace:
    def init_boundary_workspace(self):
        self.db.execute('''CREATE TABLE IF NOT EXISTS research_condition_profiles(
            project TEXT NOT NULL, frame TEXT NOT NULL, version INTEGER NOT NULL,
            payload TEXT NOT NULL, sha256 TEXT NOT NULL, created REAL NOT NULL,
            PRIMARY KEY(project,frame,version)
        )''')

    def _condition_profile_rows(self, project, frame_id):
        return self.db.execute('''SELECT version,payload,sha256,created FROM research_condition_profiles
            WHERE project=? AND frame=? ORDER BY version DESC''',(project,frame_id))

    @staticmethod
    def _condition_row(row):
        body=json.loads(row['payload'])
        sha=digest([row['version'],body])
        if sha!=row['sha256']:
            raise ValueError('适用条件规则指纹异常')
        return {'version':row['version'],'created':row['created'],'sha256':sha,**body}

    def condition_profile(self, project, frame_id):
        row=self._condition_profile_rows(project,frame_id).fetchone()
        return self._condition_row(row) if row else None

    def boundary_workspace(self, project, frame_id, version=None):
        frame=self.frame(project,frame_id)
        history=[dict(row) for row in self.db.execute('''SELECT version,sha256,created,
            json_extract(payload,'$.reason') AS reason,json_extract(payload,'$.changed_rule') AS changed_rule
            FROM research_condition_profiles WHERE project=? AND frame=? ORDER BY version DESC''',(project,frame_id))]
        selected=history[0]['version'] if history and version is None else version
        row=self.db.execute('''SELECT version,payload,sha256,created FROM research_condition_profiles
            WHERE project=? AND frame=? AND version=?''',(project,frame_id,selected)).fetchone()
        if version is not None and row is None:
            raise KeyError('该结构不存在此适用条件版本')
        profile=self._condition_row(row) if row else None
        return {'frame_id':frame_id,'frame_version':frame['version'],'domain':frame['domain'],
                'editable':version is None and frame['confirmed'] and self.frame(project)['id']==frame_id,
                'current':profile,'history':history,
                'exclusions':self.condition_exclusions(project,profile)}

    def condition_exclusions(self, project, profile):
        observed={row['observation']['evidence']['source_key'] for row in (profile or {}).get('rules',[])
                  if row.get('observation')}
        return sorted(observed.intersection(self.excluded_evidence(project))) if observed else []

    def _condition_update_state(self, project, frame_id, expected):
        frame=self.frame(project)
        if frame['id']!=frame_id or not frame['confirmed']:
            raise ValueError('请在当前已确认的问题结构登记适用条件')
        profile=self.condition_profile(project,frame_id)
        if expected!=(profile['version'] if profile else 0):
            raise ValueError('适用条件规则已更新，请重新打开后再保存')
        return frame, (profile['rules'] if profile else [])

    def _save_condition_profile(self, project, frame, version, rules, reason, changed_rule):
        body={'frame_id':frame['id'],'frame_version':frame['version'],'domain':frame['domain'],
              'rules':rules,'reason':reason,'changed_rule':changed_rule,'actor':'local-researcher'}
        sha=digest([version,body])
        self.db.execute('INSERT INTO research_condition_profiles VALUES (?,?,?,?,?,?)',
            (project,frame['id'],version,canonical(body),sha,time.time()))
        self.event(project,'boundary.conditions_versioned',{'frame_id':frame['id'],'version':version,'sha256':sha,
                   'rule_id':changed_rule})

    def add_condition_rule(self, project, frame_id, data):
        with self.lab.tx():
            frame,rules=self._condition_update_state(project,frame_id,data['expected_version'])
            rule=data['rule']
            scoped=rule['role_id']
            if scoped and not any(row['id']==scoped and row.get('target_term') for row in frame.get('review_items',[])):
                raise ValueError('条件须绑定到当前结构中已登记的目标角色')
            if len(rules)>=30:
                raise ValueError('每个结构版本最多登记 30 条适用条件')
            if any(rule['role_id']==row['role_id'] and normalized_text(rule['label'])==normalized_text(row['label']) for row in rules):
                raise ValueError('该角色已登记同名适用条件')
            if rule['kind']=='range':
                if rule['minimum']>rule['maximum']:
                    raise ValueError('范围下限不能大于上限')
                try:
                    UREG.Unit(rule['unit'])
                except (PintError,ValueError,ArithmeticError) as exc:
                    raise ValueError('规则单位无法识别') from exc
            identifier=uuid.uuid4().hex
            self._save_condition_profile(project,frame,data['expected_version']+1,
                [*rules,{**rule,'id':identifier,'observation':None}],data['reason'],identifier)
        return self.boundary_workspace(project,frame_id)

    def observe_condition_rule(self, project, frame_id, rule_id, data):
        with self.lab.tx():
            frame,rules=self._condition_update_state(project,frame_id,data['expected_version'])
            rule=next((row for row in rules if row['id']==rule_id),None)
            if rule is None:
                raise KeyError('当前结构没有这条适用条件')
            evidence=data['evidence']
            source=self.source(project,evidence['source_id'])
            source_key=local_source_key(source)
            text=next((item['text'] for item in source['pages'] if item['locator']==evidence['locator']),'')
            quote=evidence['quote']
            offset=text.find(quote)
            if source['nature'] in ('bibliographic_metadata','synthetic_demo') or source_key in self.excluded_evidence(project):
                raise ValueError('请引用当前可用的授权原文或研究观测')
            if offset<0:
                raise ValueError('证据原文未在有效来源的指定位置找到')
            if rule['kind']=='range':
                if data['value'] is not None:
                    raise ValueError('范围规则从引文读取测量值')
                condition_measurement(quote,rule['unit'])
            elif data['value'] is None:
                raise ValueError('请记录原文支持的条件事实')
            if previous:=rule.get('observation'):
                anchor=previous['evidence']
                if (source_key,normalized_text(quote))==(anchor['source_key'],normalized_text(anchor['quote'])):
                    raise ValueError('更新条件观察须引用新证据')
            excerpt=text[max(0,offset-200):offset+len(quote)+200]
            observation={'value':data['value'],'reason':data['reason'],
                         'evidence':{**evidence,'source_name':source['name'],'source_key':source_key,
                                     'source_sha256':source['sha256'],'location_sha256':digest(text),
                                     'excerpt':excerpt,'excerpt_sha256':digest(excerpt)}}
            self._save_condition_profile(project,frame,data['expected_version']+1,
                [{**row,'observation':observation} if row['id']==rule_id else row for row in rules],data['reason'],rule_id)
        return self.boundary_workspace(project,frame_id)
