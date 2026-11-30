import io
import json
import subprocess
import sys
import zipfile
from copy import deepcopy

import pytest

from app.crossover.engine import DiscoveryEngine
from app.crossover.public_requirements import assess_public_requirements
from app.exporting import export_asset
from app.store import ResearchStore
from test_active_crossover import BRIEF, CATALOG, CONFIG, FRAME, model, public_search
from test_batched_exploration import rich_model
from test_hybrid_recall import ABSENT, GRAPH


@pytest.mark.parametrize(('statement','expected'), [
    ('The components require randomized assignment.', 'not_met'),
    ('The components require the absence of randomized assignment.', 'met'),
    ('Other components require randomized assignment.', None),
    ('The components may require randomized assignment.', None),
    ('The components require randomized assignment or matched controls.', None),
    ('The components require randomized assignment. The components do not require randomized assignment.', 'unknown'),
    ('The components require randomized assignment and calibrated measurements.', 'not_met'),
])
def test_explicit_prerequisite_parser_uses_named_subject_and_qualified_wording(statement, expected):
    source={'id':'S1','abstract':statement}
    checks=assess_public_requirements({'source_object':'components'},source,{'applicability':[ABSENT]})
    result=next((check for check in checks if check['key']=='randomized_assignment'),None)
    assert (result['status'] if result else None)==expected
    if result:
        assert all(quote in statement for quote in result['evidence']['quotes'])
        assert assess_public_requirements({'source_object':'components'},source,{})[-1]['status']=='unknown'
    translated=assess_public_requirements({'source_object':'抽样机制'},{'id':'S2','abstract':'抽样机制必须具备随机分组。'}, {'applicability':[ABSENT]})
    assert translated[0]['evidence']['quotes']==['抽样机制必须具备随机分组。']
    assert translated[0]['status']=='not_met'


def run_screening(tmp_path, articles, *, budget=2):
    store=ResearchStore(tmp_path/'screening.db')
    pid=store.create_project(BRIEF)['project']['id']
    store.confirm_frame(pid,{**FRAME,'applicability':[ABSENT]},True)
    run=store.start_discovery(pid,{**CONFIG,'native_budget':budget,'results_per_query':8},'screened')
    sent=[]
    extracts=[]

    def search(query,limit,field_id=None):
        if field_id not in (None,22):
            return [],[{'provider':'fixture','status':'completed','count':0}]
        results,attempts=public_search('fixture '+query,limit,field_id)
        if field_id==22:
            return [{**results[0],**source,'abstract':results[0]['abstract']+' '+statement}
                    for source,statement in articles],attempts
        return results,attempts

    def perform(schema,prompt,payload,tokens):
        assert ABSENT['reason'] not in json.dumps(payload)
        if schema.__name__=='Agenda':
            result=model(schema,prompt,payload,tokens)
            result['data']['target_graph']=GRAPH
            return result
        if schema.__name__=='NativeSet':
            assert set(payload)=={'sources'}
            extracts.extend(source['id'] for source in payload['sources'])
            result=model(schema,prompt,payload,tokens)
            base=result['data']['mechanisms'][0]
            cards=[]
            for source in payload['sources']:
                card={**deepcopy(base),'source_id':source['id'],'title':source['title'],
                      'mechanism':'A reserve path sustains delivered service during local outages.'}
                card['entities'][0]['label']='standby rack'
                card['entities'][1]['label']='delivered service'
                cards.append(card)
            result['data']['mechanisms']=cards
            return result
        if schema.__name__=='Synthesis':
            assert all('recall_preconditions' not in item for item in payload['native_mechanisms'])
            sent.extend(item['source_id'] for item in payload['native_mechanisms'])
        return rich_model(schema,prompt,payload,tokens)

    completed=DiscoveryEngine(store,pid,run['id'],perform,search,lambda:CATALOG).run()
    assert completed['state']=='completed',completed
    return store,pid,completed,sent,extracts


@pytest.mark.parametrize('has_alternative',[True,False])
def test_public_conflict_cannot_take_the_only_mapping_slot(tmp_path,has_alternative):
    articles=[({'doi':'10.5555/near','title':'内部组件与输出分数'},'The components require randomized assignment.')]
    if has_alternative:
        articles.append(({'doi':'10.5555/distant','title':'Emergency reserve routing'},'The components require calibrated measurements.'))
    store,pid,run,sent,_=run_screening(tmp_path,articles,budget=1)
    try:
        result=run['result']
        blocked=result['native_rejected'][0]
        assert blocked['qualification']['accepted'] and blocked['exploration_status']=='blocked_precondition'
        check=blocked['recall_preconditions'][0]
        assert check['status']=='not_met' and check['evidence']['quotes']==['The components require randomized assignment.']
        assert result['recall']['public_filters'][blocked['native_id']]['status']=='blocked_precondition'
        assert blocked['source_id'] not in sent
        if has_alternative:
            assert len(sent)==len(store.candidates(pid))==1
            selected=store.candidates(pid)[0]
            assert selected['native_mechanism']['recall_preconditions'][0]['status']=='unknown'
            ranking=result['recall']['mapping_batches'][0]['records']
            assert ranking[0]['exact_typed_graph'] and ranking[0]['dispatch_rank']==1 and ranking[0]['lexical']==0
        else:
            assert not sent and result['counts']['candidates']==0
        asset=store.save_discovery_asset(pid,run['id'],{'title':'公开前提的回放测试','note':''})
        with zipfile.ZipFile(io.BytesIO(export_asset(store,pid,asset['id']))) as archive:
            archive.extractall(tmp_path/'portable')
        checked=subprocess.run([sys.executable,'recheck.py'],cwd=tmp_path/'portable',capture_output=True,timeout=25)
        assert checked.returncode==0,checked.stderr.decode(errors='replace')
        assert json.loads(checked.stdout)['public_prerequisites_replayed']==len(articles)
    finally:
        store.close()


def test_public_version_dedup_keeps_different_prerequisites_and_linked_sources(tmp_path):
    articles=[
        ({'doi':'10.5555/original','title':'Redundant assembly'},'The components require calibrated measurements.'),
        ({'doi':'10.5555/mirror','title':'Redundant assembly mirror',
          'version_links':[{'relation':'is-version-of','doi':'10.5555/original'}]}, 'The components require calibrated measurements.'),
        ({'doi':'10.5555/preprint','title':'Redundant assembly preprint',
          'version_links':[{'relation':'is-preprint-of','doi':'10.5555/original'}]}, 'The components require calibrated measurements. An appendix is forthcoming.'),
        ({'doi':'10.5555/revision','title':'Redundant assembly alternate scope',
          'version_links':[{'relation':'is-version-of','doi':'10.5555/original'}]}, 'The components require the absence of randomized assignment.'),
    ]
    store,pid,run,sent,extracts=run_screening(tmp_path,articles)
    try:
        result=run['result']
        source_ids={row['doi']:row['id'] for row in result['sources']}
        aliases={source_ids['10.5555/original'],source_ids['10.5555/mirror']}
        assert len(aliases.intersection(extracts))==1
        assert source_ids['10.5555/revision'] in sent and len(sent)==2
        duplicate=next(row for row in result['recall']['public_filters'].values() if row['status']=='duplicate_public_mechanism')
        assert source_ids['10.5555/preprint'] in {duplicate['source_id'],duplicate['representative_source_id']}
        assert {duplicate['source_id'],duplicate['representative_source_id']} & aliases
        assert len(store.candidates(pid))==2
    finally:
        store.close()
