from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from app.main import create_app
from test_study_workspace import build, directional


QUOTE = 'The archived controls allow a domain reviewer to isolate the mechanism.'


def proof_and_plan(client, pid, candidate, *, trial_specification=None):
    project = f'/api/projects/{pid}'
    path = project+f'/candidates/{candidate["id"]}'
    proof = client.post(project+'/sources', files={'file':('controls.txt',QUOTE,'text/plain')},
                        data={'rights':'fixture restricted to the local workspace'}).raise_for_status().json()
    evidence = {'source_id':proof['id'],'locator':proof['pages'][0]['locator'],'quote':QUOTE}
    method = {'mode':'same_dimension','source_unit':'dimensionless','target_unit':'dimensionless',
              'explanation':'Both fixture quantities are normalized count ratios.'}
    revised = client.post(path+'/transfer/versions', json={
        'expected_version':1,'reason':'Freeze reviewed measurements for the fixture',
        'methods':{item['source_entity_id']:method for item in candidate['proposal']['mapping']},
    }).raise_for_status().json()
    for subject in ('source_support','scale','boundary','conservation_or_identification',
                    'measurement','necessary_conditions','mechanism_conflict'):
        client.post(path+'/transfer/reviews', json={'expected_version':2,'kind':'method','subject':subject,
                    'verdict':'met','reason':'Scoped review against controllable measurements',
                    'evidence':{**evidence,'scope':'project_material'}}).raise_for_status()
    source = next(row['source_id'] for row in candidate['prior_work']['matrix'] if row.get('anchor'))
    client.post(path+'/study/versions',json={
        'expected_mapping_sha256':revised['current']['sha256'],'expected_version':0,
        'purpose':'known_reconstruction','reconstruction_source_id':source,
        'hypothesis':'The compensation mechanism produces lower output scores.',
        'competing_hypothesis':'If component selection is irrelevant scores remain stable.',
        'minimum_experiment':'Compare retained and disabled components on frozen examples.',
        'resources':'Controlled model and held-out examples.',
        'predictions':[{**directional(source),'source_scope':'discovery_source'}],
        'effort':{'hours':2,'compute':'local CPU','equipment':'recorded instrument','opportunity_cost':'one baseline run',
                  'stop_rule':'Stop when either run reaches the fixture resource cap.'},
        'trial_specification':trial_specification,
    }).raise_for_status()
    return path,evidence


def register(client, project, key, name='A. Reviewer'):
    response = client.post(project+'/reviewers',json={'name':name,'expertise':'measurement and experimental design',
                           'public_key':key.public_key().public_bytes_raw().hex(),'verified_identity':True})
    return next(row['id'] for row in response.raise_for_status().json() if row['name']==name)


def prepare_review(client, path, reviewer, evidence, verdict='met'):
    return client.post(path+'/authority/review-requests',json={**evidence,'reviewer_id':reviewer,'verdict':verdict,
        'reason':'Independent classification of the frozen fixture conditions.','conflict_free':True})


def test_version_bound_review_selection_and_action_permission_are_independent(tmp_path):
    store,pid,_ = build(tmp_path)
    candidate = store.candidates(pid)[0]
    store.close()
    project = f'/api/projects/{pid}'
    with TestClient(create_app(tmp_path/'study.db')) as client:
        client.headers['X-CSRF-Token'] = client.get('/api/session').json()['csrf']
        path,evidence = proof_and_plan(client,pid,candidate)
        authority = client.get(path+'/authority').raise_for_status().json()
        assert authority['scope']['formal_rules'] == {f'DN{index:02d}':'met' for index in range(7)}
        assert authority['summary']['DN07'] == authority['summary']['DN08'] == 'unknown'
        grant = {'expected_scope':authority['summary']['scope_sha256'],'maximum_hours':1,
                 'valid_for_days':2,'reason':'Run one manual comparison within the frozen limit',
                 'confirm_manual_validation':True}
        assert client.post(path+'/authority/grants',json=grant).status_code == 422
        reviewer_key = Ed25519PrivateKey.generate()
        rid = register(client,project,reviewer_key)
        assert prepare_review(client,path,rid,{**evidence,'locator':'wrong page'}).status_code == 422
        entry = prepare_review(client,path,rid,evidence).raise_for_status().json()['reviews'][0]
        signature = {'request_id':entry['id'],'signature':reviewer_key.sign(entry['canonical_payload'].encode()).hex()}
        assert client.post(path+'/authority/signatures',json={**signature,'signature':'00'*64}).status_code == 422
        signed = client.post(path+'/authority/signatures',json=signature).raise_for_status().json()
        assert signed['summary']['DN07'] == 'met' and signed['summary']['DN08'] == 'unknown'
        assert signed['reviews'][0]['current_scope']
        assert client.post(path+'/authority/signatures',json=signature).status_code == 422
        assert client.post(path+'/authority/grants',json=grant).status_code == 422
        client.post(path+'/decision',json={'action':'adopt','reason':'Choose this frozen plan for review'}).raise_for_status()
        assert client.post(path+'/authority/grants',json={**grant,'maximum_hours':3}).status_code == 422
        granted = client.post(path+'/authority/grants',json=grant).raise_for_status().json()
        assert granted['summary']['manual_validation'] and granted['summary']['DN08'] == 'met'
        frozen = client.get(path+'/decision').raise_for_status().json()['assessment']
        assert frozen['gate'] == 'needs_review' and frozen['rules']['DN08'] == 'unknown'
        comparison = client.get(project+'/comparison').raise_for_status().json()
        assessment = next(row['assessment'] for row in comparison['items'] if row['id']==candidate['id'])
        assert assessment['gate'] == 'manual_authorized' and not assessment['auto_execute']
        assert assessment['decision_scope'] == 'manual_validation' and assessment['anchors']['structure']['level'] == 3

        contrary_key = Ed25519PrivateKey.generate()
        other = register(client,project,contrary_key,'B. Reviewer')
        contrary = next(row for row in prepare_review(client,path,other,evidence,'not_met').raise_for_status().json()['reviews']
                        if row['reviewer_name']=='B. Reviewer')
        rebuttal = {'request_id':contrary['id'],'signature':contrary_key.sign(contrary['canonical_payload'].encode()).hex()}
        conflict = client.post(path+'/authority/signatures',json=rebuttal).raise_for_status().json()
        assert conflict['summary']['DN07'] == 'not_met' and conflict['summary']['DN08'] == 'unknown'
        client.post(project+f'/reviewers/{other}/revoke', json={'reason':'The reviewer withdrew from this project'}).raise_for_status()
        client.post(path+'/transfer/versions',json={'expected_version':2,'reason':'Reassess changed mapping scope'}).raise_for_status()
        changed = client.get(path+'/authority').raise_for_status().json()
        assert changed['summary']['DN07'] == changed['summary']['DN08'] == 'unknown'
        assert len(changed['reviews']) == 2 and len(changed['authorizations']) == 1
        assert all(not item['current_scope'] for item in changed['reviews'])
