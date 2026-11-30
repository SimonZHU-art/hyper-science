from copy import deepcopy
import io
import json
import subprocess
import sys
import zipfile

from fastapi.testclient import TestClient

from app.crossover.contracts import DiscoveryRequest
from app.crossover.engine import DiscoveryEngine
from app.crossover.joint_design import joint_template
from app.main import create_app
from app.store import ResearchStore
from test_active_crossover import BRIEF, CATALOG, FRAME, QUOTE
from test_batched_exploration import rich_model, rich_search
from test_study_workspace import AVAILABILITY, directional


def seed(path):
    store=ResearchStore(path)
    project=store.create_project(BRIEF)['project']['id']
    store.confirm_frame(project,{**FRAME,'applicability':AVAILABILITY},True)
    config=DiscoveryRequest(consent_to_external_discovery=True,candidate_budget=2).model_dump()
    run=store.start_discovery(project,config,'joint-verification')
    result=DiscoveryEngine(store,project,run['id'],rich_model,rich_search,lambda:CATALOG).run()
    first,second=store.candidates(project)
    store.close()
    return project,result['id'],first,second


def combine(client, path, first, second):
    link={'source':first['id'],'target':second['id'],'source_role':'T1','target_role':'T2',
          'relationship':'The first condition supplies a perturbation measured by the second component.'}
    return client.post(path+'/transfer/versions',json={'expected_version':1,'reason':'Test a linked pair',
        'composition':{'components':[{'candidate_id':second['id'],'version':1}],'interfaces':[link],
                       'assumptions':['Apply the same measurement across all groups.'],
                       'conflict_notes':'Track each perturbation under the same evaluation scale.'}}).raise_for_status().json()


def study_request(first,second,workspace):
    prediction={**directional(first['native_mechanism']['source_id']),'source_scope':'discovery_source',
                'intervention':'Enable both named components under the matched conditions',
                'control':'Disable both named components and run the same sequence'}
    return {'expected_mapping_sha256':workspace['mapping_sha256'],'expected_version':0,
            'hypothesis':'The first mechanism helps the second only when both are active.',
            'competing_hypothesis':'Either component alone suffices to produce the same result.',
            'minimum_experiment':'Use a randomized sequence of four matched evaluation groups.',
            'resources':'The measurement and evaluation environment are available.',
            'predictions':[prediction],'joint_component_ids':[first['id'],second['id']]}


def authored_design(template):
    individual=[arm['id'] for arm in template['arms'] if arm['kind'] in ('single','omit')]
    controls={arm:f'Enable precisely the registered subset for control {index+1}.' for index,arm in enumerate(individual)}
    contrasts={arm:{'expected':'lower','competing':'unchanged','falsifier':'unchanged'} for arm in individual}
    checks={row['id']:{'comparator':row['comparators'][0],
            'failure_condition':'The same reduction appears with one interface endpoint disabled.'} for row in template['interfaces']}
    return {'prediction_index':0,'shared_conditions':'Same measurement instrument and held-out examples in each group.',
            'protocols':controls,'contrasts':contrasts,'interface_checks':checks}


def test_combination_uses_program_generated_individual_and_ablation_groups():
    components=[{'id':str(i),'version':1,'title':f'Mechanism {i}'} for i in range(1,5)]
    for size in (2,3,4):
        composition={'components':components[:size],'interfaces':[{'source':'1','target':'2','source_role':'A',
                     'target_role':'B','source_label':'Input','target_label':'Response','relationship':'Signal transfer'}]}
        expected={2:4,3:8,4:10}
        template=joint_template(composition)
        assert len(template['arms'])==expected[size]
        assert len({frozenset(arm['enabled']) for arm in template['arms']})==expected[size]
        assert all(arm['id'] not in ('baseline','combination') for arm in template['arms']
                   if arm['id'] in template['interfaces'][0]['comparators'])
        assert all(len(arm['enabled'])==size-1 for arm in template['arms'] if arm['kind']=='omit')


def test_joint_draft_cannot_pass_on_one_prediction_and_hooks_replay(tmp_path):
    db=tmp_path/'joint.db'
    pid,rid,first,second=seed(db)
    project=f'/api/projects/{pid}'
    candidate=project+f'/candidates/{first["id"]}'
    with TestClient(create_app(db)) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        combine(client,candidate,first,second)
        path=candidate+'/study'
        workspace=client.get(path).raise_for_status().json()
        body=study_request(first,second,workspace)
        saved=client.post(path+'/versions',json=body).raise_for_status().json()
        assert saved['study']['joint_plan']['issues']==['joint_design_missing']
        assert saved['study']['state']=='needs_exploration'
        body['expected_version']=1
        design=authored_design(workspace['joint_template'])
        bad=deepcopy(design)
        next(iter(bad['interface_checks'].values()))['comparator']='combination'
        assert client.post(path+'/versions',json={**body,'joint_design':bad}).status_code==422
        incomplete=deepcopy(design)
        for row in incomplete['contrasts'].values():
            row['competing']=row['expected']
        snapshot=client.post(path+'/versions',json={**body,'joint_design':incomplete}).raise_for_status().json()
        assert snapshot['study']['joint_plan']['issues']==['joint_no_component_contrast']
        assert snapshot['study']['state']=='needs_exploration'
        body['expected_version']=2
        done=client.post(path+'/versions',json={**body,'joint_design':design}).raise_for_status().json()
        assert done['study']['state']=='ready_for_comparison'
        plan=done['study']['joint_plan']
        assert len(plan['arms'])==4 and plan['measurement']['observable']==body['predictions'][0]['observable']
        assert plan['arms'][0]['protocol']==body['predictions'][0]['control']
        assert plan['arms'][1]['protocol']==body['predictions'][0]['intervention']
        assert not done['study']['auto_execute']
        item=client.post(project+f'/discoveries/{rid}/assets',json={'candidate_id':first['id'],
            'title':'Frozen combination fixture','note':'Test the complete comparison scope'}).raise_for_status().json()
        original=client.get(project+f'/assets/{item["id"]}/export').raise_for_status().content
        output=tmp_path/'research'
        with zipfile.ZipFile(io.BytesIO(original)) as bundle:
            bundle.extractall(output)
        result=subprocess.run([sys.executable,'recheck.py'],cwd=output,capture_output=True,timeout=30)
        assert result.returncode==0,result.stderr.decode(errors='replace')
        assert json.loads(result.stdout)['joint_designs_replayed']==1
        secondary=project+f'/candidates/{second["id"]}/transfer'
        client.post(secondary+'/reviews',json={'expected_version':1,'kind':'method','subject':'measurement',
            'verdict':'met','reason':'Check the secondary component observation',
            'evidence':{'source_id':second['native_mechanism']['source_id'],'locator':'abstract','quote':QUOTE,
                        'scope':'discovery_source'}}).raise_for_status()
        assert client.get(path).raise_for_status().json()['study']['reason']=='joint_component_changed'
        client.post(secondary+'/versions',json={
            'expected_version':1,'reason':'Update the component mapping and restart review'}).raise_for_status()
        stale=client.get(path).raise_for_status().json()['study']
        assert stale['reason']=='joint_component_changed' and stale['state']=='needs_exploration'
        assert client.post(candidate+'/decision',json={'action':'adopt','reason':'Try to use the stale plan'}).status_code==422
        assert client.get(project+f'/assets/{item["id"]}').raise_for_status().json()['sha256']==item['sha256']
