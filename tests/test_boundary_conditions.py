import io
import json
import subprocess
import sys
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.crossover.boundaries import check_project_conditions, condition_measurement
from app.crossover.engine import DiscoveryEngine
from app.main import create_app
from app.store import ResearchStore
from test_active_crossover import BRIEF, CATALOG, CONFIG, model, public_search
from test_frame_bindings import bound_frame
from test_research_workflow import prepare as prepare_numeric


def test_condition_measurement_and_role_scope():
    assert condition_measurement('{"value":0.4,"unit":"second"}','millisecond')==400
    assert condition_measurement('{"value":20,"unit":"degC"}','kelvin')==pytest.approx(293.15)
    for bad in ('{"value":true,"unit":"second"}','{"value":NaN,"unit":"second"}',
                '{"value":1,"value":2,"unit":"second"}','{"value":1,"unit":"volt"}'):
        with pytest.raises(ValueError):
            condition_measurement(bad,'millisecond')
    rule={'id':'r0','label':'Target-specific condition','minimum_evidence':'Collect a trace',
          'check':'measurement','role_id':'score','observation':None}
    graph={'roles':{'T1':{'item_id':'head'}},'unbound_targets':[],'duplicate_targets':[]}
    assert check_project_conditions({'rules':[rule]},graph)[0]['status']=='not_applicable'
    graph['unbound_targets']=['T2']
    assert check_project_conditions({'rules':[rule]},graph)[0]['status']=='unknown'


def test_evidence_bound_rule_versions_join_dn04_without_rewriting_export(tmp_path):
    database=tmp_path/'rules.db'
    with TestClient(create_app(database)) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        project=client.post('/api/projects',json=BRIEF).raise_for_status().json()['project']['id']
        base=f'/api/projects/{project}'
        old=client.get(base).raise_for_status().json()['frame']['id']
        frame=client.post(base+'/frames',json={'frame':bound_frame(),'confirmed':True}).raise_for_status().json()['frame']
        path=base+'/frames/'+frame['id']+'/conditions'
        observation_quote='{"value":0.48,"unit":"second"}'
        correction_quote='{"value":350,"unit":"millisecond"}'

        def upload(name,text,nature='user_provided',where=base):
            return client.post(where+'/sources',files={'file':(name,text,'text/plain')},
                data={'rights':'private controlled fixture','nature':nature}).raise_for_status().json()

        source=upload('working-range.txt','PRIVATE_CONDITION_TRACE\n'+observation_quote)
        correction=upload('corrected-range.txt',correction_quote)
        synthetic=upload('synthetic-range.txt',observation_quote,'synthetic_demo')
        # De-duplication by file requires a separate original in the other project.
        other='/api/projects/'+client.post('/api/projects',json=BRIEF).raise_for_status().json()['project']['id']
        outside=upload('other-range.txt',observation_quote,where=other)
        fact=upload('control.txt','The controls were not randomized during the first comparison.')
        declaration={'expected_version':0,'reason':'The instrument lead registered an operating window','rule':{
            'kind':'range','label':'Response window for the predicted output','check':'necessary_conditions',
            'role_id':'score','minimum_evidence':'An original duration trace for the agreed interval',
            'minimum':300,'maximum':400,'unit':'millisecond'}}
        assert client.post(base+'/frames/'+old+'/conditions',json=declaration).status_code==422
        assert client.post(path,json={**declaration,'rule':{**declaration['rule'],'role_id':'unregistered'}}).status_code==422
        result=client.post(path,json=declaration).raise_for_status().json()
        rid=result['current']['rules'][0]['id']
        assert result['current']['frame_id']==frame['id']
        assert result['current']['version']==1
        assert client.post(path,json=declaration).status_code==422

        def observe(material,quote,version,rule_id=rid,**options):
            return client.post(path+'/'+rule_id+'/observations',json={
                'expected_version':version,'reason':'Review the original measurement under the frozen conditions',
                'evidence':{'source_id':material['id'],'locator':material['pages'][0]['locator'],'quote':quote},**options})

        assert observe(outside,observation_quote,1).status_code==404
        assert observe(synthetic,observation_quote,1).status_code==422
        assert observe(source,correction_quote,1).status_code==422
        assert observe(source,observation_quote,1,value='present').status_code==422
        saved=observe(source,observation_quote,1).raise_for_status().json()
        assert saved['current']['version']==2
        assert observe(source,observation_quote,2).status_code==422
        v1=client.get(path+'?version=1').raise_for_status().json()
        assert not v1['editable'] and v1['current']['rules'][0]['observation'] is None

        store=ResearchStore(database)
        try:
            discovery=store.start_discovery(project,CONFIG,'measurement-bound')['id']
            def adapter(schema,prompt,payload,tokens):
                assert 'PRIVATE_CONDITION_TRACE' not in json.dumps(payload,ensure_ascii=False)
                return model(schema,prompt,payload,tokens)
            result=DiscoveryEngine(store,project,discovery,adapter,public_search,lambda:CATALOG).run()['result']
            assert result['comparison_condition_profile']['version']==2
            assert result['comparison_snapshot'][0]['assessment']['rules']['DN04']=='not_met'
            assert result['recommendations']['candidate_ids']==[]
            cid=result['published_candidate_ids'][0]
        finally:
            store.close()
        candidate_path=base+'/candidates/'+cid

        def assessment():
            return client.get(candidate_path+'/transfer').raise_for_status().json()['assessment']

        assert assessment()['condition_rules'][0]['observed']==480
        assert assessment()['condition_rules'][0]['status']=='not_met'
        assert client.post(candidate_path+'/decision',json={'action':'adopt','reason':'Follow the candidate experimentally'}).status_code==422
        generic={'expected_version':1,'kind':'method','subject':'necessary_conditions','verdict':'met',
            'reason':'The general literature allows this method','evidence':{'scope':'project_material',
                'source_id':fact['id'],'locator':fact['pages'][0]['locator'],'quote':fact['pages'][0]['text']}}
        client.post(candidate_path+'/transfer/reviews',json=generic).raise_for_status()
        assert assessment()['methods']['necessary_conditions']['status']=='not_met'

        def save():
            return client.post(base+f'/discoveries/{discovery}/assets',json={
                'title':'Condition profile audit','note':'Controlled scope and provenance','candidate_id':cid}).raise_for_status().json()

        before=save()
        fact_rule={'expected_version':2,'reason':'Register the necessary study design','rule':{
            'kind':'fact','label':'A randomized comparator exists','check':'conservation_or_identification',
            'minimum_evidence':'Review the protocol and randomized assignment records','expected':'present'}}
        fact_profile=client.post(path,json=fact_rule).raise_for_status().json()
        fid=fact_profile['current']['rules'][1]['id']
        observe(fact,fact['pages'][0]['text'],3,fid,value='absent').raise_for_status()
        observe(correction,correction_quote,4).raise_for_status()
        current=assessment()
        assert [item['status'] for item in current['condition_rules']]==['met','not_met']
        assert current['rules']['DN04']=='not_met' and current['rules']['DN07']=='unknown'
        changed=save()
        assert changed['id']!=before['id']
        assert changed['transfer_state_key']!=before['transfer_state_key']
        client.post(base+'/sources/'+fact['id']+'/review',
            json={'action':'exclude','reason':'Study log provenance needs confirmation'}).raise_for_status()
        after=assessment()
        assert after['rules']['DN04']=='unknown'
        assert after['condition_rules'][1]['reason']=='condition_evidence_excluded'
        assert client.get(base+'/assets/'+before['id']).raise_for_status().json()['sha256']==before['sha256']

        # Both saved states retain their own rule version and judgment after exclusion.
        for package,expected_conditions in ((before,1),(changed,2)):
            extract=tmp_path/package['id']
            content=client.get(base+f'/assets/{package["id"]}/export').raise_for_status().content
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                archive.extractall(extract)
            check=subprocess.run([sys.executable,'recheck.py'],cwd=extract,capture_output=True,timeout=30)
            assert check.returncode==0,check.stderr.decode(errors='replace')
            assert json.loads(check.stdout)['project_conditions_replayed']==expected_conditions
        same_frame=client.post(base+'/frames',json={'frame':bound_frame(),'confirmed':True}).raise_for_status().json()['frame']
        assert same_frame['id']==frame['id']
        changed_frame={**bound_frame(),'assumptions':'New scope under a different acquisition protocol'}
        new_frame=client.post(base+'/frames',json={'frame':changed_frame,'confirmed':True}).raise_for_status().json()['frame']
        assert client.get(base+'/frames/'+new_frame['id']+'/conditions').raise_for_status().json()['current'] is None
        assert not client.get(path).raise_for_status().json()['editable']


def test_numeric_run_needs_a_fresh_plan_after_its_boundary_changes(tmp_path):
    with TestClient(create_app(tmp_path/'numeric.db')) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        project,plan,_=prepare_numeric(client)
        base=f'/api/projects/{project}'
        frame=client.get(base).raise_for_status().json()['frame']
        path=base+'/frames/'+frame['id']+'/conditions'
        condition=client.post(path,json={'expected_version':0,'reason':'Register the current operating assumption',
            'rule':{'kind':'fact','label':'Fixed flow parameters','check':'necessary_conditions',
                    'expected':'present','minimum_evidence':'Original observation notes with parameter records'}}).raise_for_status().json()
        rule=condition['current']['rules'][0]['id']
        text='A parameter changed midway through the original recording interval.'
        source=client.post(base+'/sources',files={'file':('parameter-log.txt',text,'text/plain')},
                           data={'rights':'controlled test fixture'}).raise_for_status().json()
        client.post(path+'/'+rule+'/observations',json={'expected_version':1,'reason':'The instrument parameter varied',
            'value':'absent','evidence':{'source_id':source['id'],'locator':source['pages'][0]['locator'],
                                         'quote':text}}).raise_for_status()
        candidate=client.get(base).raise_for_status().json()['candidates'][0]
        assert candidate['gates']['formal_status']=='not_met'
        assert candidate['gates']['results']['DN04']=='not_met'
        assert client.post(base+f'/plans/{plan["id"]}/run',headers={'Idempotency-Key':'old-plan'}).status_code==422
        body={key:plan[key] for key in ('candidate_id','dataset_id','baseline','holdout_fraction','relative_rmse_limit',
            'baseline_ratio_limit','minimum_points','prediction','refutation','exploratory_consent')}
        assert client.post(base+'/plans',json=body).status_code==422
        assert client.get(base).raise_for_status().json()['runs']==[]
