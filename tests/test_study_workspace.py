from copy import deepcopy
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from app.crossover.engine import DiscoveryEngine
from app.crossover.study import evaluate_predictions, evaluate_prior_work, target_method_graph
from app.main import create_app
from app.store import ResearchStore
from test_active_crossover import BRIEF, CATALOG, CONFIG, FRAME, QUOTE, model, public_search


AVAILABILITY=[{'key':'calibrated_measurements','value':'present','reason':'An existing scoring instrument has been checked.'},
              {'key':'validation_resources_available','value':'present','reason':'An existing test environment is available.'}]
RANGE_QUOTE='The reported range was 5 to 10 percent in recovered assemblies.'


def directional(source_id):
    return {'target_id':'T2','observable':'输出分数','measurement':'以冻结的评分规则统计留出任务得分',
            'intervention':'对指定两个组件实施组合干预','control':'用同等规模的随机组件干预作为对照',
            'expected':'lower','competing':'unchanged','falsifier':'unchanged',
            'rationale':'同一观测量在两个解释中的预期方向不同',
            'anchor':{'source_id':source_id,'locator':'abstract','quote':QUOTE}}


def planned_model(schema,prompt,payload,tokens):
    response=model(schema,prompt,payload,tokens)
    if schema.__name__=='Synthesis':
        for item in response['data']['candidates']:
            item.update(synonym_query='interchangeable modules functional compensation',
                        prediction_query='matched ablation retained accuracy score',
                        proposed_increment='这是世界首个直接处理该机制的研究方案。')
            item['experiment']['prediction']='干预后分数将比对照下降 17.2 个百分点。'
    if schema.__name__=='Challenges':
        for item,proposal in zip(response['data']['candidates'],payload['proposals']):
            identifier=payload['prior_art_sources'][item['draft_id']][0]
            item['prior_comparisons']=[{'anchor':{'source_id':identifier,'locator':'abstract','quote':QUOTE},
                'relation':'distinct','same_task':'yes','method':'比较功能等价部件的扰动结果',
                'difference':'提案把相同作用关系用于目标对象', 'increment':'prediction','method_graph':target_method_graph(proposal)}]
            item['predictions']=[directional(identifier)]
    return response


def search_current(query,limit,field_id=None,*,min_year=None):
    rows,attempts=public_search(query,limit,field_id)
    return [{**item,'year':datetime.now(timezone.utc).year,'abstract':item['abstract']+' '+RANGE_QUOTE} for item in rows],attempts


def build(tmp_path, *, conditions=AVAILABILITY, search=search_current):
    store=ResearchStore(tmp_path/'study.db')
    pid=store.create_project(BRIEF)['project']['id']
    store.confirm_frame(pid,{**FRAME,'applicability':conditions},True)
    run=store.start_discovery(pid,CONFIG,'with-study')
    completed=DiscoveryEngine(store,pid,run['id'],planned_model,search,lambda:CATALOG).run()
    return store,pid,completed


def test_prior_work_uses_all_routes_and_overlap_blocks_novelty_inference(tmp_path):
    store,pid,completed=build(tmp_path)
    try:
        result=completed['result']
        assert result['counts']['model_calls']==4
        candidate=store.candidates(pid)[0]
        work=candidate['prior_work']
        assert {entry['mode'] for entry in work['coverage'] if entry['status']=='completed'}=={
            'direct','synonym','prediction','adjacent','recent'}
        assert next(entry for entry in work['coverage'] if entry['mode']=='recent')['min_year']
        match=next(entry for entry in work['matrix'] if entry.get('anchor'))
        assert match['typed_structure_match'] and match['assessment']=='overlap_to_verify'
        assert match['increment']=='undetermined' and work['originality']=='not_assessed'
        assert '世界首个' not in candidate['proposal']['proposed_increment']
        assert '17.2' not in candidate['proposal']['experiment']['prediction']
        assert candidate['study']['state']=='ready_for_comparison' and not candidate['study']['auto_execute']
        empty=evaluate_prior_work(candidate['proposal'],[],[],[{'status':'completed'}])
        assert empty['state']=='no_hits_in_scope' and empty['increment']=='unknown'
    finally:
        store.close()


def test_invalid_predictions_remain_in_exploration(tmp_path):
    unavailable=[{**condition,'value':'absent'} for condition in AVAILABILITY]
    store,pid,completed=build(tmp_path,conditions=unavailable)
    try:
        candidate=store.candidates(pid)[0]
        study=candidate['study']
        assert study['state']=='needs_exploration' and study['availability']=={'measurement':'not_met','resources':'not_met'}
        primary=study['predictions'][0]
        draft={**primary,'target_id':'T999','expected':'higher','competing':'higher','falsifier':'higher'}
        failed=evaluate_predictions(candidate['proposal'],[draft],FRAME,[None])
        assert set(failed['predictions'][0]['issues'])=={'unbound_measurement','missing_evidence_anchor','indistinguishable_outcomes','invalid_falsifier'}
        assert failed['state']=='needs_exploration' and not failed['auto_execute']
    finally:
        store.close()


def test_reconstruction_and_saved_prediction_version_follow_current_mapping(tmp_path):
    store,pid,completed=build(tmp_path)
    try:
        candidate=store.candidates(pid)[0]
    finally:
        store.close()
    with TestClient(create_app(tmp_path/'study.db')) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        path=f'/api/projects/{pid}/candidates/{candidate["id"]}'
        source=next(row['source_id'] for row in candidate['prior_work']['matrix'] if row.get('anchor'))
        spec={'expected_mapping_sha256':candidate['transfer_sha256'],'expected_version':0,
            'purpose':'known_reconstruction','reconstruction_source_id':source,'hypothesis':'相同机制在冻结条件下产生较低得分',
            'competing_hypothesis':'若组件配置无影响，干预组得分不变','minimum_experiment':'冻结评分任务并比较已发表干预和对照',
            'resources':'授权测试模型和留出样本','predictions':[{**directional(source),'source_scope':'discovery_source'}]}
        invalid=deepcopy(spec);invalid['predictions'][0]['anchor']['quote']='Fabricated source text.'
        assert client.post(path+'/study/versions',json=invalid).status_code==422
        prediction=spec['predictions'][0]
        prediction['magnitude']={'low':5,'high':19,'unit':'percent'}
        prediction['anchor']['quote']=RANGE_QUOTE
        assert client.post(path+'/study/versions',json=spec).status_code==422
        prediction['magnitude']['high']=10
        saved=client.post(path+'/study/versions',json=spec).raise_for_status().json()
        assert saved['study']['purpose']=='known_reconstruction' and saved['history'][0]['version']==1
        assert saved['study']['state']=='ready_for_comparison'
        assert saved['study']['predictions'][0]['magnitude']['high']==10
        assert client.post(path+'/study/versions',json=spec).status_code==422
        client.post(path+'/transfer/versions',json={'expected_version':1,'reason':'对照条件调整后重新冻结映射'}).raise_for_status()
        changed=client.get(path+'/study').raise_for_status().json()
        assert changed['study']['state']=='needs_exploration' and changed['study']['reason']=='mapping_changed'
        assert changed['history'][0]['purpose']=='known_reconstruction'
