"""Version-bound signed domain decisions and separate manual validation grants."""
import json
import time
import uuid
from typing import Literal

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import Field

from app.crossover.selection import decision_rules
from app.evidence import normalized_text
from app.schemas import StrictModel
from app.serialization import canonical, digest


PROTOCOL='hyper-science-domain-review-v1'
FORMAL_RULES=tuple(f'DN{i:02d}' for i in range(7))


class ReviewerRegistration(StrictModel):
    name: str = Field(min_length=2,max_length=160)
    expertise: str = Field(min_length=3,max_length=360)
    public_key: str = Field(pattern=r'^[a-fA-F0-9]{64}$')
    verified_identity: Literal[True]


class ChangeAuthority(StrictModel):
    reason: str = Field(min_length=4,max_length=1200)


class ReviewRequest(StrictModel):
    reviewer_id: str = Field(pattern=r'^[a-f0-9]{32}$')
    verdict: Literal['met','not_met']
    conflict_free: bool
    reason: str = Field(min_length=8,max_length=1800)
    source_id: str = Field(min_length=1,max_length=80)
    locator: str = Field(min_length=1,max_length=240)
    quote: str = Field(min_length=8,max_length=3000)


class ReviewSignature(StrictModel):
    request_id: str = Field(pattern=r'^[a-f0-9]{32}$')
    signature: str = Field(pattern=r'^[a-fA-F0-9]{128}$')


class ManualAuthorization(StrictModel):
    expected_scope: str = Field(pattern=r'^[a-f0-9]{64}$')
    maximum_hours: float = Field(gt=0,le=100000)
    valid_for_days: int = Field(ge=1,le=365)
    reason: str = Field(min_length=8,max_length=1800)
    confirm_manual_validation: Literal[True]


class AuthorityWorkspace:
    def init_authority_workspace(self):
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS research_reviewers(
            project TEXT NOT NULL,id TEXT NOT NULL,pubkey TEXT NOT NULL,name TEXT NOT NULL,expertise TEXT NOT NULL,
            created REAL NOT NULL,revoked REAL,PRIMARY KEY(project,id),UNIQUE(project,pubkey));
        CREATE TABLE IF NOT EXISTS research_domain_reviews(
            project TEXT NOT NULL,candidate TEXT NOT NULL,id TEXT NOT NULL,reviewer TEXT NOT NULL,
            scope TEXT NOT NULL,payload TEXT NOT NULL,sha256 TEXT NOT NULL,created REAL NOT NULL,
            signature TEXT,signed REAL,PRIMARY KEY(project,id));
        CREATE INDEX IF NOT EXISTS research_domain_review_scope ON research_domain_reviews(project,candidate,scope);
        CREATE TABLE IF NOT EXISTS research_manual_authorizations(
            project TEXT NOT NULL,candidate TEXT NOT NULL,id TEXT NOT NULL,scope TEXT NOT NULL,
            payload TEXT NOT NULL,sha256 TEXT NOT NULL,created REAL NOT NULL,expires REAL NOT NULL,revoked REAL,
            PRIMARY KEY(project,id));
        CREATE INDEX IF NOT EXISTS research_manual_authority_scope ON research_manual_authorizations(project,candidate,scope);
        ''')

    def reviewers(self,project):
        self.project(project)
        return [dict(row) for row in self.db.execute('SELECT id,pubkey,name,expertise,created,revoked FROM research_reviewers WHERE project=? ORDER BY created DESC',(project,))]

    def register_reviewer(self,project,data):
        self.project(project)
        key=data['public_key'].lower()
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(key))
        identifier=uuid.uuid4().hex
        with self.lab.tx():
            if self.db.execute('SELECT 1 FROM research_reviewers WHERE project=? AND pubkey=?',(project,key)).fetchone():
                raise ValueError('此签署公钥已在本课题登记')
            self.db.execute('INSERT INTO research_reviewers VALUES (?,?,?,?,?,?,NULL)',(project,identifier,key,data['name'],data['expertise'],time.time()))
            self.event(project,'reviewer.registered',{'reviewer_id':identifier,'identity_basis':'local_owner_attested'})
        return self.reviewers(project)

    def revoke_reviewer(self,project,reviewer,reason):
        self.project(project)
        with self.lab.tx():
            changed=self.db.execute('UPDATE research_reviewers SET revoked=? WHERE project=? AND id=? AND revoked IS NULL',
                                    (time.time(),project,reviewer)).rowcount
            if not changed:raise ValueError('签署者不存在或已撤销')
            self.event(project,'reviewer.revoked',{'reviewer_id':reviewer,'reason':reason})
        return self.reviewers(project)

    def _authority_scope(self,project,candidate):
        plan=(candidate.get('study') or {}).get('plan')
        frame=self.frame(project)
        if not plan or candidate.get('origin')!='active_discovery' or candidate['frame_id']!=frame['id']:
            return None
        if self.matching_negative(project,candidate,frame):
            return None
        try:
            self.check_transfer_source_access(project,candidate)
            self.check_composition_access(project,candidate)
        except ValueError:
            return None
        rules=decision_rules(candidate)
        if rules['DN05']!='met':return None
        return {'project_id':project,'candidate_id':candidate['id'],'frame_id':candidate['frame_id'],
                'mapping_sha256':candidate['transfer_sha256'],'study_sha256':plan['sha256'],
                'transfer_state_key':candidate.get('transfer_state_key'),
                'formal_rules':{key:rules[key] for key in FORMAL_RULES},'action_scope':'manual_validation'}

    def _authority_rows(self,project,cid):
        return self.db.execute('''SELECT r.*,p.name AS reviewer_name,p.expertise,p.pubkey,p.revoked
            FROM research_domain_reviews r JOIN research_reviewers p ON p.project=r.project AND p.id=r.reviewer
            WHERE r.project=? AND r.candidate=? ORDER BY r.created DESC,r.id''',(project,cid)).fetchall()

    @staticmethod
    def _checked_payload(row):
        payload=json.loads(row['payload'])
        if digest(payload)!=row['sha256']:raise ValueError('评议或授权记录指纹不一致')
        return payload

    def authority_summary(self,project,candidate):
        scope=self._authority_scope(project,candidate)
        empty={'DN07':'unknown','DN08':'unknown','manual_validation':False,'scope_sha256':None,'review_ids':[],'authorization_id':None}
        if not scope:return empty
        key=digest(scope)
        states={}
        excluded=self.excluded_evidence(project)
        for row in reversed(self._authority_rows(project,candidate['id'])):
            if row['scope']!=key or not row['signature'] or row['revoked']:continue
            payload=self._checked_payload(row)
            if payload['evidence']['source_key'] in excluded or not payload['conflict_free']:continue
            try:Ed25519PublicKey.from_public_bytes(bytes.fromhex(row['pubkey'])).verify(bytes.fromhex(row['signature']),row['payload'].encode('utf-8'))
            except (InvalidSignature,ValueError):continue
            states[row['reviewer']]=(payload['verdict'],row['id'])
        used=sorted(item[1] for item in states.values())
        verdicts={item[0] for item in states.values()}
        domain='not_met' if 'not_met' in verdicts else 'met' if 'met' in verdicts else 'unknown'
        receipt=self.last_decision_receipt(project,candidate['id'])
        ready=domain=='met' and all(value=='met' for value in scope['formal_rules'].values())
        permission=None
        if ready and receipt and candidate['decision']=='adopt':
            for row in self.db.execute('''SELECT * FROM research_manual_authorizations WHERE project=? AND candidate=?
                AND scope=? AND revoked IS NULL AND expires>? ORDER BY created DESC''',(project,candidate['id'],key,time.time())):
                grant=self._checked_payload(row)
                if grant['decision_id']==receipt['id'] and grant['review_ids']==used:
                    permission=row['id'];break
        return {**empty,'DN07':domain,'DN08':'met' if permission else 'unknown','manual_validation':bool(permission),
                'scope_sha256':key,'review_ids':used,'authorization_id':permission}

    def authority_workspace(self,project,cid):
        candidate=self.candidate(project,cid)
        scope=self._authority_scope(project,candidate)
        summary=self.authority_summary(project,candidate)
        excluded=self.excluded_evidence(project)
        reviews=[]
        for row in self._authority_rows(project,cid):
            payload=self._checked_payload(row)
            reviews.append({'id':row['id'],'reviewer_name':row['reviewer_name'],'expertise':row['expertise'],
                            'signed':row['signed'],'payload':payload,'canonical_payload':row['payload'],
                            'sha256':row['sha256'],'revoked_reviewer':bool(row['revoked']),
                            'current_scope':row['scope']==summary['scope_sha256'] and payload['evidence']['source_key'] not in excluded})
        grants=[{'id':row['id'],'created':row['created'],'expires':row['expires'],'revoked':row['revoked'],**self._checked_payload(row)}
                for row in self.db.execute('SELECT * FROM research_manual_authorizations WHERE project=? AND candidate=? ORDER BY created DESC',(project,cid))]
        return {'scope':scope,'summary':summary,'reviews':reviews,'authorizations':grants,
                'reviewers':self.reviewers(project),'selected':candidate['decision']=='adopt'}

    def prepare_domain_review(self,project,cid,body):
        with self.lab.tx():
            candidate=self.candidate(project,cid)
            scope=self._authority_scope(project,candidate)
            if not scope:raise ValueError('请先冻结可比较的当前验证方案')
            reviewer=self.db.execute('SELECT id FROM research_reviewers WHERE project=? AND id=? AND revoked IS NULL',(project,body['reviewer_id'])).fetchone()
            if not reviewer:raise ValueError('请选择本课题已登记的有效签署者')
            key,locations=self.evidence_reference(project,body['source_id'],None)
            source=self.source(project,body['source_id'])
            quote=normalized_text(body['quote'])
            if source['nature'] in ('synthetic_demo','bibliographic_metadata') or not quote or key in self.excluded_evidence(project) or (
                quote not in normalized_text(locations.get(body['locator'],''))
            ):
                raise ValueError('领域评议需绑定有效材料的准确位置')
            request_id=uuid.uuid4().hex
            payload={'protocol':PROTOCOL,'request_id':request_id,'scope':scope,'reviewer_id':reviewer['id'],
                'verdict':body['verdict'],'conflict_free':body['conflict_free'],'reason':body['reason'],
                'evidence':{**{field:body[field] for field in ('source_id','locator','quote')},'source_key':key}}
            self.db.execute('''INSERT INTO research_domain_reviews(project,candidate,id,reviewer,scope,payload,sha256,created)
                VALUES (?,?,?,?,?,?,?,?)''',(project,cid,request_id,reviewer['id'],digest(scope),canonical(payload),digest(payload),time.time()))
            self.event(project,'domain_review.prepared',{'candidate_id':cid,'review_id':request_id,'scope':digest(scope)})
        return self.authority_workspace(project,cid)

    def accept_domain_signature(self,project,cid,body):
        with self.lab.tx():
            candidate=self.candidate(project,cid)
            scope=self._authority_scope(project,candidate)
            row=next((item for item in self._authority_rows(project,cid) if item['id']==body['request_id']),None)
            if not row or not scope or row['scope']!=digest(scope) or row['revoked'] or row['signature']:
                raise ValueError('待签评议已失效、已签署或不属于当前方案')
            payload=self._checked_payload(row)
            if payload['evidence']['source_key'] in self.excluded_evidence(project):raise ValueError('评议依据已排除')
            try:Ed25519PublicKey.from_public_bytes(bytes.fromhex(row['pubkey'])).verify(bytes.fromhex(body['signature']),row['payload'].encode('utf-8'))
            except (InvalidSignature,ValueError) as exc:raise ValueError('领域评议签名校验失败') from exc
            self.db.execute('UPDATE research_domain_reviews SET signature=?,signed=? WHERE project=? AND id=?',
                            (body['signature'],time.time(),project,row['id']))
            self.event(project,'domain_review.signed',{'candidate_id':cid,'review_id':row['id'],'scope':row['scope']})
        return self.authority_workspace(project,cid)

    def authorize_manual(self,project,cid,body):
        with self.lab.tx():
            candidate=self.candidate(project,cid)
            scope=self._authority_scope(project,candidate)
            authority=self.authority_summary(project,candidate)
            decision=self.last_decision_receipt(project,cid)
            effort=((candidate.get('study') or {}).get('plan') or {}).get('effort')
            if not scope or body['expected_scope']!=authority['scope_sha256'] or authority['DN07']!='met' or not all(
                value=='met' for value in scope['formal_rules'].values()
            ) or candidate['decision']!='adopt' or not decision:
                raise ValueError('当前映射、方案、领域签署与研究选择需分别满足')
            if authority['manual_validation']:raise ValueError('当前方案已有有效的人工验证授权')
            if not effort or body['maximum_hours']>effort['hours']:raise ValueError('授权时数须受已冻结的验证资源和停止线约束')
            now=time.time();identifier=uuid.uuid4().hex
            payload={'action_scope':'manual_validation','decision_id':decision['id'],'review_ids':authority['review_ids'],
                     'maximum_hours':body['maximum_hours'],'stop_rule':effort['stop_rule'],'reason':body['reason'],
                     'issued_by':'local-researcher','study_sha256':scope['study_sha256']}
            self.db.execute('INSERT INTO research_manual_authorizations VALUES (?,?,?,?,?,?,?,?,NULL)',
                (project,cid,identifier,digest(scope),canonical(payload),digest(payload),now,now+86400*body['valid_for_days']))
            self.event(project,'manual_validation.authorized',{'candidate_id':cid,'authorization_id':identifier})
        return self.authority_workspace(project,cid)

    def revoke_manual(self,project,cid,identifier,reason):
        self.candidate(project,cid)
        with self.lab.tx():
            row=self.db.execute('UPDATE research_manual_authorizations SET revoked=? WHERE project=? AND candidate=? AND id=? AND revoked IS NULL',
                                (time.time(),project,cid,identifier)).rowcount
            if not row:raise ValueError('人工验证授权不存在或已经撤销')
            self.event(project,'manual_validation.revoked',{'candidate_id':cid,'authorization_id':identifier,'reason':reason})
        return self.authority_workspace(project,cid)
