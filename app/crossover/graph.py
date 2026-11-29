"""Pure ID-based graph integrity. Completeness is not scientific equivalence."""
from copy import deepcopy
from app.serialization import digest


def native_graph_errors(native):
    entities=native['entities'];relations=native['relations'];errors=[]
    ids=[e['entity_id'] for e in entities];rids=[r['relation_id'] for r in relations]
    if len(set(ids))!=len(ids):errors.append('原生实体ID重复')
    if len(set(rids))!=len(rids):errors.append('原生关系ID重复')
    for r in relations:
        if r['from_entity_id'] not in ids or r['to_entity_id'] not in ids:
            errors.append('原生关系引用未登记实体ID：'+r['relation_id'])
    return errors


def closure(proposal,native):
    errors=[]
    if not native or proposal['native_id']!=native['native_id']:
        return {'accepted':False,'errors':['迁移未绑定冻结原生机制'],'repairable':False}
    errors.extend(native_graph_errors(native))
    source_ids={e['entity_id'] for e in native['entities']}
    edges={r['relation_id']:r for r in native['relations']}
    targets=[e['entity_id'] for e in proposal['target_entities']]
    if len(set(targets))!=len(targets):errors.append('目标实体ID重复')
    mapped=[m['source_entity_id'] for m in proposal['mapping']]
    target_mapped=[m['target_entity_id'] for m in proposal['mapping']]
    omitted=[m['source_entity_id'] for m in proposal['unmapped_entities']]
    if len(set(mapped))!=len(mapped):errors.append('来源实体映射重复')
    if len(set(target_mapped))!=len(target_mapped):errors.append('目标角色重复，需拆分或解释组合关系')
    if len(set(omitted))!=len(omitted) or set(mapped)&set(omitted):errors.append('来源实体同时映射及标记无法对应，或重复标记')
    if set(mapped)|set(omitted)!=source_ids:errors.append('原生实体未完整交代：每项须映射或明确标记无法对应')
    if set(target_mapped)!=set(targets):errors.append('目标实体与映射引用未闭合')
    mapping={m['source_entity_id']:m['target_entity_id'] for m in proposal['mapping']}
    used=[r['source_relation_id'] for r in proposal['relations']]
    unused=[r['source_relation_id'] for r in proposal['unmapped_relations']]
    if len(set(used))!=len(used) or len(set(unused))!=len(unused) or set(used)&set(unused):
        errors.append('来源关系重复迁移或同时标记无法对应')
    if set(used)|set(unused)!=set(edges):errors.append('原生关系未完整交代：每项须迁移或明确标记无法对应')
    for r in proposal['relations']:
        edge=edges.get(r['source_relation_id'])
        if not edge:
            errors.append('引用未登记原生关系ID：'+r['source_relation_id']);continue
        sf,st=edge['from_entity_id'],edge['to_entity_id']
        if sf not in mapping or st not in mapping:errors.append('关系端点缺少实体映射：'+r['source_relation_id'])
        elif mapping[sf]!=r['target_from_id'] or mapping[st]!=r['target_to_id']:
            errors.append('关系端点与实体ID映射不一致：'+r['source_relation_id'])
        if r['target_from_id'] not in targets or r['target_to_id'] not in targets:
            errors.append('关系引用未登记目标实体ID：'+r['source_relation_id'])
    return {'accepted':not errors,'errors':errors,'repairable':True,'scheme':'entity_ids_v1',
            'source_entities':len(source_ids),'mapped_entities':len(mapped),'unmapped_entities':len(omitted),
            'source_relations':len(edges),'mapped_relations':len(used),'unmapped_relations':len(unused),
            'native_graph_hash':digest({'entities':native['entities'],'relations':native['relations']}),
            'scientific_equivalence':'unknown'}


def as_legacy(proposal,native):
    """Reuse citation/direction rules with identifiers as graph keys, not labels."""
    p=deepcopy(proposal);n=deepcopy(native)
    edges={r['relation_id']:r for r in n['relations']}
    p['mapping']=[{'source_element':m['source_entity_id'],'target_element':m['target_entity_id'],
                   'preserved_relation':m['preserved_relation'],'extra_assumption':m['extra_assumption']} for m in p['mapping']]
    p['relations']=[{'source_from':edges[r['source_relation_id']]['from_entity_id'],
                     'source_to':edges[r['source_relation_id']]['to_entity_id'],
                     'source_direction':edges[r['source_relation_id']]['direction'],
                     'target_from':r['target_from_id'],'target_to':r['target_to_id'],
                     'target_direction':r['target_direction'],'basis':r['basis']} for r in p['relations']]
    n['entities']=[e['entity_id'] for e in n['entities']]
    n['relations']=[{'from_entity':r['from_entity_id'],'to_entity':r['to_entity_id'],'direction':r['direction']} for r in n['relations']]
    return p,n


def repair_preserves(original,repaired):
    editable={'target_entities','mapping','relations','unmapped_entities','unmapped_relations'}
    if {k:v for k,v in original.items() if k not in editable}!={k:v for k,v in repaired.items() if k not in editable}:return False
    # Repair may reconnect endpoints, never silently change a scientific direction.
    return [(r['target_direction'],r['basis']) for r in original['relations']]==[(r['target_direction'],r['basis']) for r in repaired['relations']]
