"""Immutable, researcher-authored mapping revisions and evidence-bound review history."""
import json
import time
import uuid

import networkx as nx

from app.crossover.boundaries import (BOUNDARY_CHECKS, aggregate, axis_binding, axis_parameters, check_project_conditions,
                                    evaluate_transfer, reference_direction_proposal)
from app.crossover.composition import composition_directions
from app.crossover.functions import unique_keys
from app.crossover.judgment import review
from app.crossover.mapping import compile_mapping
from app.crossover.transfer_contracts import CalibrationPoint
from app.evidence import candidate_source_ids, normalized_text, public_source_key
from app.frame_structure import mapping_frame_bindings
from app.serialization import canonical, digest


class TransferWorkspace:
    def init_transfer_workspace(self):
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS research_transfer_revisions(
            project TEXT NOT NULL, candidate TEXT NOT NULL, version INTEGER NOT NULL,
            payload TEXT NOT NULL, sha256 TEXT NOT NULL, created REAL NOT NULL,
            PRIMARY KEY(project,candidate,version)
        );
        CREATE TABLE IF NOT EXISTS research_transfer_reviews(
            seq INTEGER PRIMARY KEY, project TEXT NOT NULL, candidate TEXT NOT NULL,
            id TEXT NOT NULL UNIQUE, version INTEGER NOT NULL, payload TEXT NOT NULL,
            sha256 TEXT NOT NULL, created REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS research_transfer_review_scope
            ON research_transfer_reviews(project,candidate,version,seq);
        ''')

    @staticmethod
    def _transfer_supported(candidate):
        return bool(candidate.get('native_mechanism') and (candidate.get('proposal') or {}).get('mapping_compilation'))

    @staticmethod
    def _immutable_transfer_row(row):
        value=json.loads(row['payload'])
        if digest(value)!=row['sha256']:
            raise ValueError('迁移审查记录指纹异常')
        return {'version':row['version'],'sha256':row['sha256'],'created':row['created'],**value}

    def _transfer_revision_rows(self,project,cid):
        return self.db.execute('''SELECT * FROM research_transfer_revisions
            WHERE project=? AND candidate=? ORDER BY version DESC''',(project,cid))

    def _transfer_review_rows(self,project,cid):
        return [self._immutable_transfer_row(row) for row in self.db.execute('''SELECT * FROM research_transfer_reviews
            WHERE project=? AND candidate=? ORDER BY seq''',(project,cid))]

    def _transfer_root(self,candidate):
        return {'version':1,'sha256':digest(candidate['proposal']),'proposal':candidate['proposal'],
                'judgment':candidate['judgment'],'methods':{},'reason':'','composition':None}

    @staticmethod
    def _review_subject(current,native,kind,identifier):
        proposal=current['proposal']

        def role(key):
            choice=proposal['entity_choices'].get(key,{})
            method=current['methods'].get(key) or {}
            content=[normalized_text(choice.get('target_label') or ''),choice.get('target_type'),
                    {name:value for name,value in method.items() if name!='explanation'}]
            if cal:=current.get('calibrations',{}).get(key):
                content.append(cal)
            return content

        if kind=='entity':
            content=role(identifier)
        elif kind=='relation':
            edge=next(item for item in native['relations'] if item['relation_id']==identifier)
            content=[role(edge['from_entity_id']),role(edge['to_entity_id']),
                     proposal['relation_choices'].get(identifier,{}).get('target_direction')]
        elif identifier=='source_support':
            content=proposal['evidence']
        elif identifier=='necessary_conditions':
            content=[native['conditions'],proposal['conditions']]
        else:
            composition=current['composition'] or {}
            content={'roles':[(k,role(k)) for k in proposal['entity_choices']],
                     'directions':[(k,v['target_direction']) for k,v in proposal['relation_choices'].items()],
                     'components':[(x['id'],x.get('sha256')) for x in composition.get('components',[])],
                     'interfaces':[{k:v for k,v in interface.items() if k!='relationship'} for interface in composition.get('interfaces',[])]}
        return digest([kind,identifier,content])

    def _active_transfer_reviews(self,project,current,native,reviews):
        excluded=self.excluded_evidence(project) if reviews else {}
        available=[item for item in reviews if item['verdict']=='not_met' or not item.get('evidence') or
                   item['evidence']['source_key'] not in excluded]
        removed={item['supersedes'] for item in available if item.get('supersedes')}
        return [item for item in available if item['id'] not in removed and (
            item['version']==current['version'] or (item['verdict']=='not_met' and item.get('subject_sha256')==
                self._review_subject(current,native,item['kind'],item['subject'])))]

    def _transfer_state(self,project,candidate,*,history=False):
        if not self._transfer_supported(candidate):
            return None
        cid=candidate['id']
        rows=self._transfer_revision_rows(project,cid)
        last=rows.fetchone()
        root=self._transfer_root(candidate)
        current=self._immutable_transfer_row(last) if last else root
        reviews=self._transfer_review_rows(project,cid)
        # Reassess active review anchors after exclusion; withdrawn evidence cannot clear a gate.
        active=self._active_transfer_reviews(project,current,candidate['native_mechanism'],reviews)
        frame=self.frame(project,candidate['frame_id'])
        conditions=self.condition_profile(project,frame['id'])
        calibrations=current.get('calibrations') or {}
        if calibrations:
            exclusions=self.excluded_evidence(project)
            excluded=sorted({anchor['source_key'] for item in calibrations.values() for anchor in item['anchors']
                             if anchor['source_key'] in exclusions})
        else:
            excluded=[]
        assessment=evaluate_transfer(candidate['native_mechanism'],current['proposal'],current['judgment'],
            candidate['native_mechanism'].get('recall_preconditions',[]),current['methods'],active,current['composition'],
            frame_binding=mapping_frame_bindings(current['proposal'],frame),calibrations=calibrations,
            calibration_exclusions=excluded,reference_judgment=current.get('direction_reference'),
            condition_profile=conditions,condition_exclusions=self.condition_exclusions(project,conditions))
        state={'candidate_id':cid,'current':current,'assessment':assessment,'reviews':reviews,
               'active_review_ids':[item['id'] for item in active]}
        if history:
            state['history']=[current,*[self._immutable_transfer_row(row) for row in rows],root] if last else [root]
            if conditions:
                state['condition_profile']=conditions
        return state

    def transfer_workspace(self,project,cid):
        candidate=self.candidate(project,cid,include_transfer=False)
        state=self._transfer_state(project,candidate,history=True)
        if not state:
            raise ValueError('这条历史候选缺少可重编译的映射，请从原轮次查看')
        run=self.discovery(project,candidate['discovery_id'])
        return {**state,'editable':candidate['frame_id']==self.frame(project)['id'],
                'target_roles':[{'id':item['id'],'label':item['label'],'term':item['target_term'],
                    'role_type':item.get('target_type'),'unit':item.get('unit',''),'aliases':item.get('target_aliases',[])}
                    for item in run['input']['frame'].get('review_items',[]) if item.get('target_term')],
                'public_sources':[{key:source[key] for key in ('id','title','abstract') if key in source}
                    for source in run['result']['sources'] if source['id'] in candidate_source_ids(candidate)]}

    def overlay_transfer(self,project,candidate):
        if not self._transfer_supported(candidate):
            profile=self.condition_profile(project,candidate['frame_id'])
            if not profile:
                return candidate
            exclusions=self.condition_exclusions(project,profile)
            rules=check_project_conditions(profile,None,exclusions)
            status=aggregate(row['status'] for row in rules if row['status']!='not_applicable')
            state={'version':profile['version'],'sha256':profile['sha256'],'status':status,
                   'exclusions':exclusions,'rules':rules}
            gates=candidate['gates']
            results={**gates['results'],'DN04':aggregate([gates['results'].get('DN04','unknown'),status])}
            formal=aggregate([gates['formal_status'],status])
            judgment={'met':'needs_review','not_met':'does_not_meet','unknown':'needs_evidence'}[formal]
            return {**candidate,'condition_state':state,'gates':{
                **gates,'results':results,'formal_status':formal,'judgment_status':judgment}}
        state=self._transfer_state(project,candidate)
        current=state['current']
        changed=(current['version']>1 or bool(state['reviews']) or bool(state['assessment'].get('frame_binding')) or
                 'condition_profile_version' in state['assessment'])
        result={**candidate,'transfer_version':current['version'],'transfer_sha256':current['sha256'],
                'transfer_state_key':digest([current['sha256'],[item['sha256'] for item in state['reviews']],state['assessment']]) if changed else None,
                'transfer_assessment':state['assessment']}
        if current['composition']:
            result['composition']=current['composition']
        if current['methods']:
            result['methods']=current['methods']
        if current.get('calibrations'):
            result['calibrations']=current['calibrations']
        if current['version']==1:
            return result
        p,n=current['proposal'],candidate['native_mechanism']
        source={item['entity_id']:item['label'] for item in n['entities']}
        target={item['entity_id']:item['label'] for item in p['target_entities']}
        return {**result,'proposal':p,'judgment':current['judgment'],
                'challenge':None,
                'mapping':[{'role':m['source_entity_id'],'source_name':source[m['source_entity_id']],
                            'target_name':target[m['target_entity_id']],**m} for m in p['mapping']]}

    def _require_editable_transfer(self,project,cid,expected):
        candidate=self.candidate(project,cid,include_transfer=False)
        if candidate['frame_id']!=self.frame(project)['id']:
            raise ValueError('旧版本课题的映射只供回看')
        state=self._transfer_state(project,candidate)
        if not state or state['current']['version']!=expected:
            raise ValueError('映射版本已更新，请重新打开后再保存')
        return candidate,state

    def _compose_transfer(self,project,base,version,proposal,spec,frame):
        components={base['id']:{'id':base['id'],'version':version,'title':base['mechanism']['title'],'proposal':proposal}}
        for ref in spec['components']:
            cid=ref['candidate_id']
            if cid in components:
                raise ValueError('组合组件不能重复')
            candidate,state=self._require_editable_transfer(project,cid,ref['version'])
            if state['current']['composition']:
                raise ValueError('请选择单一机制组件；已有组合可以查看和修订')
            if state['assessment']['action']=='blocked':
                raise ValueError('组合包含已知不满足必要条件的组件')
            current=state['current']
            self.check_transfer_source_access(project,candidate)
            run=self.discovery(project,candidate['discovery_id'])
            linked=candidate_source_ids(candidate)
            components[cid]={'id':cid,'version':current['version'],'sha256':current['sha256'],
                'assessment_sha256':digest(state['assessment']),
                'title':candidate['mechanism']['title'],'proposal':current['proposal'],
                'discovery_id':candidate['discovery_id'],'native':candidate['native_mechanism'],
                'original_round_sha256':run['sha256'],
                'sources':[item for item in run['result']['sources'] if item['id'] in linked]}
            for key in ('calibrations','methods'):
                if current.get(key):
                    components[cid][key]=current[key]
        roles={cid:{item['entity_id']:item for item in component['proposal']['target_entities']}
               for cid,component in components.items()}
        graph=nx.DiGraph()
        graph.add_nodes_from(components)
        links=[]
        for interface in spec['interfaces']:
            source,target=interface['source'],interface['target']
            start=roles.get(source,{}).get(interface['source_role'])
            end=roles.get(target,{}).get(interface['target_role'])
            if source==target or start is None or end is None:
                raise ValueError('组合接口必须连接不同组件中已登记的目标角色')
            graph.add_edge(source,target)
            links.append({**interface,'source_label':start['label'],'target_label':end['label'],
                          'role_types':[start['role_type'],end['role_type']]})
        if not nx.is_weakly_connected(graph):
            raise ValueError('请为每个组合组件建立接口')
        members=list(components.values())
        direction_check=composition_directions(members,frame)
        return {'components':members,'interfaces':links,'assumptions':spec['assumptions'],
                'conflict_notes':spec['conflict_notes'],'conflicts':direction_check['conflicts'],
                'direction_check':direction_check,'scientific_equivalence':'unknown'}

    def revise_transfer(self,project,cid,change):
        with self.lab.tx():
            candidate,state=self._require_editable_transfer(project,cid,change['expected_version'])
            current=state['current'];native=candidate['native_mechanism']
            ids={item['entity_id'] for item in native['entities']}
            edges={item['relation_id'] for item in native['relations']}
            if (set(change['entity_changes'])|set(change['methods'])|set(change.get('calibrations',{})))-ids or set(change['relation_changes'])-edges:
                raise ValueError('映射修改引用了不存在的槽位')
            p=current['proposal']
            generated={'mapping_compilation','target_entities','mapping','relations','unmapped_entities','unmapped_relations'}
            draft={key:value for key,value in p.items() if key not in generated}
            draft.update(entity_choices={**p['entity_choices'],**change['entity_changes']},
                         relation_choices={**p['relation_choices'],**change['relation_changes']})
            result=compile_mapping(native,draft)
            discovery=self.discovery(project,candidate['discovery_id'])['result']
            judgment=review(result,discovery['sources'],None,native,candidate.get('target_profile'))
            if 'cross_domain' not in judgment:
                # Retain provenance even when the revised draft is not publishable.
                judgment={**judgment,'cross_domain':candidate['judgment']['cross_domain']}
            methods={key:spec for key,spec in {**current['methods'],**change['methods']}.items() if spec is not None}
            frozen_frame=self.frame(project,candidate['frame_id'])
            bound_units={}
            for item in frozen_frame.get('review_items',[]):
                if not item.get('target_term') and item.get('unit') and item['kind'] in ('variable','observable','resource'):
                    bound_units.setdefault(normalized_text(item['label']),set()).add(item['unit'])
            for key,method in methods.items():
                target=draft['entity_choices'].get(key,{})
                units=bound_units.get(normalized_text(target.get('target_label') or ''),set())
                if len(units)>1:
                    raise ValueError('目标角色匹配到多个已登记单位，请先核对课题结构')
                if units:
                    methods[key]={**method,'target_unit':next(iter(units))}
            version=current['version']+1
            spec=change.get('composition')
            if change.get('clear_composition') and spec:
                raise ValueError('请先确定要修改还是移除机制组合')
            if spec is None and not change.get('clear_composition') and current['composition']:
                old=current['composition']
                spec={'components':[{'candidate_id':part['id'],'version':part['version']} for part in old['components'] if part['id']!=cid],
                      'interfaces':old['interfaces'],'assumptions':old['assumptions'],'conflict_notes':old['conflict_notes']}
            composition=self._compose_transfer(project,candidate,version,result,spec,frozen_frame) if spec else None
            payload={'proposal':result,'judgment':judgment,'methods':methods,'composition':composition,
                     'reason':change['reason'],'parent_sha256':current['sha256'],'original_challenge':candidate.get('challenge')}
            calibrations=dict(current.get('calibrations') or {})
            for key,value in change.get('calibrations',{}).items():
                if value is None:
                    calibrations.pop(key,None)
                else:
                    calibrations[key]=self._prepare_calibration(project,candidate,native,result,key,value)
            if calibrations:
                reference=reference_direction_proposal(native,result,calibrations)
                payload.update(calibrations=calibrations,
                    direction_reference=review(reference,discovery['sources'],None,native,candidate.get('target_profile')))
            self.db.execute('INSERT INTO research_transfer_revisions VALUES (?,?,?,?,?,?)',
                             (project,cid,version,canonical(payload),digest(payload),time.time()))
            self.db.execute("UPDATE research_candidates SET decision='undecided',reason='' WHERE project=? AND id=?",(project,cid))
            self.event(project,'mapping.revised',{'candidate_id':cid,'version':version,'parent':current['sha256']})
        return self.transfer_workspace(project,cid)

    def _anchor_transfer_evidence(self,project,candidate,evidence,*,original=False,exact=False):
        discovery_id=candidate['discovery_id'] if evidence['scope']=='discovery_source' else None
        if discovery_id and evidence['source_id'] not in candidate_source_ids(candidate):
            raise ValueError('该公开来源未关联到当前候选')
        key,locations=self.evidence_reference(project,evidence['source_id'],discovery_id)
        text=locations.get(evidence['locator'],'')
        quote=evidence['quote'].strip()
        located=quote in text if exact else normalized_text(quote) in normalized_text(text)
        if key in self.excluded_evidence(project) or not quote or not located:
            raise ValueError('证据原文未在有效来源的指定位置找到')
        if original and (discovery_id or self.source(project,evidence['source_id'])['nature'] in ('bibliographic_metadata','synthetic_demo')):
            raise ValueError('来源支持或实证对应需引用授权的原文或真实数据记录')
        return {**evidence,'source_key':key,'source_text_sha256':digest(text),'discovery_id':discovery_id}

    def _prepare_calibration(self,project,candidate,native,proposal,identifier,body):
        binding=axis_binding(native,proposal,identifier)
        if binding is None:
            raise ValueError('请先把校准轴绑定到一个已映射的角色')
        anchors=[self._anchor_transfer_evidence(project,candidate,item,original=True,exact=True) for item in body['anchors']]
        try:
            points=[CalibrationPoint.model_validate(json.loads(item['quote'],object_pairs_hook=unique_keys)).model_dump()
                    for item in anchors]
        except ValueError as exc:
            raise ValueError('请引用配对校准记录，提交来源值、目标值及各自单位') from exc
        parameters=axis_parameters(points)
        return {'binding':binding,'anchors':anchors,'points':points,'parameters':parameters,
                'application_range':body['application_range']}

    def review_transfer(self,project,cid,change):
        with self.lab.tx():
            candidate,state=self._require_editable_transfer(project,cid,change['expected_version'])
            native=candidate['native_mechanism']
            allowed={'entity':{item['entity_id'] for item in native['entities']},
                     'relation':{item['relation_id'] for item in native['relations']},'method':set(BOUNDARY_CHECKS)}
            if change['subject'] not in allowed[change['kind']]:
                raise ValueError('请绑定要质疑的角色、关系或方法检查项')
            if change['verdict']!='unknown' and not change.get('evidence'):
                raise ValueError('明确判定需附可定位的证据')
            if change['verdict']=='unknown' and not change['minimum_evidence']:
                raise ValueError('请记录最小补证或待核问题')
            evidence=change['evidence']
            if evidence:
                is_original=change['verdict']=='met' and change['subject'] in ('source_support','empirical_equivalence')
                evidence=self._anchor_transfer_evidence(project,candidate,evidence,original=is_original)
            study_sha=None
            if change['kind']=='method' and change['subject']=='increment_review' and change['verdict']=='met':
                study=self.overlay_study(project,self.overlay_transfer(project,candidate)).get('study') or {}
                plan=study.get('plan') or {}
                assessment=study.get('increment_comparison') or {}
                if assessment.get('state')!='documented_difference' or plan.get('sha256')!=change.get('expected_study_sha256'):
                    raise ValueError('请先为当前验证方案完成有原文依据的已有工作对照')
                reviewed={row['source_id'] for row in assessment['rows'] if row['status']=='testable_difference'}
                fields=('source_id','locator','quote','scope')
                if not any(row['prior_source_id'] in reviewed and all(row['evidence'][key]==evidence[key] for key in fields)
                           for row in plan['prior_contrasts']):
                    raise ValueError('增量评议须引用当前差异表已定位的同一段原文')
                study_sha=plan['sha256']
            previous=next((item for item in reversed(state['reviews']) if item['id'] in state['active_review_ids']
                           and (item['kind'],item['subject'])==(change['kind'],change['subject'])),None)
            if previous and previous['verdict']=='not_met':
                def anchor_signature(anchor):
                    return anchor['source_key'],anchor['locator'],normalized_text(anchor['quote'])

                if change['supersedes']!=previous['id'] or not evidence or anchor_signature(evidence)==anchor_signature(previous['evidence']):
                    raise ValueError('更改明确冲突需引用新证据并指定被复核的记录')
            if change['supersedes'] and (not previous or change['supersedes']!=previous['id']):
                raise ValueError('审查记录已更新，请重新打开')
            identifier=uuid.uuid4().hex
            payload={key:value for key,value in change.items() if not key.startswith('expected_')}
            payload.update(id=identifier,evidence=evidence,actor='local-researcher',scope='local_researcher_review',
                           mapping_sha256=state['current']['sha256'],
                           subject_sha256=self._review_subject(state['current'],native,change['kind'],change['subject']))
            if study_sha:
                payload['study_sha256']=study_sha
            self.db.execute('''INSERT INTO research_transfer_reviews
                (project,candidate,id,version,payload,sha256,created) VALUES (?,?,?,?,?,?,?)''',
                (project,cid,identifier,change['expected_version'],canonical(payload),digest(payload),time.time()))
            if change['verdict']=='not_met':
                self.db.execute("UPDATE research_candidates SET decision='needs_evidence',reason=? WHERE project=? AND id=? AND decision='adopt'",
                                (change['reason'],project,cid))
            self.event(project,'mapping.reviewed',{'candidate_id':cid,'version':change['expected_version'],'review_id':identifier})
        return self.transfer_workspace(project,cid)

    def check_transfer_source_access(self,project,candidate):
        if not candidate.get('discovery_id'):
            return
        excluded=self.excluded_evidence(project)
        run=self.discovery(project,candidate['discovery_id'])
        branch=run['input'].get('revisit_branch',{})
        if (branch.get('evidence') or {}).get('source_key') in excluded:
            raise ValueError('分支引用的复核材料已排除，请复核后重新探索')
        record=run['result'] or {}
        ids=candidate_source_ids(candidate)
        if any(source['id'] in ids and public_source_key(source) in excluded for source in record.get('sources',[])):
            raise ValueError('候选引用了已排除证据，请先复核证据或重新探索')
        ref=(candidate.get('native_mechanism') or {}).get('registry_ref')
        if ref and not self.frozen_mechanism_cards(project,{ref['id']:{key:ref[key] for key in ('version','sha256')}}):
            raise ValueError('引用的机制卡已修订、撤回或失去访问权限')

    def check_composition_access(self,project,candidate):
        for component in (candidate.get('composition') or {}).get('components',[]):
            if component['id']==candidate['id']:
                continue
            raw=self.candidate(project,component['id'],include_transfer=False)
            current=self._transfer_state(project,raw)
            if (raw['frame_id']!=candidate['frame_id'] or not current or current['current']['sha256']!=component['sha256']
                or current['assessment']['action']=='blocked' or (component.get('assessment_sha256') and
                    digest(current['assessment'])!=component['assessment_sha256'])):
                raise ValueError('组合组件已修订或发现冲突，请更新组合')
            self.check_transfer_source_access(project,raw)
