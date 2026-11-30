from hashlib import sha256
import io
import json
import subprocess
import sys
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.crossover.decision_memory import mapping_signature, structural_scope_signature, with_failure_origin
from app.crossover.discipline import arxiv_taxonomy
from app.crossover.engine import DiscoveryEngine
from app.crossover.link_scope import linked_scope
from app.main import create_app
from app.serialization import canonical, digest
from app.store import ResearchStore
from test_active_crossover import BRIEF, CATALOG, CONFIG, FRAME, model, prepare, public_search
from test_failure_scope import record
from test_direction_calibration import METHOD, POINTS


def second_work(query,limit,field_id=None):
    rows,attempts=public_search(query,limit,field_id)
    return [{**item,'doi':item['doi'].replace('/10.fixture/','/10.5555/second-')} for item in rows],attempts


def second_terminology(schema,prompt,payload,tokens):
    result=model(schema,prompt,payload,tokens)
    if schema.__name__=='NativeSet':
        native=result['data']['mechanisms'][0]
        native['title']='多路径备用通道的响应保持'
        for entity,label in zip(native['entities'],('备用通道','汇总响应'),strict=True):
            entity['label']=label
    return result


def confirmed_card(store,project,run):
    native=run['result']['native_mechanisms'][0]
    card=store.capture_discovered_mechanism(project,run['id'],native['native_id'])
    return store.revise_mechanism(project,card['id'],{
        'expected_version':card['version'],'action':'verify','reason':'Checked original publication wording',
        'content':None,'share_workspace':False,
    })


def linked_fixture(store,project,run_id):
    first=DiscoveryEngine(store,project,run_id,model,public_search,lambda:CATALOG).run()
    previous=store.candidate(project,first['result']['published_candidate_ids'][0])
    finding,proof=record(store,project,previous)
    created=store.start_discovery(project,CONFIG,'another-publication')
    second=DiscoveryEngine(store,project,created['id'],second_terminology,second_work,lambda:CATALOG).run()
    current=store.candidate(project,second['result']['published_candidate_ids'][0])
    left=confirmed_card(store,project,first)
    right=confirmed_card(store,project,second)
    return finding,proof,current,left,right


def test_cross_publication_link_recalls_scoped_negative_and_replays_export(tmp_path):
    store,project,first_id=prepare(tmp_path)
    try:
        finding,proof,current,left,right=linked_fixture(store,project,first_id)
        assert left['sources'][0]['key']!=right['sources'][0]['key']
        assert left['content']['entities'][0]['label']!=right['content']['entities'][0]['label']
        assert not current.get('linked_negative_repeat') and not current.get('possible_negative_repeat')
        other=store.create_project(BRIEF)['project']['id']
    finally:
        store.close()

    root=f'/api/projects/{project}'
    left_path=root+f'/mechanism-cards/{left["id"]}/links'
    right_path=root+f'/mechanism-cards/{right["id"]}/links'
    body={'peer_id':right['id'],'card_version':left['version'],'peer_version':right['version'],
          'role_map':{'E1':'E1','E2':'E2'},'scope':'Only isolated faults in a redundant channel.',
          'reason':'Both original publications describe a backup that preserves the aggregate response.'}
    path=root+f'/discoveries/{current["discovery_id"]}'
    with TestClient(create_app(tmp_path/'lab.db')) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        assert client.get(left_path.replace(project,other)).status_code==404
        assert client.post(left_path,json={**body,'role_map':{'E1':'E2','E2':'E1'}}).status_code==422
        assert client.post(left_path,json={**body,'peer_version':1}).status_code==422
        link=client.post(left_path,json=body).raise_for_status().json()[0]
        assert link['state']=='active'
        assert client.get(right_path).raise_for_status().json()[0]['sha256']==link['sha256']
        assert client.post(left_path,json=body).status_code==422
        refreshed=client.get(path+'/candidates').raise_for_status().json()[0]
        notice=refreshed['linked_negative_repeat']
        assert notice['finding_id']==finding['id'] and notice['finding_sha256']==finding['sha256']
        assert notice['prior_source_key']==left['sources'][0]['key']
        assert notice['current_source_key']==right['sources'][0]['key']
        assert notice['scope']==body['scope'] and not refreshed.get('negative_match')
        assessment=client.get(root+'/comparison',params={'discovery_id':current['discovery_id']}).raise_for_status().json()['items'][0]['assessment']
        assert assessment['gate']!='blocked' and assessment['advice']=='needs_evidence'

        def export(candidate_id):
            asset=client.post(path+'/assets',json={'title':'Cross-publication verification','note':'',
                         'candidate_id':candidate_id}).raise_for_status().json()
            return asset,client.get(root+f'/assets/{asset["id"]}/export').raise_for_status().content

        for candidate_id,category in ((current['id'],'candidate'),(None,'discovery')):
            asset,archive=export(candidate_id)
            receipt=asset['mechanism_link_reviews'][0]
            assert receipt['prior_finding']['id']==finding['id'] and receipt['link']['sha256']==link['sha256']
            output=tmp_path/category
            with zipfile.ZipFile(io.BytesIO(archive)) as package:package.extractall(output)
            replay=subprocess.run([sys.executable,'recheck.py'],cwd=output,capture_output=True,timeout=25)
            assert replay.returncode==0,replay.stderr
            assert json.loads(replay.stdout)['linked_failure_reviews_verified']==1

        client.post(root+f'/sources/{proof["id"]}/review',json={
            'action':'exclude','reason':'The observation was not eligible'}).raise_for_status()
        assert not client.get(path+'/candidates').raise_for_status().json()[0].get('linked_negative_repeat')
        assert client.get(left_path).raise_for_status().json()[0]['state']=='active'
        client.post(right_path+f'/{link["id"]}/retire',json={'reason':'Origin requirements need another review'}).raise_for_status()
        assert client.get(left_path).raise_for_status().json()[0]['state']=='retired'
        assert client.get(root+f'/assets/{asset["id"]}').raise_for_status().json()['sha256']==asset['sha256']


def test_link_stops_when_source_retracted_and_does_not_cross_changed_mapping(tmp_path):
    store,project,first_id=prepare(tmp_path)
    try:
        finding,_,candidate,left,right=linked_fixture(store,project,first_id)
        body={'peer_id':right['id'],'card_version':left['version'],'peer_version':right['version'],
              'role_map':{'E1':'E1','E2':'E2'},'scope':'Scoped evidence for isolated failure.',
              'reason':'The same source roles and directions are documented in both works.'}
        link=store.create_mechanism_link(project,left['id'],body)[0]
        frame=store.frame(project)
        alternate={**candidate,'proposal':{**candidate['proposal'],'conditions':['The measurement window is changed.']}}
        assert linked_scope(alternate,frame,link,'right')!=linked_scope(candidate,frame,link,'right')
        assert not store.linked_failure_reviews(project,[alternate],frame=frame)
        assert not store.linked_failure_reviews(project,[candidate],frame={**frame,'assumptions':'Network-wide fault condition.'})
        assert store.candidate(project,candidate['id'])['linked_negative_repeat']['finding_id']==finding['id']
        config={**CONFIG,'mapping_batch_size':1,'candidate_budget':6,'native_budget':12}
        new_run=store.start_discovery(project,config,'new-round-with-link')
        finished=DiscoveryEngine(store,project,new_run['id'],second_terminology,second_work,lambda:CATALOG).run()['result']
        recalled=finished['linked_failure_reviews']
        assert len(recalled)==1 and next(iter(recalled.values()))['finding_id']==finding['id']
        assert not (recalled.keys() & set(finished['recommendations']['candidate_ids']))
        origin=left['sources'][0]
        store.review_evidence(project,origin['source_id'],origin['discovery_id'],{
            'action':'exclude','reason':'Publication evidence withdrawn',
        })
        assert store.mechanism_links(project,left['id'])[0]['state']=='evidence_excluded'
        assert not store.candidate(project,candidate['id']).get('linked_negative_repeat')
        store.revise_mechanism(project,right['id'],{
            'expected_version':right['version'],'action':'revise','content':right['content'],
            'reason':'Review prior source condition commitments','share_workspace':False,
        })
        assert store.mechanism_links(project,left['id'])[0]['state'] in ('evidence_excluded','card_changed')
        assert store.candidate(project,finding['candidate_id'])['id']==finding['candidate_id']
    finally:
        store.close()


def register_link(store,project,left,right):
    return store.create_mechanism_link(project,left['id'],{
        'peer_id':right['id'],'card_version':left['version'],'peer_version':right['version'],
        'role_map':{'E1':'E1','E2':'E2'},'scope':'Only isolated faults in the same operating range.',
        'reason':'Both publications document corresponding roles within that range.',
    })[0]


def snapshot_replays(store,project,candidate,tmp_path):
    from app.exporting import export_asset

    asset=store.save_discovery_asset(project,candidate['discovery_id'],{
        'candidate_id':candidate['id'],'title':'Scoped linked failure','note':''})
    with zipfile.ZipFile(io.BytesIO(export_asset(store,project,asset['id']))) as archive:
        archive.extractall(tmp_path)
    replay=subprocess.run([sys.executable,'recheck.py'],cwd=tmp_path,capture_output=True,timeout=25)
    assert replay.returncode==0,replay.stderr
    assert json.loads(replay.stdout)['linked_failure_reviews_verified']==1


def test_linked_failure_matches_one_component_substitution_with_same_interface(tmp_path):
    store,project,run_id=prepare(tmp_path)
    try:
        first,_,peer,left,right=linked_fixture(store,project,run_id)
        launch=store.start_discovery(project,{**CONFIG,'candidate_budget':3,'mapping_batch_size':3},'unchanged-component')

        def third_work(query,limit,field_id=None):
            rows,attempts=second_work(query,limit,field_id)
            return [{**row,'doi':row['doi'].replace('second-','third-')} for row in rows],attempts

        def choose_independent_work(schema,prompt,payload,tokens):
            if schema.__name__=='Synthesis':
                sources={row['id'] for row in payload['sources'] if 'third-' in row['doi']}
                payload={**payload,'native_mechanisms':sorted(payload['native_mechanisms'],
                    key=lambda native:native['source_id'] not in sources)}
            return model(schema,prompt,payload,tokens)

        other=DiscoveryEngine(store,project,launch['id'],choose_independent_work,third_work,lambda:CATALOG).run()
        base=store.candidate(project,other['result']['published_candidate_ids'][0])
        register_link(store,project,left,right)

        def combine_with(member,expected,*,relationship='Pass the measured perturbation to the response channel.'):
            from app.crossover.transfer_contracts import TransferRevision

            body={'expected_version':expected,'reason':'Review the shared interface',
                  'composition':{'components':[{'candidate_id':member,'version':1}],
                    'interfaces':[{'source':base['id'],'target':member,'source_role':'T1','target_role':'T2',
                                   'relationship':relationship}],
                    'assumptions':['Use identical boundary conditions.'],'conflict_notes':'Verify the shared response.'}}
            store.revise_transfer(project,base['id'],TransferRevision.model_validate(body).model_dump())
            return store.candidate(project,base['id'])

        prior=combine_with(first['candidate_id'],1)
        finding,_=record(store,project,prior)
        current=combine_with(peer['id'],2)
        notice=current['linked_negative_repeat']
        assert notice['scope_kind']=='composition' and notice['finding_id']==finding['id']
        assert notice['current_component_id']==peer['id'] and notice['prior_component_id']==first['candidate_id']
        assert current['id']==finding['candidate_id'] and not store.matching_negative(project,current)
        assert store.selection_assessment(project,current)['advice']=='needs_evidence'
        snapshot_replays(store,project,current,tmp_path/'joint-replay')
        changed=combine_with(peer['id'],3,relationship='Use a different response channel after rescaling the input.')
        assert not changed.get('linked_negative_repeat')
        assert store.candidate(project,peer['id'])['linked_negative_repeat']['finding_id']==first['id']
    finally:
        store.close()


def test_calibration_scope_uses_frozen_axes_and_excluded_evidence(tmp_path):
    store,project,run_id=prepare(tmp_path)
    try:
        first,_,peer,left,right=linked_fixture(store,project,run_id)
        register_link(store,project,left,right)
        quotes=[json.dumps(row) for row in POINTS]
        evidence=store.ingest(project,'calibration.txt','\n'.join(quotes).encode(),'local calibration fixture')
        anchors=[{'source_id':evidence['id'],'locator':evidence['pages'][0]['locator'],
                  'quote':quote,'scope':'project_material'} for quote in quotes]

        def calibrate(identifier,expected,range_text):
            from app.crossover.transfer_contracts import TransferRevision

            revision=TransferRevision(expected_version=expected,reason='Use the paired calibration',
                relation_changes={'R1':{'target_direction':'inhibits','rationale':'The output scale is reverse-coded.'}},
                methods={'E1':METHOD,'E2':METHOD},calibrations={'E2':{'anchors':anchors,'application_range':range_text}})
            store.revise_transfer(project,identifier,revision.model_dump())
            return store.candidate(project,identifier)

        prior=calibrate(first['candidate_id'],1,'Only the observed voltage range.')
        finding,_=record(store,project,prior)
        current=calibrate(peer['id'],1,'Only the observed voltage range.')
        notice=current['linked_negative_repeat']
        assert notice['scope_kind']=='calibration' and notice['finding_id']==finding['id']
        assert not store.matching_negative(project,current)
        snapshot_replays(store,project,current,tmp_path/'calibrated-replay')
        assert not calibrate(peer['id'],2,'A different voltage range and instrument.').get('linked_negative_repeat')
        assert calibrate(peer['id'],3,'Only the observed voltage range.')['linked_negative_repeat']['finding_id']==finding['id']
        store.review_evidence(project,evidence['id'],None,{'action':'exclude','reason':'Calibration source no longer usable'})
        assert not store.candidate(project,peer['id']).get('linked_negative_repeat')
    finally:
        store.close()


@pytest.mark.parametrize(('url','expected'),[
    ('https://arxiv.org/abs/2404.08873v2',True),
    ('https://arxiv.org/abs/2404.08873',False),
    ('https://example.org/abs/2404.08873v2',False),
])
def test_negative_origin_uses_versioned_arxiv_identity(url,expected):
    candidate={'native_mechanism':{'source_object':'network','mechanism_quote':'Local conditions determine connectivity.'}}
    origin=with_failure_origin(candidate,{'provider':'arXiv','url':url})
    assert ('origin_fingerprint' in origin['native_mechanism']) is expected


def test_previous_arxiv_finding_is_resolved_against_its_frozen_source(tmp_path):
    store,project,run_id=prepare(tmp_path)
    try:
        def arxiv_work(query,limit,field_id=None):
            rows,attempts=public_search(query,limit,field_id)
            for row in rows:
                if row['taxonomy']['field']['id'].endswith('/22'):
                    identifier=int(sha256(query.encode()).hexdigest()[:8],16)%9999
                    row.update(doi='',url=f'https://arxiv.org/abs/2404.{identifier:04d}v2',provider='arXiv',
                               taxonomy=arxiv_taxonomy('eess.SY',22),taxonomy_provider='arXiv primary category',source_category='eess.SY')
            return rows,attempts

        run=DiscoveryEngine(store,project,run_id,model,arxiv_work,lambda:CATALOG).run()
        candidate=store.candidate(project,run['result']['published_candidate_ids'][0])
        assert candidate['native_mechanism']['origin_fingerprint']
        finding,_=record(store,project,candidate)
        frozen=store._candidate_for_finding(project,finding)
        old_native={key:value for key,value in frozen['native_mechanism'].items() if key!='origin_fingerprint'}
        previous={**frozen,'native_mechanism':old_native}
        frame=store.frame(project)
        payload={key:value for key,value in finding.items() if key not in ('id','created','sha256','tag','evidence_eligible')}
        payload.update(signature_version=4,signature=mapping_signature(previous,frame),
                       structural_scope=structural_scope_signature(previous),related_profile=None)
        with store.lab.tx():
            store.db.execute('UPDATE research_negative_findings SET payload=?,sha256=? WHERE id=?',
                             (canonical(payload),digest(payload),finding['id']))
        assert store.matching_negative(project,candidate,frame)['finding_id']==finding['id']
        assert structural_scope_signature(candidate) in store.possible_negative_scopes(project,frame)
        assert store.semantic_failure_history(project)[0]['profile']['source_key'].startswith('url:https://arxiv.org/abs/')
    finally:
        store.close()
