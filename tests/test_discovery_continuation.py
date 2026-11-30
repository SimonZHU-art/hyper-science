"""Regression for the live source_id_note failure and shared-budget continuation."""
from copy import deepcopy
import json
import httpx
import pytest
from app.connectors import ModelOutputError
from app.crossover import functions
from app.crossover.contracts import DiscoveryRequest
from app.crossover.engine import DiscoveryEngine
from app.crossover.exploration import authority_error
from app.store import ResearchStore
from test_active_crossover import BRIEF,FRAME,CATALOG,model,public_search


@pytest.fixture(autouse=True)
def catalog(monkeypatch):monkeypatch.setattr(functions,'field_catalog',lambda:deepcopy(CATALOG))


def test_non_authority_extra_note_gets_format_repair(tmp_path):
    store=ResearchStore(tmp_path/'lab.db');pid=store.create_project(BRIEF)['project']['id'];store.confirm_frame(pid,FRAME,True)
    config=DiscoveryRequest(consent_to_external_discovery=True,exploration_rounds=1).model_dump()
    rid=store.start_discovery(pid,config,'note')['id'];failed=False
    def extra(schema,prompt,payload,tokens):
        nonlocal failed
        if schema.__name__=='NativeSet' and not failed:
            failed=True
            raise ModelOutputError('extra field',{'total_tokens':17},'note-fixture','fixture',
                [{'field':['mechanisms',0,'source_id_note'],'type':'extra_forbidden'}],'{"source_id_note":"untrusted note"}')
        if 'original_input' in payload:return model(schema,prompt,payload['original_input'],tokens)
        return model(schema,prompt,payload,tokens)
    try:
        DiscoveryEngine(store,pid,rid,extra,public_search).run();r=store.discovery(pid,rid)['result']
        assert r['counts']['candidates']==1 and r['counts']['model_calls']==5
        assert r['repairs'][0]['outcome']=='repaired' and r['scientific_review']=='not_run'
    finally:store.close()


def test_authority_fields_remain_prohibited():
    for field in ['scientific_review','auto_execute','authorization','gates','approved']:
        error=ModelOutputError('invalid',{},None,'fixture',[{'field':['mechanisms',0,field],'type':'extra_forbidden'}])
        assert authority_error(error)
    assert not authority_error(ModelOutputError('note',{},None,'fixture',[{'field':['mechanisms',0,'source_id_note'],'type':'extra_forbidden'}]))


def test_continuation_reuses_pool_without_rebilling_agenda_and_preserves_shared_budget(tmp_path):
    store=ResearchStore(tmp_path/'lab.db');pid=store.create_project(BRIEF)['project']['id'];store.confirm_frame(pid,FRAME,True)
    config=DiscoveryRequest(consent_to_external_discovery=True,exploration_rounds=1).model_dump()
    parent=store.start_discovery(pid,config,'first')['id']
    def interrupted(schema,prompt,payload,tokens):
        if schema.__name__=='Synthesis':raise httpx.ReadTimeout('fixture interruption')
        return model(schema,prompt,payload,tokens)
    try:
        DiscoveryEngine(store,pid,parent,interrupted,public_search).run();previous=store.discovery(pid,parent)
        assert previous['result']['stop_reason']=='external_or_contract_failure'
        assert len(previous['result']['model_calls'])==3
        asset=store.save_discovery_asset(pid,parent,{'title':'中断工程快照','note':''})
        before=asset['sha256']
        with pytest.raises(ValueError,match='原预算'):
            store.start_discovery(pid,{**config,'continue_from':parent,'model_call_budget':29},'enlarge-budget')
        child=store.start_discovery(pid,{**config,'continue_from':parent},'continued')['id'];seen=[];queries=[]
        def track(schema,prompt,payload,tokens):
            seen.append(schema.__name__);return model(schema,prompt,payload,tokens)
        def search(q,n,field_id=None,*,min_year=None):
            queries.append((q,field_id,min_year));return public_search(q,n,field_id)
        DiscoveryEngine(store,pid,child,track,search).run();result=store.discovery(pid,child)['result']
        assert result['counts']['candidates']==1 and result['counts']['model_calls']==5
        assert seen==['Synthesis','Challenges']
        inherited={(log['query'],log.get('field_id'),log.get('min_year')) for log in previous['result']['search_log']}
        assert len(queries)==len(set(queries)) and not inherited.intersection(queries)
        assert {row['mode'] for row in result['prior_routes']['P1'] if row.get('query_id')}=={'direct','adjacent','recent'}
        assert len({c['call_id'] for c in result['model_calls']})==5
        assert store.db.execute('SELECT COUNT(*) FROM research_model_calls').fetchone()[0]==5
        assert store.discovery(pid,parent)['sha256']==previous['sha256'] and store.asset(pid,asset['id'])['sha256']==before
        assert result['continuation']['parent_id']==parent
        with pytest.raises(ValueError,match='已有续跑'):
            store.start_discovery(pid,{**config,'continue_from':parent},'fork-budget')
        assert store.start_discovery(pid,{**config,'continue_from':parent},'continued')['id']==child
    finally:store.close()
