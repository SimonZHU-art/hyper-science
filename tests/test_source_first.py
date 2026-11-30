"""Cross-discipline regressions; synthetic engineering fixtures, not efficacy."""
from copy import deepcopy
import pytest
from app.crossover import functions
from app.crossover.engine import DiscoveryEngine
from test_active_crossover import prepare,model,public_search,proposal,CATALOG


@pytest.fixture(autouse=True)
def fixture_catalog(monkeypatch):monkeypatch.setattr(functions,'field_catalog',lambda:deepcopy(CATALOG))


def test_native_extraction_does_not_receive_target_or_prior_decisions(tmp_path):
    s,pid,rid=prepare(tmp_path);seen=[]
    def inspect(schema,prompt,payload,tokens):
        if schema.__name__=='NativeSet':seen.append(deepcopy(payload))
        return model(schema,prompt,payload,tokens)
    try:
        DiscoveryEngine(s,pid,rid,inspect,public_search).run()
        assert seen and set(seen[0])=={'sources'}
        assert all(not ({'discovered_by','routes','query','requested_field_id'}&set(source)) for source in seen[0]['sources'])
        c=s.candidates(pid)[0]
        assert c['mechanism']['title']==c['native_mechanism']['title']
        assert c['mechanism']['domain']=='Engineering' and c['source_relation']=='cross_domain_candidate'
        assert s.discovery(pid,rid)['result']['coverage']['status']=='partial'
    finally:s.close()


@pytest.mark.parametrize('fault',['same_field','same_system','missing_taxonomy','unknown_system'])
def test_adjacent_or_unclassified_material_cannot_fill_crossover_quota(tmp_path,fault):
    s,pid,rid=prepare(tmp_path)
    def search(q,n,*args):
        records,attempts=public_search(q,n,*args)
        for record in records:
            if fault=='same_field':record['taxonomy']['field']={'id':'https://openalex.org/fields/17','display_name':'Computer Science'}
            if fault=='missing_taxonomy':record['taxonomy']={}
        return records,attempts
    def propose(schema,prompt,payload,tokens):
        result=model(schema,prompt,payload,tokens)
        if schema.__name__=='NativeSet' and fault in ('same_system','unknown_system'):
            result['data']['mechanisms'][0]['system_kind']='artificial_computation' if fault=='same_system' else 'other'
        return result
    try:
        DiscoveryEngine(s,pid,rid,propose,search).run();r=s.discovery(pid,rid)
        assert r['state']=='completed' and r['result']['counts']['candidates']==0
        assert r['result']['coverage']['status']=='partial' and not s.candidates(pid)
        if fault in ('same_system','unknown_system'):assert r['result']['counts']['references']==1
    finally:s.close()


@pytest.mark.parametrize('fault',['native_quote','changed_source_entity','changed_source_relation','unknown_native'])
def test_source_mechanism_cannot_be_invented_or_rewritten_during_transfer(tmp_path,fault):
    s,pid,rid=prepare(tmp_path)
    def corrupt(schema,prompt,payload,tokens):
        result=model(schema,prompt,payload,tokens)
        if schema.__name__=='NativeSet' and fault=='native_quote':result['data']['mechanisms'][0]['mechanism_quote']='No source ever said this fabricated mechanism.'
        if schema.__name__=='Synthesis':
            p=result['data']['candidates'][0]
            if fault=='changed_source_entity':p['entity_choices']['E999']=p['entity_choices'].pop('E1')
            if fault=='changed_source_relation':p['relation_choices']['R999']=p['relation_choices'].pop('R1')
            if fault=='unknown_native':p['native_id']='UNREGISTERED'
        return result
    try:
        DiscoveryEngine(s,pid,rid,corrupt,public_search).run();r=s.discovery(pid,rid)
        assert r['state']=='completed' and r['result']['counts']['candidates']==0
        assert r['result']['native_rejected'] or r['result']['rejected']
    finally:s.close()


def test_target_keyword_cannot_be_smuggled_into_source_queries(tmp_path):
    s,pid,rid=prepare(tmp_path)
    def plan(schema,prompt,payload,tokens):
        result=model(schema,prompt,payload,tokens)
        if schema.__name__=='Agenda':result['data']['queries'][1]['query']='language model redundancy engineering'
        return result
    try:
        DiscoveryEngine(s,pid,rid,plan,public_search).run();r=s.discovery(pid,rid)
        assert not any(l['query']=='language model redundancy engineering' for l in r['result']['search_log'])
        assert any('language model redundancy engineering' in gap for gap in r['result']['gaps'])
    finally:s.close()


def test_portfolio_coverage_uses_actual_indexed_source_fields(tmp_path):
    s,pid,rid=prepare(tmp_path)
    def diverse(schema,prompt,payload,tokens):
        result=model(schema,prompt,payload,tokens)
        if schema.__name__=='NativeSet':
            one=result['data']['mechanisms'][0];two=deepcopy(one)
            second=next(src for src in payload['sources'] if src['taxonomy']['field']['id'].endswith('/11'))
            two.update(native_id='N2',source_id=second['id'],system_kind='ecosystem',title='生态群落冗余与系统维持')
            result['data']['mechanisms'].append(two)
        if schema.__name__=='Synthesis':
            p=proposal({**payload,'native_mechanisms':[payload['native_mechanisms'][1]]});p['draft_id']='P2'
            p['source_domain']='伪装成同一个学科的模型标签'
            result['data']['candidates'].append(p)
        return result
    try:
        DiscoveryEngine(s,pid,rid,diverse,public_search).run();r=s.discovery(pid,rid)
        assert r['result']['counts']['candidates']==2 and r['result']['coverage']['source_fields']==2
        assert r['result']['coverage']['status']=='met'
        assert {c['mechanism']['domain'] for c in s.candidates(pid)}=={'Engineering','Agricultural and Biological Sciences'}
    finally:s.close()
