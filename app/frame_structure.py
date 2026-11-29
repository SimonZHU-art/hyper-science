"""Researcher-confirmed target roles and relationships, kept in the frame version."""
from collections import defaultdict

from app.evidence import normalized_text
from app.serialization import digest


ROLE_KINDS = {'entity', 'variable', 'observable', 'resource'}
QUANTIFIED_KINDS = {'variable', 'observable', 'resource'}


def validate_target_structure(frame):
    items = frame.get('review_items', [])
    roles = {}
    claimed = set()
    terms = {normalized_text(label) for label in [
        *frame.get('entities', []), *frame.get('observables', []),
        *(item['name'] for item in frame.get('variables', [])),
    ] if label.strip()}
    for item in items:
        if term := item.get('target_term'):
            label = normalized_text(term)
            if item['kind'] not in ROLE_KINDS or label not in terms:
                raise ValueError('结构绑定须选用已登记的研究对象、变量或观测量')
            if label in claimed:
                raise ValueError('同一个目标术语只能绑定一个复核项')
            claimed.add(label)
            roles[item['id']] = item
        elif item.get('target_type') or item.get('target_aliases'):
            raise ValueError('请先将角色类型绑定到已登记的结构项')
    aliases = set()
    for item in roles.values():
        for alias in item.get('target_aliases', []):
            name = normalized_text(alias)
            if not name or name in terms or name in aliases:
                raise ValueError('同义术语不能重复，也不能指向另一已登记的结构项')
            aliases.add(name)
    for item in items:
        if link := item.get('target_relation'):
            a, b = link['from_item'], link['to_item']
            if item['kind'] not in ('relation', 'feedback') or a not in roles or b not in roles or (a == b and item['kind']!='feedback'):
                raise ValueError('关系的两个端点须指向不同的已绑定结构项')


def reviewed_target_graph(frame):
    items = frame.get('review_items', [])
    edges = [{'relation_id':item['id'],'from_entity_id':link['from_item'],
              'to_entity_id':link['to_item'],'direction':link['direction']}
             for item in items if (link:=item.get('target_relation')) and link['direction']!='unknown']
    endpoints = {edge[key] for edge in edges for key in ('from_entity_id', 'to_entity_id')}
    if not endpoints:
        return None
    roles = [{'entity_id':item['id'],'label':item['target_term'],'role_type':item.get('target_type') or 'unknown'}
             for item in items if item['id'] in endpoints and item.get('target_term')]
    return {'entities':roles,'relations':edges}


def mapping_frame_bindings(proposal, frame):
    items = frame.get('review_items', [])
    terms = {normalized_text(label):item for item in items if item.get('target_term')
             for label in (item['target_term'],*item.get('target_aliases', []))}
    by_id = {item['id']:item for item in items}
    conflicts = [[item['id'],item['label'],link,by_id[link]['label']] for item in items
                 if (link:=item.get('conflict_with')) and link in by_id]
    if not terms and not conflicts:
        return None
    by_pair = defaultdict(list)
    for item in items:
        if link := item.get('target_relation'):
            by_pair[link['from_item'],link['to_item']].append({'item_id':item['id'],'label':item['label'],
                                                             'direction':link['direction']})
    roles = {}
    for target in proposal.get('target_entities',[]):
        item = terms.get(normalized_text(target['label']))
        if item is None:
            continue
        roles[target['entity_id']] = {'item_id':item['id'],'label':item['label'],'term':item['target_term'],
                                      'kind':item['kind'],'role_type':item.get('target_type') or 'unknown',
                                      'target_type':target.get('role_type','unknown'),
                                      'unit':item.get('unit','').strip(),'quantified':item['kind'] in QUANTIFIED_KINDS,
                                      'affected_relations':[]}
        if normalized_text(target['label'])!=normalized_text(item['target_term']):
            roles[target['entity_id']]['matched_alias']=target['label']
    relations = {}
    for edge in proposal.get('relations',[]):
        a, b = (roles.get(edge[key]) for key in ('target_from_id','target_to_id'))
        identifier = edge['source_relation_id']
        for role in (a,b):
            if role and identifier not in role['affected_relations']:
                role['affected_relations'].append(identifier)
        if a and b and (declared:=by_pair.get((a['item_id'],b['item_id']))):
            relations[identifier] = declared
    unbound=[item['entity_id'] for item in proposal.get('target_entities',[]) if terms and item['entity_id'] not in roles]
    used=defaultdict(list)
    for target,role in roles.items():
        used[role['item_id']].append(target)
    duplicates=[target for targets in used.values() if len(targets)>1 for target in targets]
    return {'frame_id':frame.get('id'),'frame_version':frame.get('version'),'roles':roles,'relations':relations,
            'conflicts':conflicts,'unbound_targets':unbound,'duplicate_targets':duplicates}


def effective_target_structure(frame):
    items = frame.get('review_items', [])
    terms = {item['id']:normalized_text(item['target_term']) for item in items if item.get('target_term')}
    if not terms:
        return None
    roles = sorted((terms[item['id']],item.get('target_type') or 'unknown') for item in items if item['id'] in terms)
    relations = sorted((terms[link['from_item']],terms[link['to_item']],link['direction'])
                       for item in items if (link:=item.get('target_relation')))
    return {'roles':roles,'relations':relations}


def frame_content(frame):
    content={'kind':frame.get('kind','linear_transport'),
             **{key:frame.get(key,'unknown') for key in ('linearity','steady','parameter_fixed')}}
    for field in ('entities','relations','observables'):
        content[field]=sorted(normalized_text(item) for item in frame.get(field,[]))
    for field in ('domain','relationship','assumptions'):
        content[field]=normalized_text(frame.get(field,''))
    content['variables']=sorted((entry['role'],normalized_text(entry['name']),entry.get('unit',''),float(entry.get('scale',1)))
                                for entry in frame.get('variables',[]))
    content['applicability']=sorted((row['key'],row['value']) for row in frame.get('applicability',[]) if row['value']!='unknown')
    labels={row['id']:normalized_text(row['label']) for row in frame.get('review_items',[])}
    content['review_items']=sorted((row['kind'],normalized_text(row['label']),row.get('unit',''),labels.get(row.get('conflict_with'),''))
                                   for row in frame.get('review_items',[]))
    if target:=effective_target_structure(frame):
        content['target_structure']=target
    return content


def effective_frame(frame):
    return digest(frame_content(frame))
