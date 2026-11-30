import hashlib
import io
import json
import subprocess
import sys
import zipfile
from copy import deepcopy

from fastapi.testclient import TestClient

from app.crossover.composition import composition_directions
from app.crossover.engine import DiscoveryEngine
from app.crossover.revisit import effective_frame
from app.main import create_app
from app.store import ResearchStore
from test_active_crossover import BRIEF, CATALOG, CONFIG, model, public_search
from test_frame_bindings import bound_frame


def synonymous_frame():
    frame=bound_frame(unit='dimensionless')
    frame['review_items']=frame['review_items'][:2]
    frame['review_items'][0]['target_aliases']=['attention head','PRIVATE_ROLE_SYNONYM']
    frame['review_items'][1]['target_aliases']=['prediction score']
    return frame


def two_direction_model(schema,prompt,payload,tokens,*,opposite):
    result=model(schema,prompt,payload,tokens)
    assert 'PRIVATE_ROLE_SYNONYM' not in json.dumps(payload)
    if opposite and schema.__name__=='NativeSet':
        for native in result['data']['mechanisms']:
            native['relations'][0]['direction']='inhibits'
    if opposite and schema.__name__=='Synthesis':
        for proposal in result['data']['candidates']:
            proposal['entity_choices']['E1']['target_label']='attention head'
            proposal['entity_choices']['E2']['target_label']='prediction score'
            proposal['relation_choices']['R1']['target_direction']='inhibits'
    return result


def test_directions_use_same_order_and_leave_uncertain_identity_open():
    frame=synonymous_frame()
    aliasless=deepcopy(frame)
    for item in aliasless['review_items']:
        item.pop('target_aliases')
    assert effective_frame(aliasless)==effective_frame(frame)

    def claim(identifier, labels, direction, *, kinds=('component','observable'), reverse=False):
        start,end=('T2','T1') if reverse else ('T1','T2')
        return {'id':identifier,'proposal':{
            'target_entities':[{'entity_id':f'T{i}','label':label,'role_type':kind}
                               for i,(label,kind) in enumerate(zip(labels,kinds,strict=True),1)],
            'relations':[{'target_from_id':start,'target_to_id':end,'target_direction':direction,'source_relation_id':'R1'}]}}

    first=claim('a',['注意力头','预测输出'],'promotes')
    english=['ATTENTION HEAD','prediction score']
    reverse=composition_directions([first,claim('b',english,'inhibits',reverse=True)],frame)
    assert reverse['status']=='met' and reverse['conflicts']==[]
    compatible=composition_directions([first,claim('b',english,'promotes')],frame)
    assert compatible['status']=='met' and compatible['conflicts']==[]
    unbound=composition_directions([first,claim('b',['attention gate','prediction score'],'inhibits')],frame)
    assert unbound['status']=='unknown' and unbound['unresolved'][0]['issues']==['unregistered_role']
    different_type=composition_directions([first,claim('b',english,'inhibits',kinds=('process','observable'))],frame)
    assert different_type['status']=='unknown' and different_type['conflicts']==[]
    duplicate=claim('b',english,'inhibits')
    duplicate['proposal']['target_entities'].append({'entity_id':'T3','label':'注意力头','role_type':'component'})
    repeated=composition_directions([first,duplicate],frame)
    assert repeated['status']=='unknown' and repeated['unresolved'][0]['issues']==['duplicate_role_binding']
    unknown_type=deepcopy(frame)
    unknown_type['review_items'][0]['target_type']='unknown'
    assert composition_directions([first,claim('b',english,'inhibits')],unknown_type)['status']=='unknown'


def test_researcher_aliases_find_conflict_across_two_discovery_rounds_and_replay(tmp_path):
    database=tmp_path/'composition.db'
    with TestClient(create_app(database)) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        project=client.post('/api/projects',json=BRIEF).raise_for_status().json()['project']['id']
        base=f'/api/projects/{project}'
        plans=base+'/frames'
        frame=synonymous_frame()
        for alias in ('ＡＴＴＥＮＴＩＯＮ　ＨＥＡＤ','预测输出','模型输出'):
            invalid=deepcopy(frame)
            invalid['review_items'][1]['target_aliases'].append(alias)
            assert client.post(plans,json={'frame':invalid,'confirmed':True}).status_code==422
        unbound=deepcopy(frame)
        unbound['review_items'][0]['target_term']=None
        assert client.post(plans,json={'frame':unbound,'confirmed':True}).status_code==422
        confirmed=client.post(plans,json={'frame':frame,'confirmed':True}).raise_for_status().json()['frame']
        assert confirmed['review_items'][0]['target_aliases']==frame['review_items'][0]['target_aliases']
        store=ResearchStore(database)
        try:
            rounds=[]
            for opposite in (False,True):
                rid=store.start_discovery(project,CONFIG,f'composition-{opposite}')['id']
                def adapter(schema,prompt,payload,tokens):
                    return two_direction_model(schema,prompt,payload,tokens,opposite=opposite)
                rounds.append(DiscoveryEngine(store,project,rid,adapter,public_search,lambda:CATALOG).run())
            first,second=[store.candidate(project,run['result']['published_candidate_ids'][0]) for run in rounds]
        finally:
            store.close()

        assert first['transfer_assessment']['action']==second['transfer_assessment']['action']=='explore_only'
        assert first['proposal']['relations'][0]['target_direction']=='promotes'
        assert second['proposal']['relations'][0]['target_direction']=='inhibits'
        second_binding=second['transfer_assessment']['frame_binding']['roles']['T1']
        assert second_binding['matched_alias']=='attention head' and second_binding['item_id']=='head'
        first_path=base+'/candidates/'+first['id']
        second_path=base+'/candidates/'+second['id']

        def save(run,candidate):
            return client.post(base+'/discoveries/'+run['id']+'/assets',json={
                'title':'Scoped combination fixture','note':'Independent role-direction replay',
                'candidate_id':candidate['id']}).raise_for_status().json()

        separate=save(rounds[1],second)
        request={'expected_version':1,'reason':'Compare both mechanisms under the same intervention interval','composition':{
            'components':[{'candidate_id':second['id'],'version':1}],
            'interfaces':[{'source':first['id'],'target':second['id'],'source_role':'T1','target_role':'T2',
                           'relationship':'The shared intervention drives the common observation.'}],
            'assumptions':['Both effects are claimed for the same intervention and observation window.'],
            'conflict_notes':'Check whether the component effects predict different outcomes.'}}
        combined=client.post(first_path+'/transfer/versions',json=request).raise_for_status().json()
        record=combined['current']['composition']['direction_check']
        assert record['frame_id']==confirmed['id'] and record['status']=='not_met'
        conflict,=record['conflicts']
        assert conflict['role_ids']==['head','score']
        assert [claim['target_labels'] for claim in conflict['claims']]==[['注意力头','预测输出'],['attention head','prediction score']]
        assert combined['assessment']['rules']['DN02']!='not_met'
        assert combined['assessment']['methods']['mechanism_conflict']['status']=='not_met'
        assert combined['assessment']['rules']['DN04']=='not_met'
        choice={'action':'adopt','reason':'Preserve the rationale for a controlled exploration'}
        assert client.post(first_path+'/decision',json=choice).status_code==422
        client.post(second_path+'/decision',json=choice).raise_for_status()
        packaged=save(rounds[0],first)
        assert client.get(base+'/assets/'+separate['id']).raise_for_status().json()['sha256']==separate['sha256']

        for item,count in ((separate,0),(packaged,1)):
            content=client.get(base+'/assets/'+item['id']+'/export').raise_for_status().content
            target=tmp_path/item['id']
            with zipfile.ZipFile(io.BytesIO(content)) as bundle:
                bundle.extractall(target)
            checked=subprocess.run([sys.executable,'recheck.py'],cwd=target,capture_output=True,timeout=30)
            assert checked.returncode==0,checked.stderr.decode(errors='replace')
            assert json.loads(checked.stdout)['composition_directions_replayed']==count

        # A manifest checksum alone cannot turn a removed conflict into a replayable result.
        report=target/'research.json'
        forged=json.loads(report.read_bytes())
        combination=forged['transfer']['current']['composition']
        combination['conflicts']=[]
        combination['direction_check']['conflicts']=[]
        report.write_text(json.dumps(forged),encoding='utf-8')
        manifest_path=target/'manifest.json'
        manifest=json.loads(manifest_path.read_bytes())
        manifest['sha256']['research.json']=hashlib.sha256(report.read_bytes()).hexdigest()
        manifest_path.write_text(json.dumps(manifest),encoding='utf-8')
        checked=subprocess.run([sys.executable,'recheck.py'],cwd=target,capture_output=True,timeout=30)
        assert checked.returncode!=0 and b'Composition direction mismatch' in checked.stderr
