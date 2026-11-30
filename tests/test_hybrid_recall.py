from copy import deepcopy
import json

import pytest

from app.crossover.engine import DiscoveryEngine
from app.crossover.recall import rank_mechanisms
from app.store import ResearchStore
from test_active_crossover import BRIEF, CATALOG, CONFIG, FRAME, model, public_search


GRAPH = {'entities':[{'entity_id':'T1','label':'内部组件','role_type':'component'},
                     {'entity_id':'T2','label':'输出分数','role_type':'observable'}],
         'relations':[{'relation_id':'L1','from_entity_id':'T1','to_entity_id':'T2','direction':'promotes'}]}
REQUIRED = {'key':'randomized_assignment','value':'present','reason':'The source mechanism needs randomized assignment.'}
ABSENT = {'key':'randomized_assignment','value':'absent','reason':'Access is limited to a fixed observational corpus.'}


def test_recall_prioritizes_graph_without_shared_words_and_filters_conflict():
    distant = deepcopy(GRAPH)
    for item, label in zip(distant['entities'], ('spare unit','service continuity')):
        item['label']=label
    distant.update(title='Standby substitution',mechanism='A reserve path preserves an operating output.')
    similar = {**distant,'title':'内部组件与输出分数','mechanism':'内部组件保持输出分数'}
    quiet_embed=lambda query, documents: ([None]*len(documents), {'status':'unavailable'})
    entries=[{'id':'misleading','content':similar,'requirements':[REQUIRED]}, {'id':'different','content':distant}]
    agenda={'abstraction':'组件的损失可能影响整体功能','target_graph':GRAPH}
    ordered, report = rank_mechanisms(BRIEF,{**FRAME,'applicability':[ABSENT]},agenda,entries,embed=quiet_embed)
    assert [item['id'] for item in ordered]==['different']
    assert ordered[0]['lexical']==0 and ordered[0]['exact_typed_graph']
    assert ordered[0]['lanes']==['structure']
    assert report['records'][0]['status']=='blocked_precondition'
    assert report['records'][0]['requirements'][0]['status']=='not_met'
    ordered, _ = rank_mechanisms(BRIEF,FRAME,agenda,entries,embed=quiet_embed)
    assert len(ordered)==2 and ordered[0]['requirements'][0]['status']=='unknown'


def make_card(store, *, requirements=(), title=None, allow_external_use=False):
    owner=store.create_project(BRIEF)['project']['id']
    store.confirm_frame(owner,FRAME,True)
    run=store.start_discovery(owner,CONFIG,'library-source')
    result=DiscoveryEngine(store,owner,run['id'],model,public_search,lambda:CATALOG).run()['result']
    native=result['native_mechanisms'][0]
    source=next(item for item in result['sources'] if item['id']==native['source_id'])
    card=store.capture_discovered_mechanism(owner,run['id'],native['native_id'])
    content={**card['content'],'requirements':list(requirements)}
    if title:
        content['title']=title
    if content!=card['content']:
        card=store.revise_mechanism(owner,card['id'],{'action':'revise','expected_version':card['version'],
            'reason':'Verified fixture revision','share_workspace':False,'content':content})
    card=store.revise_mechanism(owner,card['id'],{'action':'verify','expected_version':card['version'],
        'reason':'Checked public abstract and graph','share_workspace':True,'content':None,
        'allow_external_use':allow_external_use})
    return owner, card, source


def test_shared_mechanism_enters_mapping_without_new_public_hit_and_withdrawal_blocks_reuse(tmp_path):
    store=ResearchStore(tmp_path/'recall.db')
    try:
        owner,card,origin=make_card(store)
        user=store.create_project(BRIEF)['project']['id']
        store.confirm_frame(user,FRAME,True)

        def omit_origin(query,limit,fid=None):
            hits, receipts=public_search(query,limit,fid)
            return [source for source in hits if source['doi']!=origin['doi']], receipts

        def observed_model(schema,prompt,payload,tokens):
            if schema.__name__=='Agenda':
                result=model(schema,prompt,payload,tokens)
                result['data']['target_graph']=GRAPH
                return result
            if schema.__name__=='Synthesis':
                assert all('registry_ref' not in mechanism for mechanism in payload['native_mechanisms'])
                assert 'Checked public abstract and graph' not in json.dumps(payload)
            if schema.__name__=='NativeSet' and not any(s['doi']==origin['doi'] for s in payload['sources']):
                return {'data':{'mechanisms':[],'gaps':[]}, 'usage':{},'external_receipt_id':'fixture'}
            return model(schema,prompt,payload,tokens)

        run=store.start_discovery(user,CONFIG,'reuse')
        finished=DiscoveryEngine(store,user,run['id'],observed_model,omit_origin,lambda:CATALOG).run()
        assert finished['state']=='completed'
        assert finished['result']['recall']['library']['records'][0]['status']=='reused'
        candidate=store.candidates(user)[0]
        ref=candidate['native_mechanism']['registry_ref']
        assert ref=={'id':card['id'],'version':card['version'],'sha256':card['sha256']}
        store.revise_mechanism(owner,card['id'],{'action':'withdraw','expected_version':card['version'],
            'reason':'Public source interpretation changed','share_workspace':False,'content':None})
        with pytest.raises(ValueError,match='机制卡已修订'):
            store.decide(user,candidate['id'],{'action':'adopt','reason':'Review the experiment'})
        assert store.discovery(user,run['id'])['sha256']==finished['sha256']
    finally:
        store.close()


@pytest.mark.parametrize('alternate_version',[False,True])
def test_conflicting_origin_is_filtered_even_when_public_search_returns_it_again(tmp_path,alternate_version):
    store=ResearchStore(tmp_path/'conditions.db')
    try:
        _, card, origin = make_card(store,requirements=[REQUIRED],title='Private annotation only')
        user=store.create_project(BRIEF)['project']['id']
        store.confirm_frame(user,{**FRAME,'applicability':[ABSENT]},True)

        def observed_model(schema,prompt,payload,tokens):
            assert 'Private annotation only' not in json.dumps(payload)
            assert ABSENT['reason'] not in json.dumps(payload)
            return model(schema,prompt,payload,tokens)

        def search(query,limit,field_id=None):
            hits,attempts=public_search(query,limit,field_id)
            if alternate_version:
                for item in hits:
                    if item['doi']==origin['doi']:
                        item.update(doi='10.5555/linked-preprint',
                                    version_links=[{'relation':'is-preprint-of','doi':origin['doi']}])
            return hits,attempts

        run=store.start_discovery(user,CONFIG,'conflict')
        finished=DiscoveryEngine(store,user,run['id'],observed_model,search,lambda:CATALOG).run()
        result=finished['result']
        assert finished['state']=='completed' and result['counts']['candidates']==0
        assert result['recall']['library']['records'][0]['status']=='blocked_precondition'
        rejected=result['native_rejected'][0]
        assert rejected['registry_ref']['id']==card['id']
        assert rejected['recall_preconditions'][0]['status']=='not_met'
        if alternate_version:
            assert result['recall']['public_filters'][rejected['native_id']]['status']=='blocked_precondition'
    finally:
        store.close()
