"""Scoped manual trial admissions, observation receipts and independent repetitions."""
from decimal import Decimal
import json
import time
import uuid
from typing import Annotated, Literal
from unicodedata import normalize

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import Field

from app.crossover.functions import unique_keys
from app.crossover.trial_result import analyze_trial
from app.evidence import local_source_key, normalized_text
from app.schemas import StrictModel
from app.serialization import canonical, digest


Identifier=Annotated[str,Field(pattern=r'^[a-f0-9]{32}$')]
Fingerprint=Annotated[str,Field(pattern=r'^[a-f0-9]{64}$')]
Observation=Annotated[float,Field(strict=True,ge=-1e100,le=1e100,allow_inf_nan=False)]
Sample=Annotated[list[Observation],Field(min_length=2,max_length=512)]
READING='hyper-science-manual-trial-v1'


class TrialAdmission(StrictModel):
    authorization_id: Identifier
    reserved_hours: float = Field(gt=0,le=100000)
    scenario: Literal['pilot','pressure','boundary','replication']
    batch: str = Field(min_length=2,max_length=100)
    operator_id: Identifier | None = None
    reference_trial_id: Identifier | None = None


class TrialUpload(StrictModel):
    source_id: Identifier


class TrialSignature(StrictModel):
    signature: str = Field(pattern=r'^[a-fA-F0-9]{128}$')


class TrialLog(StrictModel):
    protocol: Literal['hyper-science-manual-trial-v1']
    trial_id: Identifier
    study_sha256: Fingerprint
    unit: str = Field(min_length=1,max_length=80)
    groups: dict[str,Sample] = Field(min_length=2,max_length=10)
    elapsed_hours: float = Field(gt=0,le=100000)
    compute_hours: float = Field(ge=0,le=100000)
    equipment_hours: float = Field(ge=0,le=100000)
    target_context: str = Field(min_length=8,max_length=1800)
    conditions: str = Field(min_length=8,max_length=1800)
    boundary_or_constraint: str = Field(default='',max_length=1800)


def trial_setup(study):
    plan=(study or {}).get('plan') or {}
    spec=plan.get('trial_specification')
    if not spec or study['state']!='ready_for_comparison':
        return None
    primary=plan['predictions'][spec['prediction_index']]
    sides=('expected','competing','falsifier')
    if study.get('joint_plan'):
        arms=study['joint_plan']['arms']
        comparisons={arm['id']:arm['contrast'] for arm in arms if arm['contrast'] is not None}
        labels={arm['id']:(arm['protocol'] or '') for arm in arms if arm['contrast'] is not None}
    else:
        comparisons={'baseline':{key:primary[key] for key in sides}}
        labels={'baseline':primary['control']}
    return {'study_sha256':plan['sha256'],'specification':spec,'comparisons':comparisons,
            'groups':{'intervention':primary['intervention'],**labels},'observable':primary['observable']}


class TrialWorkspace:
    def init_trials(self):
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS research_trial_admissions(
          project TEXT NOT NULL,candidate TEXT NOT NULL,id TEXT NOT NULL,authorization TEXT NOT NULL,scope TEXT NOT NULL,
          payload TEXT NOT NULL,sha256 TEXT NOT NULL,created REAL NOT NULL,cancelled REAL,cancel_reason TEXT,
          PRIMARY KEY(project,id));
        CREATE INDEX IF NOT EXISTS research_trial_scope ON research_trial_admissions(project,candidate,scope);
        CREATE TABLE IF NOT EXISTS research_trial_submissions(
          project TEXT NOT NULL,id TEXT NOT NULL,payload TEXT NOT NULL,sha256 TEXT NOT NULL,
          data_sha256 TEXT NOT NULL,created REAL NOT NULL,signature TEXT,validated REAL,
          PRIMARY KEY(project,id));
        CREATE INDEX IF NOT EXISTS research_trial_data ON research_trial_submissions(project,data_sha256);
        ''')

    def _trial_admissions(self,project,cid):
        return self.db.execute('SELECT * FROM research_trial_admissions WHERE project=? AND candidate=? ORDER BY created DESC',
                               (project,cid)).fetchall()

    def _trial_admission(self,project,cid,identifier):
        row=self.db.execute('SELECT * FROM research_trial_admissions WHERE project=? AND candidate=? AND id=?',
                            (project,cid,identifier)).fetchone()
        if row is None:raise KeyError('当前候选不存在这条试次')
        return row

    def _trial_submission(self,project,identifier):
        return self.db.execute('SELECT * FROM research_trial_submissions WHERE project=? AND id=?',(project,identifier)).fetchone()

    def _trial_operator(self,project,identifier):
        return self.db.execute('SELECT * FROM research_reviewers WHERE project=? AND id=? AND revoked IS NULL',
                               (project,identifier)).fetchone()

    def _trial_record(self,row,excluded):
        project,identifier=row['project'],row['id']
        admission=self._checked_payload(row)
        result_row=self._trial_submission(project,identifier)
        result=self._checked_payload(result_row) if result_row else None
        validated=bool(result_row and result_row['validated'])
        source_valid=bool(result and result['evidence']['source_key'] not in excluded)
        operator=None
        if admission['operator_id'] and validated:
            operator=self.db.execute('SELECT * FROM research_reviewers WHERE project=? AND id=?',
                                     (project,admission['operator_id'])).fetchone()
            if not operator or operator['revoked']:
                validated=False
            else:
                try:
                    Ed25519PublicKey.from_public_bytes(bytes.fromhex(operator['pubkey'])).verify(
                        bytes.fromhex(result_row['signature']),result_row['payload'].encode('utf-8'))
                except (InvalidSignature,ValueError,TypeError):
                    validated=False
        return {'id':identifier,'created':row['created'],'authorization_id':row['authorization'],'scope_sha256':row['scope'],
                'cancelled':row['cancelled'],'cancel_reason':row['cancel_reason'],'admission':admission,'result':result,
                'statement':result_row['payload'] if result else None,'signature':result_row['signature'] if result else None,
                'operator_public_key':operator['pubkey'] if operator else None,
                'validated':validated,'source_eligible':source_valid,'record_sha256':result_row['sha256'] if result else row['sha256']}

    def trial_records(self,project,cid):
        rows=self._trial_admissions(project,cid)
        excluded=self.excluded_evidence(project) if rows else {}
        return [self._trial_record(row,excluded) for row in rows]

    def _remaining_trial_hours(self,project,cid,grant,maximum):
        used=Decimal(0)
        for row in self._trial_admissions(project,cid):
            if row['authorization']!=grant or row['cancelled']:
                continue
            receipt=self._trial_submission(project,row['id'])
            hours=(self._checked_payload(receipt)['log']['elapsed_hours'] if receipt and receipt['validated']
                   else self._checked_payload(row)['reserved_hours'])
            used+=Decimal(str(hours))
        return float(max(Decimal(0),Decimal(str(maximum))-used))

    def trial_workspace(self,project,cid):
        candidate=self.candidate(project,cid)
        authority=self.authority_summary(project,candidate)
        grant=authority['authorization_id']
        record=self.db.execute('SELECT * FROM research_manual_authorizations WHERE project=? AND id=?',(project,grant)).fetchone() if grant else None
        return {'setup':trial_setup(candidate.get('study')),'authority':authority,
                'remaining_hours':self._remaining_trial_hours(project,cid,grant,self._checked_payload(record)['maximum_hours']) if record else None,
                'operators':[{'id':row['id'],'name':row['name']} for row in self.reviewers(project) if not row['revoked']],
                'records':self.trial_records(project,cid)}

    def admit_trial(self,project,cid,body):
        with self.lab.tx():
            candidate=self.candidate(project,cid)
            authority=self.authority_summary(project,candidate)
            setup=trial_setup(candidate.get('study'))
            grant_id=body['authorization_id']
            if not setup or grant_id!=authority['authorization_id'] or not authority['manual_validation']:
                raise ValueError('启动试次前须具有当前定量方案及有效人工验证授权')
            grant=self.db.execute('SELECT * FROM research_manual_authorizations WHERE project=? AND id=?',(project,grant_id)).fetchone()
            limit=self._checked_payload(grant)['maximum_hours']
            now=time.time()
            if body['reserved_hours']>min(self._remaining_trial_hours(project,cid,grant_id,limit),(grant['expires']-now)/3600):
                raise ValueError('试次预留时间超出授权余额或期限')
            operator=body['operator_id']
            reference=body['reference_trial_id']
            chosen=self._trial_operator(project,operator) if operator else None
            if operator and not chosen:
                raise ValueError('请选择本课题有效的签署者')
            if body['scenario']=='replication':
                reviewed={row['reviewer'] for row in self._authority_rows(project,cid) if row['id'] in authority['review_ids']}
                if not chosen or not reference or operator in reviewed:
                    raise ValueError('独立重复需指定另一名签署者和已完成的原试次')
                first=self._trial_record(self._trial_admission(project,cid,reference),self.excluded_evidence(project))
                if (not first['validated'] or not first['source_eligible'] or
                    first['scope_sha256']!=authority['scope_sha256'] or first['admission']['operator_id']==operator or
                    first['admission']['scenario']=='replication'):
                    raise ValueError('独立重复须使用同方案的有效试次及不同操作者')
            elif reference:
                raise ValueError('原试次编号用于独立重复')
            if not normalized_text(body['batch']):
                raise ValueError('请登记试次批次')
            identifier=uuid.uuid4().hex
            payload={**body,'operator_name':chosen['name'] if chosen else None,'setup':setup,'authorization_expires':grant['expires']}
            self.db.execute('''INSERT INTO research_trial_admissions VALUES (?,?,?,?,?,?,?,?,NULL,NULL)''',
                (project,cid,identifier,grant_id,authority['scope_sha256'],canonical(payload),digest(payload),now))
            self.event(project,'trial.admitted',{'candidate_id':cid,'trial_id':identifier,'authorization_id':grant_id})
        return self.trial_workspace(project,cid)

    def cancel_trial(self,project,cid,identifier,reason):
        with self.lab.tx():
            row=self._trial_admission(project,cid,identifier)
            if row['cancelled'] or self._trial_submission(project,identifier):
                raise ValueError('只有未提交结果的试次可取消')
            self.db.execute('UPDATE research_trial_admissions SET cancelled=?,cancel_reason=? WHERE project=? AND id=?',
                            (time.time(),reason,project,identifier))
            self.event(project,'trial.cancelled',{'candidate_id':cid,'trial_id':identifier})
        return self.trial_workspace(project,cid)

    def attach_trial_log(self,project,cid,identifier,source_id):
        with self.lab.tx():
            row=self._trial_admission(project,cid,identifier)
            if row['cancelled'] or self._trial_submission(project,identifier):
                raise ValueError('当前试次已取消或已有观察记录')
            admission=self._checked_payload(row)
            setup=admission['setup']
            source=self.source(project,source_id,include_content=True)
            key=local_source_key(source)
            if source['mime']!='text/plain' or source['nature']!='user_provided' or key in self.excluded_evidence(project):
                raise ValueError('请选择本课题有效的原始 JSON 文本试次记录')
            try:
                log=TrialLog.model_validate(json.loads(source['content'].decode('utf-8-sig'),object_pairs_hook=unique_keys)).model_dump()
            except (ValueError,UnicodeError) as exc:
                raise ValueError('试次记录格式不匹配，请使用下载的模板') from exc
            spec=setup['specification']
            if (log['trial_id']!=identifier or log['study_sha256']!=setup['study_sha256'] or
                normalize('NFKC',log['unit'])!=normalize('NFKC',spec['unit']) or
                not all(normalized_text(log[field]) for field in ('target_context','conditions'))):
                raise ValueError('试次记录的编号、方案、测量单位或目标条件不匹配')
            if admission['scenario'] in ('pressure','boundary') and not normalized_text(log['boundary_or_constraint']):
                raise ValueError('请记录压力场景或边界条件')
            analysis=analyze_trial(spec,setup['comparisons'],log['groups'])
            data_sha=digest({key:sorted(float(v) if v else 0 for v in vals) for key,vals in log['groups'].items()})
            previous=self.db.execute('''SELECT 1 FROM research_trial_submissions s JOIN research_trial_admissions a
                ON s.project=a.project AND s.id=a.id WHERE a.project=? AND a.candidate=? AND a.scope=? AND s.data_sha256=?''',
                (project,cid,row['scope'],data_sha)).fetchone()
            grant=self.db.execute('SELECT revoked FROM research_manual_authorizations WHERE project=? AND id=?',
                                 (project,row['authorization'])).fetchone()
            completed=row['created']+3600*log['elapsed_hours']
            admitted=bool(grant and completed<=admission['authorization_expires'] and (
                grant['revoked'] is None or completed<=grant['revoked']) and log['elapsed_hours']<=admission['reserved_hours'])
            within_limits=admitted and log['compute_hours']<=spec['max_compute_hours'] and log['equipment_hours']<=spec['max_equipment_hours']
            payload={'protocol':READING,'project_id':project,'candidate_id':cid,'trial_id':identifier,'admission_sha256':row['sha256'],
                     'scope_sha256':row['scope'],'operator_id':admission['operator_id'],'log':log,'analysis':analysis,
                     'evidence':{'source_id':source_id,'source_sha256':source['sha256'],'source_key':key},
                     'within_authorization':admitted,'within_resource_limits':within_limits,'data_sha256':data_sha,
                     'reuses_observations':bool(previous)}
            now=time.time()
            self.db.execute('INSERT INTO research_trial_submissions VALUES (?,?,?,?,?,?,NULL,?)',
                (project,identifier,canonical(payload),digest(payload),data_sha,now,None if admission['operator_id'] else now))
            self.event(project,'trial.logged',{'candidate_id':cid,'trial_id':identifier,'sha256':digest(payload)})
            self.record_trial_negative(project,cid,identifier)
        return self.trial_workspace(project,cid)

    def sign_trial(self,project,cid,identifier,signature):
        with self.lab.tx():
            row=self._trial_admission(project,cid,identifier)
            submission=self._trial_submission(project,identifier)
            admission=self._checked_payload(row)
            operator=self._trial_operator(project,admission['operator_id'])
            if not submission or submission['validated'] or not operator:
                raise ValueError('试次没有可签署的记录，或签署资格已撤销')
            result=self._checked_payload(submission)
            if result['evidence']['source_key'] in self.excluded_evidence(project):
                raise ValueError('试次原始记录已排除')
            try:
                Ed25519PublicKey.from_public_bytes(bytes.fromhex(operator['pubkey'])).verify(
                    bytes.fromhex(signature),submission['payload'].encode('utf-8'))
            except (InvalidSignature,ValueError) as exc:
                raise ValueError('独立试次签名校验失败') from exc
            self.db.execute('UPDATE research_trial_submissions SET signature=?,validated=? WHERE project=? AND id=?',
                            (signature,time.time(),project,identifier))
            self.event(project,'trial.signed',{'candidate_id':cid,'trial_id':identifier,'operator_id':operator['id']})
            self.record_trial_negative(project,cid,identifier)
        return self.trial_workspace(project,cid)
