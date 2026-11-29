"""Versioned links between independently sourced mechanism cards."""
import json
import time
import uuid

from pydantic import Field

from app.crossover.decision_memory import with_failure_origin
from app.crossover.link_scope import check_link, linked_scopes, native_graph_matches
from app.evidence import normalized_text, public_source_key
from app.frame_structure import effective_frame
from app.schemas import StrictModel
from app.serialization import canonical, digest


class MechanismLink(StrictModel):
    peer_id: str = Field(pattern=r'^[a-f0-9]{32}$')
    card_version: int = Field(ge=1)
    peer_version: int = Field(ge=1)
    role_map: dict[str,str] = Field(min_length=2,max_length=12)
    scope: str = Field(min_length=5,max_length=1200)
    reason: str = Field(min_length=5,max_length=1200)


class RetireMechanismLink(StrictModel):
    reason: str = Field(min_length=5,max_length=1200)


class MechanismLinks:
    def init_mechanism_links(self):
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS research_mechanism_links(
              project TEXT NOT NULL,id TEXT NOT NULL,left_card TEXT NOT NULL,right_card TEXT NOT NULL,
              payload TEXT NOT NULL,sha256 TEXT NOT NULL,created REAL NOT NULL,
              retired REAL,retire_reason TEXT,PRIMARY KEY(project,id)
            );
            CREATE INDEX IF NOT EXISTS mechanism_link_pair
              ON research_mechanism_links(project,left_card,right_card,retired);
        ''')

    def _link_definition(self,project,card):
        graph=card['content']
        anchors=[]
        for item in card['sources']:
            if item['kind']!='public':
                continue
            result=self.discovery(project,item['discovery_id'])['result'] or {}
            native=next((row for row in result.get('native_mechanisms',[])+result.get('reference_mechanisms',[])
                         if row['native_id']==item['native_id']),None)
            source=next((row for row in result.get('sources',[]) if row['id']==item['source_id']),None)
            if (not native or not source or public_source_key(source)!=item['key']
                or not native.get('qualification',{}).get('accepted')
                or normalized_text(item['quote']) not in normalized_text(source.get('abstract',''))):
                continue
            if not native_graph_matches(native,graph):
                continue
            origin=with_failure_origin({'native_mechanism':native},source)['native_mechanism'].get('origin_fingerprint')
            if origin:
                anchor={key:item[key] for key in ('key','title','url','quote','locator','discovery_id','native_id')}
                anchors.append({**anchor,'fingerprint':origin})
        if not anchors:
            raise ValueError('请使用两张保留了已核验公开原生图的机制卡')
        return {'id':card['id'],'version':card['version'],'sha256':card['sha256'],'graph':graph,'anchors':anchors}

    def _read_link(self,row):
        payload=json.loads(row['payload'])
        if digest(payload)!=row['sha256']:
            raise ValueError('机制关联记录指纹异常')
        return {**payload,**{key:row[key] for key in ('id','sha256','created','retired','retire_reason')}}

    def _link_state(self,project,link,excluded):
        if link['retired'] is not None:
            return 'retired'
        for side in ('left','right'):
            saved=link[side]
            card=self._mechanism_owner(project,saved['id'])
            if (card['state'],card['version'],card['sha256'])!=('verified',saved['version'],saved['sha256']):
                return 'card_changed'
            if any(source['key'] in excluded for source in card['sources']):
                return 'evidence_excluded'
        return 'active'

    def mechanism_links(self,project,card_id):
        self._mechanism_owner(project,card_id)
        excluded=self.excluded_evidence(project)
        rows=self.db.execute('''SELECT * FROM research_mechanism_links WHERE project=?
            AND (left_card=? OR right_card=?) ORDER BY created DESC,id''',(project,card_id,card_id))
        links=[self._read_link(row) for row in rows]
        return [{**item,'state':self._link_state(project,item,excluded)} for item in links]

    def create_mechanism_link(self,project,card_id,body):
        peer_id=body['peer_id']
        if peer_id==card_id:
            raise ValueError('请选择另一张机制卡')
        with self.lab.tx():
            left=self._mechanism_owner(project,card_id)
            right=self._mechanism_owner(project,peer_id)
            if left['version']!=body['card_version'] or right['version']!=body['peer_version']:
                raise ValueError('机制卡版本已更新，请重新打开')
            if left['state']!='verified' or right['state']!='verified':
                raise ValueError('请先核验两张机制卡')
            check_link(left['content'],right['content'],body['role_map'])
            excluded=self.excluded_evidence(project)
            if any(item['key'] in excluded for item in left['sources']+right['sources']):
                raise ValueError('含有已排除证据的机制卡不能关联')
            a,b=self._link_definition(project,left),self._link_definition(project,right)
            if not any(i['key']!=j['key'] for i in a['anchors'] for j in b['anchors']):
                raise ValueError('请选择分别来自不同公开文献的机制卡')
            for previous in self.mechanism_links(project,card_id):
                if previous['state']=='active' and peer_id in (previous['left']['id'],previous['right']['id']):
                    raise ValueError('这两个版本已有生效的机制关联')
            payload={'left':a,'right':b,**{key:body[key] for key in ('role_map','scope','reason')}}
            identifier=uuid.uuid4().hex
            self.db.execute('INSERT INTO research_mechanism_links VALUES (?,?,?,?,?,?,?,NULL,NULL)',
                (project,identifier,card_id,peer_id,canonical(payload),digest(payload),time.time()))
            self.event(project,'mechanism.linked',{'link_id':identifier,'card_id':card_id,'peer_id':peer_id,'sha256':digest(payload)})
        return self.mechanism_links(project,card_id)

    def retire_mechanism_link(self,project,card_id,identifier,reason):
        self._mechanism_owner(project,card_id)
        with self.lab.tx():
            updated=self.db.execute('''UPDATE research_mechanism_links SET retired=?,retire_reason=?
                WHERE project=? AND id=? AND (left_card=? OR right_card=?) AND retired IS NULL''',
                (time.time(),reason,project,identifier,card_id,card_id)).rowcount
            if not updated:
                raise KeyError('此机制关联不存在或已撤回')
            self.event(project,'mechanism.link_retired',{'link_id':identifier,'reason':reason})
        return self.mechanism_links(project,card_id)

    def linked_failure_reviews(self,project,candidates,*,frame=None):
        if not candidates or not self.db.execute(
            'SELECT 1 FROM research_mechanism_links WHERE project=? AND retired IS NULL LIMIT 1',(project,)
        ).fetchone():
            return {}
        if frame is None:
            frame=self.frame(project,candidates[0]['frame_id'])
        excluded=self.excluded_evidence(project)
        current_scope=effective_frame(frame)
        prior=[]
        for finding in self._findings(project):
            if finding['kind'] in ('manual','trial','run') and self._finding_eligible(project,finding,excluded) and (
                self._same_failure_frame(project,finding,current_scope)
            ):
                original=self._candidate_for_finding(project,finding)
                if original and original.get('native_mechanism'):
                    try:
                        self.check_transfer_source_access(project,original)
                    except ValueError:
                        continue
                    prior.append((finding,original,self.frame(project,finding['frame_id'])))
        if not prior:
            return {}
        rows=self.db.execute('''SELECT * FROM research_mechanism_links WHERE project=? AND retired IS NULL
            ORDER BY created DESC,id''',(project,))
        accessible=[]
        for candidate in candidates:
            try:
                self.check_transfer_source_access(project,candidate)
                if candidate.get('composition'):
                    self.check_composition_access(project,candidate)
            except ValueError:
                continue
            accessible.append(candidate)
        matches={}
        for row in rows:
            link=self._read_link(row)
            if self._link_state(project,link,excluded)!='active':
                continue
            for side,other in (('left','right'),('right','left')):
                old={}
                for finding,original,old_frame in prior:
                    for scope in linked_scopes(original,old_frame,link,other,excluded=excluded):
                        old.setdefault(scope['sha256'],[]).append((scope,finding))
                if not old:
                    continue
                for candidate in accessible:
                    key=candidate.get('id') or candidate['draft_id']
                    if key in matches:
                        continue
                    for current in linked_scopes(candidate,frame,link,side,excluded=excluded):
                        match=next(((previous,finding) for previous,finding in old.get(current['sha256'],[])
                            if previous['source_key']!=current['source_key'] and (
                                candidate.get('id')!=finding['candidate_id'] or current.get('scope_kind')=='composition'
                            )),None)
                        if not match:
                            continue
                        previous,finding=match
                        matches[key]={'link_id':link['id'],'link_sha256':link['sha256'],'side':side,
                            'scope_sha256':current['sha256'],'frame_scope_key':current_scope,
                            'scope':link['scope'],'current_source_key':current['source_key'],
                            'prior_source_key':previous['source_key'],'prior_card':link[other]['graph']['title'],
                            **{key:finding[key] for key in ('reason','revisit_when','conditions')},
                            'finding_id':finding['id'],'finding_sha256':finding['sha256'],'candidate_id':finding['candidate_id']}
                        if kind:=current.get('scope_kind'):
                            matches[key].update(scope_kind=kind,current_component_id=current['component_id'],
                                                prior_component_id=previous['component_id'])
                        break
        return matches

    def linked_failure_snapshot(self,project,candidate):
        notice=candidate['linked_negative_repeat']
        row=self.db.execute('SELECT * FROM research_mechanism_links WHERE project=? AND id=?',
                            (project,notice['link_id'])).fetchone()
        link=self._read_link(row)
        finding=next(item for item in self._findings(project,notice['candidate_id']) if item['id']==notice['finding_id'])
        original=self._candidate_for_finding(project,finding)
        frame=self.frame(project,finding['frame_id'])
        candidate_parts=('id','native_mechanism','proposal','methods','calibrations','composition')
        return {'candidate_id':candidate['id'],'notice':notice,'link':link,'prior_finding':finding,
                'prior_frame':frame,'prior_candidate':{key:original[key] for key in candidate_parts if key in original}}
