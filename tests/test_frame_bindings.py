import io
import json
import subprocess
import sys
import zipfile
from copy import deepcopy

from fastapi.testclient import TestClient

from app.crossover.engine import DiscoveryEngine
from app.crossover.recall import rank_mechanisms
from app.crossover.revisit import effective_frame
from app.main import create_app
from app.store import ResearchStore
from test_active_crossover import BRIEF, CATALOG, CONFIG, FRAME, model, public_search


def bound_frame(direction='promotes', unit=''):
    return {**FRAME, 'entities':[*FRAME['entities'],'注意力头'],
        'observables':[*FRAME['observables'],'预测输出'],
        'review_items':[
            {'id':'head','kind':'entity','label':'局部干预','basis':'assumption',
             'target_term':'注意力头','target_type':'component'},
            {'id':'score','kind':'observable','label':'PRIVATE_MEASUREMENT_NOTES','basis':'unknown',
             'target_term':'预测输出','target_type':'observable','unit':unit},
            {'id':'impact','kind':'relation','label':'组件干预与预测输出的关系','basis':'assumption',
             'target_relation':{'from_item':'head','to_item':'score','direction':direction}},
        ]}


def test_confirmed_graph_separates_identical_wording_and_matches_other_wording():
    graph = {'entities':[{'entity_id':'E1','label':'reserve circuit','role_type':'component'},
                        {'entity_id':'E2','label':'service continuity','role_type':'observable'}],
        'relations':[{'relation_id':'R1','from_entity_id':'E1','to_entity_id':'E2','direction':'promotes'}],
        'title':'Standby protection','mechanism':'A reserve path preserves service uptime.'}
    different={**deepcopy(graph),'title':'注意力头与预测输出'}
    different['relations'][0]['direction']='inhibits'
    entries=[{'id':'same_words','content':different},{'id':'same_structure','content':graph}]
    first=bound_frame()
    second=bound_frame('inhibits')
    assert first['entities']==second['entities'] and first['relations']==second['relations']
    assert effective_frame(first)!=effective_frame(second)

    def lookup(frame):
        return rank_mechanisms(BRIEF,frame,{'abstraction':'注意力头调节预测输出'},entries,
          embed=lambda query,docs:([None]*len(docs),{'status':'unavailable'}))

    ordered,report=lookup(first)
    assert report['target_graph']=='researcher_reviewed'
    assert ordered[0]['id']=='same_structure' and ordered[0]['exact_typed_graph']
    assert ordered[0]['lexical']==0 and ordered[1]['lexical']>0
    assert lookup(second)[0][0]['id']=='same_words'


def test_mapping_binds_version_marks_missing_units_and_preserves_replay(tmp_path):
    database=tmp_path/'bindings.db'
    with TestClient(create_app(database)) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        project=client.post('/api/projects',json=BRIEF).raise_for_status().json()['project']['id']
        path=f'/api/projects/{project}'
        incorrect=bound_frame()
        incorrect['review_items'][2]['target_relation']['to_item']='unregistered'
        assert client.post(path+'/frames',json={'frame':incorrect,'confirmed':True}).status_code==422
        frame=client.post(path+'/frames',json={'frame':bound_frame(),'confirmed':True}).raise_for_status().json()['frame']
        assert frame['review_items'][2]['target_relation']['to_item']=='score'

    store=ResearchStore(database)
    try:
        def checked_model(schema,prompt,payload,tokens):
            assert 'PRIVATE_MEASUREMENT_NOTES' not in json.dumps(payload,ensure_ascii=False)
            return model(schema,prompt,payload,tokens)

        def discover(name):
            run=store.start_discovery(project,CONFIG,name)
            return DiscoveryEngine(store,project,run['id'],checked_model,public_search,lambda:CATALOG).run()

        first=discover('bound-frame')
        candidate=store.candidates(project)[0]
        candidate_path=path+f'/candidates/{candidate["id"]}'
        assert first['result']['comparison_snapshot'][0]['assessment']['rules']['DN03']=='unknown'
        assessment=candidate['transfer_assessment']
        assert assessment['frame_binding']['frame_id']==frame['id']
        assert assessment['frame_binding']['roles']['T2']['affected_relations']==['R1']
        record=next(item for item in assessment['units'] if item['id']=='E2')
        assert record=={'id':'E2','target_id':'T2','reason':'frame_unit_missing','status':'unknown'}
        assert assessment['relations'][0]['frame_status']=='met'
    finally:
        store.close()

    with TestClient(create_app(database)) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        method={'mode':'same_dimension','source_unit':'volt','target_unit':'volt',
                'explanation':'Attempted declaration while the target has no registered unit'}
        revised=client.post(candidate_path+'/transfer/versions',json={'expected_version':1,
            'reason':'Document the proposed target unit without changing the frame',
            'methods':{'E2':method}}).raise_for_status().json()
        assert revised['assessment']['rules']['DN03']=='unknown'
        assert revised['assessment']['units'][1]['reason']=='frame_unit_missing'
        package=client.post(path+f'/discoveries/{first["id"]}/assets',json={'title':'Bound frame fixture',
            'note':'Test the immutable frame evidence','candidate_id':candidate['id']}).raise_for_status().json()
        content=client.get(path+f'/assets/{package["id"]}/export').raise_for_status().content
        extracted=tmp_path/'replay'
        with zipfile.ZipFile(io.BytesIO(content)) as bundle:
            bundle.extractall(extracted)
        check=subprocess.run([sys.executable,'recheck.py'],cwd=extracted,capture_output=True,timeout=30)
        assert check.returncode==0,check.stderr.decode(errors='replace')
        assert json.loads(check.stdout)['transfer_assessments_replayed']==1
        client.post(path+'/frames',json={'frame':bound_frame('inhibits',unit='millivolt'),'confirmed':True}).raise_for_status()

    store=ResearchStore(database)
    try:
        second=discover('different-mechanism')
        assert second['result']['comparison_snapshot'][0]['assessment']['gate']=='blocked'
        changed=store.candidate(project,second['result']['published_candidate_ids'][0])
        assert changed['transfer_assessment']['relations'][0]['frame_status']=='not_met'
        assert store.asset(project,package['id'])['sha256']==package['sha256']
        assert store.candidate(project,candidate['id'])['transfer_assessment']['frame_binding']['frame_id']==frame['id']
    finally:
        store.close()
