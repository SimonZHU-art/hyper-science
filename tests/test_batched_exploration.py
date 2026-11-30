"""Synthetic execution evidence, not evidence that a scientific transfer works."""
from copy import deepcopy
import io
import json
import subprocess
import sys
import zipfile
import pytest
from fastapi.testclient import TestClient
from app.connectors import ModelOutputError
from app.crossover import functions
from app.crossover.contracts import DiscoveryRequest
from app.crossover.engine import DiscoveryEngine
from app.crossover.graph import closure
from app.crossover.judgment import review
from app.crossover.transfer_contracts import TransferRevision
from app.exporting import export_asset
from app.main import create_app
from app.store import ResearchStore
from test_active_crossover import BRIEF,FRAME,CATALOG,model,proposal,public_search


@pytest.fixture(autouse=True)
def catalog(monkeypatch):monkeypatch.setattr(functions,'field_catalog',lambda:deepcopy(CATALOG))


def prepare(tmp_path,**config):
    s=ResearchStore(tmp_path/'batched.db');pid=s.create_project(BRIEF)['project']['id'];s.confirm_frame(pid,FRAME,True)
    rid=s.start_discovery(pid,DiscoveryRequest(consent_to_external_discovery=True,**config).model_dump(),'batched')['id']
    return s,pid,rid


def rich_search(q,n,field_id=None):
    records,attempts=public_search(q,n,field_id);out=[]
    for i in range(n):
        record=deepcopy(records[0]);record['title']+=f' synthetic variant {i}';record['doi']+=f'/{i}';out.append(record)
    return out,attempts


def rich_model(schema,prompt,payload,tokens):
    if schema.__name__=='NativeSet':
        original=model(schema,prompt,payload,tokens);cards=[]
        for source in payload['sources'][:4]:
            n=deepcopy(original['data']['mechanisms'][0]);n['source_id']=source['id']
            fid=source['taxonomy']['field']['id'].rsplit('/',1)[1]
            n['system_kind']={'11':'ecosystem','33':'social_organization'}.get(fid,'physical_engineering')
            n['title']+=' · 工程夹具 '+source['id'];cards.append(n)
        original['data']['mechanisms']=cards;return original
    if schema.__name__=='Synthesis':
        cards=[]
        for native in payload['native_mechanisms']:
            p=proposal({**payload,'native_mechanisms':[native]});p['draft_id']='P'+native['native_id'][-8:]
            p['prior_art_query']='fixture prior overlap '+native['source_id'];cards.append(p)
        return {'data':{'candidates':cards,'zero_candidate_reason':''},'usage':{'total_tokens':10},'external_receipt_id':'fixture'}
    return model(schema,prompt,payload,tokens)


def test_pool_and_deep_assessment_are_not_limited_to_five_and_replay_offline(tmp_path):
    s,pid,rid=prepare(tmp_path,candidate_budget=12);seen=[]
    def track(schema,prompt,payload,tokens):
        seen.append((schema.__name__,deepcopy(payload)));return rich_model(schema,prompt,payload,tokens)
    try:
        DiscoveryEngine(s,pid,rid,track,rich_search).run();r=s.discovery(pid,rid)['result']
        assert r['counts']['mechanisms']>5 and r['counts']['candidates']==12
        assert len({n['native_id'] for n in r['native_mechanisms']})==len(r['native_mechanisms'])
        assert r['coverage']['native_source_fields']==3
        assert len([b for b in r['batches'] if b['kind']=='extraction'])>1
        assert all(set(p)=={'sources'} for name,p in seen if name=='NativeSet')
        assert all(len(p['native_mechanisms'])<=2 for name,p in seen if name=='Synthesis')
        assert r['counts']['model_calls']<=28 and r['stop_reason']=='mapping_budget_reached'
        assert all(c['judgment']['mapping_closure']['accepted'] for c in s.candidates(pid))
        assert all(c['judgment']['gates']['scientific_review']=='not_run' for c in s.candidates(pid))
        asset=s.save_discovery_asset(pid,rid,{'title':'分批流程工程夹具，非研究结论','note':''})
        raw=export_asset(s,pid,asset['id'])
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            assert 'code/app/crossover/graph.py' in z.namelist();target=tmp_path/'export';z.extractall(target)
        result=subprocess.run([sys.executable,'recheck.py'],cwd=target,capture_output=True,timeout=25)
        assert result.returncode==0,result.stderr.decode(errors='replace')
        assert json.loads(result.stdout)['judgments_replayed']==12
    finally:s.close()


def test_candidates_from_a_saved_round_export_independent_packages(tmp_path):
    store,pid,rid=prepare(tmp_path,candidate_budget=3)
    try:
        DiscoveryEngine(store,pid,rid,rich_model,rich_search).run()
        candidates=store.candidates(pid)
        assert len(candidates)==3
        original=store.save_discovery_asset(pid,rid,{'title':'本轮研究包','note':''})
        for candidate in candidates[:2]:
            store.decide(pid,candidate['id'],{'action':'adopt','reason':'纳入下一步研究'})
    finally:store.close()
    with TestClient(create_app(tmp_path/'batched.db')) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        endpoint=f'/api/projects/{pid}/discoveries/{rid}/assets'
        saved=[]
        for index,candidate in enumerate(candidates[:2]):
            request={'title':candidate['mechanism']['title'],'candidate_id':candidate['id']}
            response=client.post(endpoint,json=request)
            assert response.status_code==201,response.text
            asset=response.json()
            saved.append(asset['id'])
            assert asset['package_scope']=='candidate'
            assert [c['id'] for c in asset['candidates']]==[candidate['id']]
            assert asset['candidates'][0]['decision']=='adopt'
            assert asset['discovery']['original_result_sha256']==original['discovery']['sha256']
            assert client.post(endpoint,json=request).json()['id']==asset['id']
            exported=client.get(f'/api/projects/{pid}/assets/{asset["id"]}/export')
            assert exported.status_code==200
            with zipfile.ZipFile(io.BytesIO(exported.content)) as archive:
                discovery=json.loads(archive.read('discovery.json'))
                assert discovery['result']['published_candidate_ids']==[candidate['id']]
                assert [p['draft_id'] for p in discovery['result']['proposals']]==[candidate['draft_id']]
                assert discovery['result']['counts']['candidates']==1
                assert discovery['result']['round_counts']['candidates']==3
                target=tmp_path/f'candidate-{index}'
                archive.extractall(target)
            replay=subprocess.run([sys.executable,'recheck.py'],cwd=target,capture_output=True,timeout=25)
            assert replay.returncode==0,replay.stderr.decode(errors='replace')
            assert json.loads(replay.stdout)['judgments_replayed']==1
        assert len({original['id'],*saved})==3
        assert client.get(f'/api/projects/{pid}/assets/{original["id"]}').json()==original
        detail=client.get(f'/api/projects/{pid}').json()
        assert [entry['candidate_id'] for entry in detail['assets']]==[candidates[1]['id'],candidates[0]['id'],None]
        assert client.post(endpoint,json={'title':'不存在的候选','candidate_id':'unpublished'}).status_code==404
        newer_frame={**FRAME,'unknowns':['后续问题结构的范围']}
        assert client.post(f'/api/projects/{pid}/frames',json={'frame':newer_frame,'confirmed':True}).status_code==200
        archived=client.post(endpoint,json={'title':'历史候选研究包','candidate_id':candidates[2]['id']})
        assert archived.status_code==201
        assert archived.json()['frame']['id']==candidates[2]['frame_id']


def test_label_changes_do_not_break_id_closed_mapping(tmp_path):
    s,pid,rid=prepare(tmp_path,exploration_rounds=1)
    def renamed(schema,prompt,payload,tokens):
        out=model(schema,prompt,payload,tokens)
        if schema.__name__=='Synthesis':out['data']['candidates'][0]['entity_choices']['E1']['target_label']='注意力头（首选待干预组件）'
        return out
    try:
        DiscoveryEngine(s,pid,rid,renamed,public_search).run();c=s.candidates(pid)[0]
        assert c['judgment']['mapping_closure']['accepted'] and c['mapping'][0]['target_name'].endswith('）')
        assert c['judgment']['gates']['structural_correspondence']=='unknown'
    finally:s.close()


def test_unanswered_slots_are_recorded_without_inventing_target_roles(tmp_path):
    s,pid,rid=prepare(tmp_path,exploration_rounds=1)
    def missing_slot(schema,prompt,payload,tokens):
        output=model(schema,prompt,payload,tokens)
        if schema.__name__=='NativeSet':
            output['data']['mechanisms'][0]['entities'].append({'entity_id':'E3','label':'状态缓冲'})
        if schema.__name__=='Synthesis':
            assert payload['mapping_skeletons'][0]['entity_slots'][2]['target_slot_id']=='T3'
        return output
    try:
        DiscoveryEngine(s,pid,rid,missing_slot,public_search).run()
        r=s.discovery(pid,rid)['result']
        assert r['counts']['repairs']==0 and r['counts']['candidates']==1
        p=r['proposals'][0]
        assert p['mapping_compilation']['unanswered_entities']==['E3']
        assert p['unmapped_entities'][0]['source_entity_id']=='E3'
        assert {target['entity_id'] for target in p['target_entities']}=={'T1','T2'}
        assert r['mapping_comparison']['all_slots_mapped']==0
    finally:s.close()


def test_mapping_batch_retains_valid_sibling_after_failed_format_repair(tmp_path):
    s,pid,rid=prepare(tmp_path,exploration_rounds=1,candidate_budget=2,repair_budget=1)
    def partly_valid(schema,prompt,payload,tokens):
        if schema.__name__!='Synthesis':
            return rich_model(schema,prompt,payload,tokens)
        out=rich_model(schema,prompt,payload.get('original_input',payload),tokens)['data']
        assert len(out['candidates'])==2
        out['candidates'][1]['entity_choices']['E1']['bridge']={'condition':'只填了成立条件'}
        raise ModelOutputError('fixture malformed sibling',{'total_tokens':10},'fixture','mock',
                               [{'type':'missing'}],json.dumps(out))
    try:
        DiscoveryEngine(s,pid,rid,partly_valid,rich_search).run()
        r=s.discovery(pid,rid)['result']
        assert r['counts']['candidates']==1
        assert r['mapping_comparison']['id_closed_drafts']==1
        batch=next(item for item in r['batches'] if item['kind']=='mapping')
        assert batch['outcome']=='format_recovered'
        assert sum(n['exploration_status']=='format_failed' for n in r['native_mechanisms'])==1
    finally:s.close()


@pytest.mark.parametrize('declared_type',['observable','structure'])
@pytest.mark.parametrize('bridge',[None,{'transformation':'在固定调度下，先测算删边后的可达需求量，再计算未服务比例。',
    'condition':'需求固定','falsifier':'保持其他条件不变，改变可达需求量时未服务比例没有可辨差异。'}])
def test_graph_to_outcome_requires_a_bridge_even_if_model_relabels_type(tmp_path,declared_type,bridge):
    s,pid,rid=prepare(tmp_path,exploration_rounds=1)
    def misclassified(schema,prompt,payload,tokens):
        output=model(schema,prompt,payload,tokens)
        if schema.__name__=='NativeSet':
            output['data']['mechanisms'][0]['entities'][0].update(
                label='Strongly connected digraph with given essential connectivity',role_type='structure')
        if schema.__name__=='Synthesis':
            output['data']['candidates'][0]['entity_choices']['E1'].update(
                target_label='未服务需求比例与配送总时长',target_type=declared_type,bridge=bridge)
        return output
    try:
        DiscoveryEngine(s,pid,rid,misclassified,public_search).run()
        r=s.discovery(pid,rid)['result']
        assert r['mapping_comparison']['id_closed_drafts']==1
        status='bridge_proposed' if bridge else 'bridge_required'
        assert r['mapping_comparison']['role_type_'+status]==1
        assert r['counts']['candidates']==1
        judgment=r['judgments'][0]
        assert judgment['exploration_status']=='needs_more_evidence'
        assert judgment['semantic_types']['status']==status
        check=judgment['semantic_types']['checks'][0]
        assert (check['source_type'],check['target_type'],check['bridge'])==('structure','observable',bridge)
    finally:s.close()


def test_evidence_gap_triggers_new_source_search_and_later_mapping(tmp_path):
    s,pid,rid=prepare(tmp_path,exploration_rounds=2,candidate_budget=4);expansions=[]
    def expanding(schema,prompt,payload,tokens):
        if schema.__name__=='ExpansionPlan':
            expansions.append(deepcopy(payload))
            return {'data':{'queries':[{'route':'source','domain':'Social Sciences','field_id':33,
                'query':'collective role switching native response','reason':'探索尚未形成原生机制的组织分工与角色切换。'}],
                'reason':'已有映射仍缺少证据，继续检索不同原生机制。'},'usage':{'total_tokens':10}}
        return model(schema,prompt,payload,tokens)
    try:
        DiscoveryEngine(s,pid,rid,expanding,public_search).run();r=s.discovery(pid,rid)['result']
        assert expansions and expansions[0]['evidence_gaps'][0]['assessment']=='needs_more_evidence'
        assert any(l['query']=='collective role switching native response' for l in r['search_log'])
        assert len(r['exploration'])==2 and r['counts']['candidates']==2
        assert all(c['judgment']['exploration_status']=='needs_more_evidence' for c in s.candidates(pid))
    finally:s.close()


def test_extra_mapping_slots_are_isolated_without_covering_missing_known_endpoints(tmp_path):
    s,pid,rid=prepare(tmp_path,exploration_rounds=1,repair_budget=0)

    def append_extra_slots(schema,prompt,payload,tokens):
        output=model(schema,prompt,payload,tokens)
        if schema.__name__=='Synthesis':
            draft=output['data']['candidates'][0]
            draft['entity_choices']['E40']=deepcopy(draft['entity_choices']['E1'])
            draft['relation_choices']['R40']=deepcopy(draft['relation_choices']['R1'])
        return output

    try:
        result=DiscoveryEngine(s,pid,rid,append_extra_slots,public_search).run()['result']
        assert result['counts']['model_calls']==4 and result['budget']['repair_budget']==0
        repair,=result['repairs']
        assert repair['kind']=='extra_mapping_slots' and repair['outcome']=='repaired'
        assert set(repair['discarded']['entity_choices'])=={'E40'}
        assert set(repair['discarded']['relation_choices'])=={'R40'}
        candidate,=s.candidates(pid)
        assert candidate['proposal']['mapping_compilation']['unknown_entities']==[]
        assert candidate['judgment']['exploration_status']=='needs_more_evidence'

        revision=TransferRevision(expected_version=1,reason='Clarify the original output role',
            entity_changes={'E2':{'target_label':'目标任务预测输出','target_type':'observable',
                                  'rationale':'Clarify the role used to read the task outcome.'}})
        s.revise_transfer(pid,candidate['id'],revision.model_dump())
        for scope,identifier in (('whole',None),('revised',candidate['id'])):
            asset=s.save_discovery_asset(pid,rid,{'candidate_id':identifier,'title':'Slot recovery packet','note':''})
            with zipfile.ZipFile(io.BytesIO(export_asset(s,pid,asset['id']))) as package:
                package.extractall(tmp_path/scope)
                result=json.loads(package.read('research.json'))['discovery']['result']
                assert result['repairs'][0]['kind']=='extra_mapping_slots'
                assert ('proposal_at_recovery' in result['repairs'][0])==(scope=='revised')
            check=subprocess.run([sys.executable,'recheck.py'],cwd=tmp_path/scope,capture_output=True,timeout=25)
            assert check.returncode==0,check.stderr
    finally:
        s.close()


def test_failed_json_is_journaled_repaired_and_charged_to_same_cap(tmp_path):
    s,pid,rid=prepare(tmp_path,exploration_rounds=1);failed=False
    def fix_json(schema,prompt,payload,tokens):
        nonlocal failed
        if schema.__name__=='Synthesis' and not failed:
            failed=True;raise ModelOutputError('bad json',{'total_tokens':17},'failed-fixture','fixture',[{'type':'json_invalid'}],'{broken')
        if 'original_input' in payload:return model(schema,prompt,payload['original_input'],tokens)
        return model(schema,prompt,payload,tokens)
    try:
        DiscoveryEngine(s,pid,rid,fix_json,public_search).run();r=s.discovery(pid,rid)['result']
        assert r['counts']['candidates']==1 and r['counts']['model_calls']==5
        assert sum(c['usage']['total_tokens'] for c in r['model_calls'])==57
        assert r['repairs'][0]['kind']=='json_contract' and r['repairs'][0]['outcome']=='repaired'
        assert r['repairs'][0]['before_output']=='{broken' and r['repairs'][0]['after']['candidates']
        assert r['repairs'][0]['content_preservation'].startswith('not_verified')
    finally:s.close()


def test_explicit_unmapped_graph_parts_are_accounted_for_without_scientific_approval(tmp_path):
    s,pid,rid=prepare(tmp_path,exploration_rounds=1)
    def partial(schema,prompt,payload,tokens):
        out=model(schema,prompt,payload,tokens)
        if schema.__name__=='NativeSet':
            n=out['data']['mechanisms'][0];n['entities'].append({'entity_id':'E3','label':'无法迁移的环境对象'})
            n['relations'].append({'relation_id':'R2','from_entity_id':'E3','to_entity_id':'E1','direction':'associates'})
        if schema.__name__=='Synthesis':
            p=out['data']['candidates'][0];p['entity_choices']['E3']={'target_label':None,'rationale':'目标场景中没有该对象，不能直接对应。'}
            p['relation_choices']['R2']={'target_direction':None,'rationale':'该关系涉及无法迁移的来源对象。'}
        return out
    try:
        DiscoveryEngine(s,pid,rid,partial,public_search).run();c=s.candidates(pid)[0];j=c['judgment']
        assert j['mapping_closure']['unmapped_entities']==1 and j['mapping_closure']['unmapped_relations']==1
        assert j['exploration_status']=='needs_more_evidence' and j['gates']['structural_correspondence']=='unknown'
    finally:s.close()


def test_total_call_cap_and_cancellation_also_apply_to_repairs(tmp_path):
    s,pid,rid=prepare(tmp_path,model_call_budget=4,candidate_budget=12)
    try:
        DiscoveryEngine(s,pid,rid,rich_model,rich_search).run();r=s.discovery(pid,rid)
        assert r['state']=='completed' and r['result']['counts']['model_calls']<=4
        assert r['result']['stop_reason']=='model_call_budget_reached'
    finally:s.close()


def test_native_graph_repair_also_remains_target_blind(tmp_path):
    s,pid,rid=prepare(tmp_path,exploration_rounds=1);seen=[]
    def fixing(schema,prompt,payload,tokens):
        if schema.__name__=='NativeMechanism':
            seen.append(payload);n=deepcopy(payload['native_mechanism']);n['relations'][0]['to_entity_id']='E2'
            return {'data':n,'usage':{'total_tokens':10}}
        out=model(schema,prompt,payload,tokens)
        if schema.__name__=='NativeSet':out['data']['mechanisms'][0]['relations'][0]['to_entity_id']='INVALID'
        return out
    try:
        DiscoveryEngine(s,pid,rid,fixing,public_search).run();r=s.discovery(pid,rid)['result']
        assert r['counts']['candidates']==1 and r['repairs'][0]['kind']=='native_graph'
        assert set(seen[0])=={'native_mechanism','source','errors'} and r['counts']['model_calls']==5
    finally:s.close()


def test_cancel_during_repair_keeps_receipt_without_following_calls(tmp_path):
    s,pid,rid=prepare(tmp_path,exploration_rounds=1)
    def cancel(schema,prompt,payload,tokens):
        if schema.__name__=='NativeMechanism':
            n=deepcopy(payload['native_mechanism']);n['relations'][0]['to_entity_id']='E2';s.cancel_discovery(pid,rid)
            return {'data':n,'usage':{'total_tokens':19},'external_receipt_id':'cancelled-inflight-repair'}
        out=model(schema,prompt,payload,tokens)
        if schema.__name__=='NativeSet':out['data']['mechanisms'][0]['relations'][0]['to_entity_id']='INVALID'
        return out
    try:
        DiscoveryEngine(s,pid,rid,cancel,public_search).run()
        assert s.discovery(pid,rid)['state']=='cancelled' and not s.candidates(pid)
        calls=s.db.execute('SELECT * FROM research_model_calls').fetchall()
        assert len(calls)==3 and calls[-1]['receipt']=='cancelled-inflight-repair'
    finally:s.close()


def test_actual_failed_emergency_graphs_close_only_after_missing_roles_are_accounted_for():
    from pathlib import Path
    fixture=json.loads((Path(__file__).parent/'fixtures/emergency-mapping-20261117.json').read_text(encoding='utf-8'))
    assert len(fixture['rows'])==2
    for row in fixture['rows']:
        old=row['native'];draft=row['draft'];entities={name:'E'+str(i+1) for i,name in enumerate(old['entities'])}
        edges=[{'relation_id':'R'+str(i+1),'from_entity_id':entities[r['from_entity']],
                'to_entity_id':entities[r['to_entity']],'direction':r['direction']} for i,r in enumerate(old['relations'])]
        n={'native_id':old['native_id'],'entities':[{'entity_id':eid,'label':name} for name,eid in entities.items()],'relations':edges}
        mappings=[{'source_entity_id':entities[m['source_element']],'target_entity_id':'T'+str(i+1)} for i,m in enumerate(draft['mapping'])]
        mapped={m['source_entity_id']:m['target_entity_id'] for m in mappings}
        targets=[{'entity_id':'T'+str(i+1),'label':m['target_element']} for i,m in enumerate(draft['mapping'])]
        relations=[]
        for r in draft['relations']:
            edge=next(e for e in edges if e['from_entity_id']==entities[r['source_from']] and e['to_entity_id']==entities[r['source_to']])
            relations.append({'source_relation_id':edge['relation_id'],'target_from_id':mapped.get(edge['from_entity_id'],'MISSING'),
                'target_to_id':mapped.get(edge['to_entity_id'],'MISSING'),'target_direction':r['target_direction'],'basis':r['basis']})
        p={'native_id':n['native_id'],'target_entities':targets,'mapping':mappings,'relations':relations,'unmapped_entities':[],'unmapped_relations':[]}
        assert not closure(p,n)['accepted']
        for r in relations:
            edge=next(e for e in edges if e['relation_id']==r['source_relation_id'])
            for source_key,target_key in [('from_entity_id','target_from_id'),('to_entity_id','target_to_id')]:
                eid=edge[source_key]
                if eid not in mapped:
                    tid='T'+str(len(targets)+1);mapped[eid]=tid;targets.append({'entity_id':tid,'label':'待核目标角色 '+eid})
                    mappings.append({'source_entity_id':eid,'target_entity_id':tid})
                r[target_key]=mapped[eid]
        p['unmapped_entities']=[{'source_entity_id':eid,'reason':'本次没有对应此角色，保留断点。'} for eid in entities.values() if eid not in mapped]
        used={r['source_relation_id'] for r in relations}
        p['unmapped_relations']=[{'source_relation_id':e['relation_id'],'reason':'本次没有迁移此关系，保留断点。'} for e in edges if e['relation_id'] not in used]
        result=closure(p,n)
        assert result['accepted'] and result['scientific_equivalence']=='unknown'
