import io
import json
import subprocess
import sys
import zipfile
from copy import deepcopy

from fastapi.testclient import TestClient

from app.crossover.increment import assess_increment
from app.evidence import public_source_key
from app.main import create_app
from app.serialization import digest
from test_fulltext_evidence import DOI, JATS, LICENSE, QUOTE
from test_study_workspace import build, directional, search_current


def indexed_search(query, limit, field_id=None, *, min_year=None):
    items, attempts = search_current(query, limit, field_id, min_year=min_year)
    return [{**item, 'doi': '10.5555/' + digest(item['title'])[:24]} for item in items], attempts


def import_article(store, project, doi):
    return store.ingest(project, doi.split('/')[-1]+'.xml', JATS.replace(DOI.encode(), doi.encode()),
                        LICENSE, 'open_access_fulltext', {'doi': doi, 'provider': 'Europe PMC'})


def test_scoped_prior_work_comparison_and_frozen_verdict(tmp_path):
    store, pid, discovery = build(tmp_path, search=indexed_search)
    try:
        candidate = store.candidates(pid)[0]
        prior = candidate['prior_work']
        assert prior['state'] == 'overlap_to_verify'
        prior_id = next(row['source_id'] for row in prior['matrix'] if row.get('typed_structure_match'))
        work = next(row for row in discovery['result']['sources'] if row['id']==prior_id)
        original = import_article(store, pid, work['doi'])
        another = import_article(store, pid, DOI)
        page = next(page for page in original['pages'] if QUOTE in page['text'])
        evidence = {'source_id': original['id'], 'locator': page['locator'], 'quote': QUOTE, 'scope': 'project_material'}
    finally:
        store.close()

    root = f'/api/projects/{pid}'
    path = root + f'/candidates/{candidate["id"]}'
    policy = {'expected_version': 1, 'kind': 'method', 'subject': 'increment_review', 'verdict': 'met',
              'reason': '已对照同题工作的正文方法和同一观测量的竞争预测。', 'evidence': evidence}
    prediction = {**directional(prior_id), 'source_scope': 'discovery_source'}
    contrast = {'prior_source_id': prior_id, 'relation': 'distinct', 'increment': 'prediction',
                'prior_method': prediction['control'], 'prediction_index': 0,
                'research_difference': '与原有干预对照比较，检验组合干预是否出现更低的模型输出。',
                'remaining_question': '在新样本中能否复核这个对照差异？', 'evidence': evidence}
    proposal = {'expected_mapping_sha256': candidate['transfer_sha256'], 'expected_version': 0,
                'hypothesis': '组合干预在留出任务中降低输出得分。',
                'competing_hypothesis': '控制条件后两项干预没有明显差异。',
                'minimum_experiment': '采用同一评分和数据范围重复两种比较。', 'resources': '已登记本地测试环境。',
                'predictions': [prediction], 'prior_contrasts': [contrast]}

    with TestClient(create_app(tmp_path/'study.db')) as client:
        client.headers['X-CSRF-Token'] = client.get('/api/session').json()['csrf']

        def verdict():
            rows=client.get(root+'/comparison',params={'discovery_id':discovery['id']}).raise_for_status().json()['items']
            return rows[0]['assessment']['rules']['DN06']

        def freeze(body):
            return client.post(path+'/study/versions',json=body)

        assert verdict() == 'unknown'
        assert client.post(path+'/transfer/reviews',json=policy).status_code == 422
        mismatch = {**contrast,'evidence':{**evidence,'source_id':another['id']}}
        assert freeze({**proposal,'prior_contrasts':[mismatch]}).status_code == 422
        assert freeze({**proposal,'prior_contrasts':[{**contrast,'prior_method':'Irrelevant baseline'}]}).status_code == 422
        forged = {**contrast,'evidence':{**evidence,'quote':'This sentence is absent from the original material.'}}
        assert freeze({**proposal,'prior_contrasts':[forged]}).status_code == 422
        study = freeze(deepcopy(proposal)).raise_for_status().json()['study']
        assert study['increment_comparison']['state'] == 'documented_difference'
        assert study['increment_comparison']['originality'] == 'not_assessed'
        assert assess_increment({**prior,'coverage':[]}, study['plan']['prior_contrasts'], study['predictions'],[])['state']=='needs_evidence'
        assert verdict() == 'unknown'
        approval = {**policy,'expected_study_sha256':study['plan']['sha256']}
        client.post(path+'/transfer/reviews',json=approval).raise_for_status()
        assert verdict() == 'met'

        snapshot = client.post(root+f'/discoveries/{discovery["id"]}/assets',
            json={'title':'有可定位依据的差异','note':'','candidate_id':candidate['id']}).raise_for_status().json()
        raw = client.get(root+f'/assets/{snapshot["id"]}/export').raise_for_status().content
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            archive.extractall(tmp_path/'portable')
        checked = subprocess.run([sys.executable,'recheck.py'],cwd=tmp_path/'portable',capture_output=True,timeout=20)
        assert checked.returncode == 0, checked.stderr.decode(errors='replace')
        assert json.loads(checked.stdout)['prior_comparisons_replayed'] == 1

        revision = {**proposal,'expected_version':1,'minimum_experiment':'在另一组冻结输入上重复同一套有限比较。'}
        current = freeze(revision).raise_for_status().json()['study']
        assert verdict() == 'unknown'
        assert client.post(path+'/transfer/reviews',json=approval).status_code == 422
        client.post(path+'/transfer/reviews',json={**approval,'expected_study_sha256':current['plan']['sha256']}).raise_for_status()
        assert verdict() == 'met'

        same = {**contrast,'relation':'same_method','prediction_index':None,'increment':'undetermined'}
        recorded = freeze({**proposal,'expected_version':2,'prior_contrasts':[same]}).raise_for_status().json()['study']
        assert recorded['increment_comparison']['state'] == 'documented_overlap'
        assert verdict() == 'not_met'
        assert client.post(path+'/decision',json={'action':'adopt','reason':'准备登记新探索'}).status_code == 422

        client.post(root+f'/sources/{original["id"]}/review',json={'action':'exclude','reason':'该正文材料已撤回使用。'}).raise_for_status()
        assert verdict() == 'unknown'
        revisit = client.get(root+'/revisit').raise_for_status().json()['tasks']
        assert any(item['source_key']==public_source_key(work) and item['kind']=='source_excluded' for item in revisit)
        assert client.get(root+f'/assets/{snapshot["id"]}').json()['sha256'] == snapshot['sha256']
