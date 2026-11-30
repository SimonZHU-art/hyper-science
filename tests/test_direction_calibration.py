from copy import deepcopy
import io
import json
import subprocess
import sys
import zipfile

from fastapi.testclient import TestClient

from app.crossover.boundaries import axis_parameters, transformed_direction
from app.crossover.engine import DiscoveryEngine
from app.main import create_app
from test_active_crossover import CATALOG, model, prepare, public_search


POINTS=[{'source_value':0,'target_value':100,'source_unit':'mV','target_unit':'mV'},
        {'source_value':10,'target_value':90,'source_unit':'mV','target_unit':'mV'}]
METHOD={'mode':'same_dimension','source_unit':'mV','target_unit':'mV',
        'explanation':'The recorded pair uses the same electrical scale.'}


def test_reverse_both_axes_preserves_the_signed_relation():
    details={'points':POINTS}
    edge={'from_entity_id':'E1','to_entity_id':'E2'}
    assert axis_parameters(POINTS)=={'scale':'-1','offset':'100','sign':-1,'source_interval':['0','10'],
                                    'target_interval':['90','100']}
    assert transformed_direction('promotes',edge,{'E1':details})=='inhibits'
    assert transformed_direction('inhibits',edge,{'E2':details})=='promotes'
    assert transformed_direction('promotes',edge,{'E1':details,'E2':details})=='promotes'
    assert transformed_direction('associates',edge,{'E1':details})=='associates'


def test_calibrated_direction_needs_current_anchors_review_and_replays(tmp_path):
    store,pid,rid=prepare(tmp_path)
    try:
        DiscoveryEngine(store,pid,rid,model,public_search,lambda:CATALOG).run()
        cid=store.candidates(pid)[0]['id']
    finally:
        store.close()
    project=f'/api/projects/{pid}'
    path=project+f'/candidates/{cid}'
    with TestClient(create_app(tmp_path/'lab.db')) as client:
        client.headers['X-CSRF-Token']=client.get('/api/session').json()['csrf']
        quotes=[json.dumps(row) for row in POINTS]
        proof=client.post(project+'/sources',files={'file':('calibration.txt','\n'.join(quotes),'text/plain')},
                         data={'rights':'local calibration fixture'}).raise_for_status().json()
        anchors=[{'source_id':proof['id'],'locator':proof['pages'][0]['locator'],'quote':quote,'scope':'project_material'} for quote in quotes]
        request={'expected_version':1,'reason':'Evaluate an explicitly reverse-coded output',
                 'relation_changes':{'R1':{'target_direction':'inhibits','rationale':'The reported value is a reverse-coded measurement.'}},
                 'methods':{'E1':METHOD,'E2':METHOD}}
        # A sign edit with no transform remains a conflict.
        direct=client.post(path+'/transfer/versions',json=request).raise_for_status().json()
        assert direct['assessment']['rules']['DN02']=='not_met'
        assert client.post(path+'/decision',json={'action':'adopt','reason':'Try direct direction mismatch'}).status_code==422
        request['expected_version']=2
        request['calibrations']={'E2':{'anchors':anchors,'application_range':'Only the recorded electrical interval and instrumentation.'}}
        invalid=deepcopy(request)
        invalid['calibrations']['E2']['anchors'][1]['quote']=quotes[1].replace('mV','MV')
        assert client.post(path+'/transfer/versions',json=invalid).status_code==422
        invalid=deepcopy(request)
        invalid['calibrations']['E2']['anchors']=[anchors[0],anchors[0]]
        assert client.post(path+'/transfer/versions',json=invalid).status_code==422
        pending=client.post(path+'/transfer/versions',json=request).raise_for_status().json()
        assert not pending['current']['judgment']['accepted']
        assert pending['current']['direction_reference']['accepted']
        relation=pending['assessment']['relations'][0]
        assert relation['source']=='promotes' and relation['transformed']==relation['target']=='inhibits'
        assert pending['assessment']['rules']['DN02']=='unknown'
        assert pending['assessment']['axis_checks']['E2']['scale']=='-1'
        confirmed=client.post(path+'/transfer/reviews',json={
            'expected_version':3,'kind':'relation','subject':'R1','verdict':'met',
            'reason':'The displayed target axis is reverse-coded within the calibration interval.','evidence':anchors[0],
        }).raise_for_status().json()['assessment']
        assert confirmed['rules']['DN02']==confirmed['rules']['DN03']=='met'
        assert confirmed['claims']['empirical_equivalence']=='unknown' and not confirmed['auto_execute']
        saved=client.post(project+f'/discoveries/{rid}/assets',json={'candidate_id':cid,'title':'Reverse axis fixture',
            'note':'Freeze the source and target signs'}).raise_for_status().json()
        exported=client.get(project+f'/assets/{saved["id"]}/export').raise_for_status().content
        target=tmp_path/'replay'
        with zipfile.ZipFile(io.BytesIO(exported)) as bundle:
            bundle.extractall(target)
        check=subprocess.run([sys.executable,'recheck.py'],cwd=target,capture_output=True,timeout=30)
        assert check.returncode==0,check.stderr.decode(errors='replace')
        assert json.loads(check.stdout)['transfer_assessments_replayed']==1
        client.post(project+f'/sources/{proof["id"]}/review',json={'action':'exclude',
            'reason':'The instrument calibration needs rechecking'}).raise_for_status()
        withdrawn=client.get(path+'/transfer').raise_for_status().json()['assessment']
        assert withdrawn['rules']['DN02']=='unknown' and withdrawn['axis_checks']['E2']['reason']=='axis_evidence_excluded'
        tasks=client.get(project+'/revisit').raise_for_status().json()['tasks']
        assert any(item['kind']=='source_excluded' and item['candidate_id']==cid for item in tasks)
        assert client.get(project+f'/assets/{saved["id"]}').raise_for_status().json()['sha256']==saved['sha256']
