"""Deterministic checks for researcher-linked mechanisms and transfer scopes."""
from app.evidence import normalized_text, public_source_key
from app.frame_structure import mapping_frame_bindings
from app.serialization import digest


def roles(graph):
    return {row['entity_id']:(normalized_text(row['label']),row.get('role_type','unknown')) for row in graph['entities']}


def edges(graph, names):
    return sorted((names[row['from_entity_id']],names[row['to_entity_id']],row['direction'])
                  for row in graph['relations'])


def check_link(left,right,role_map):
    """Confirm the declared correspondence against both graphs."""
    a,b=roles(left),roles(right)
    if (left['kind'],left['system_kind'])!=(right['kind'],right['system_kind']):
        raise ValueError('卡片类型或原生系统不同，请分别保留')
    if set(role_map)!=set(a) or set(role_map.values())!=set(b) or len(a)!=len(b):
        raise ValueError('请为全部来源角色指定一一对应')
    if any(a[key][1]=='unknown' or a[key][1]!=b[value][1] for key,value in role_map.items()):
        raise ValueError('对应角色的类型须已明确且一致')
    if (any(row['direction']=='unknown' for row in left['relations']+right['relations']) or
        edges(left,role_map)!=edges(right,{key:key for key in b})):
        raise ValueError('两张机制卡的作用关系或方向不同')
    a_conditions={row['key']:row['value'] for row in left.get('requirements',[]) if row['value']!='unknown'}
    b_conditions={row['key']:row['value'] for row in right.get('requirements',[]) if row['value']!='unknown'}
    if any(a_conditions[key]!=b_conditions[key] for key in a_conditions.keys()&b_conditions.keys()):
        raise ValueError('两张机制卡的已登记必要条件冲突')


def native_graph_matches(native,card):
    if any(not isinstance(entity,dict) for entity in native.get('entities',[])) or any(
        not isinstance(row,dict) or not {'from_entity_id','to_entity_id','direction'}<=row.keys()
        for row in native.get('relations',[])
    ):
        return False
    given=roles(native)
    expected=roles(card)
    return (native.get('system_kind')==card['system_kind'] and sorted(given.values())==sorted(expected.values())
            and edges(native,given)==edges(card,expected))


def target_roles(proposal,frame):
    target={item['entity_id']:(normalized_text(item['label']),item['role_type']) for item in proposal['target_entities']}
    binding=mapping_frame_bindings(proposal,frame) or {}
    duplicates=set(binding.get('duplicate_targets',[]))
    for identifier,role in binding.get('roles',{}).items():
        if (role.get('matched_alias') and identifier not in duplicates and
            role['role_type']!='unknown' and role['role_type']==role['target_type']):
            target[identifier]=(normalized_text(role['term']),role['role_type'])
    return target


def component_scope(component,frame,link,side,*,detailed=False):
    native=component.get('native_mechanism')
    proposal=component.get('proposal') or {}
    if not native or not proposal.get('mapping_compilation') or not proposal.get('relations'):
        return None
    card=link[side]
    anchor=next((item for item in card['anchors'] if item['fingerprint']==native.get('origin_fingerprint')),None)
    if not anchor or not native_graph_matches(native,card['graph']):
        return None
    base=roles(card['graph'])
    reverse={right:left for left,right in link['role_map'].items()}
    aliases={value:(key if side=='left' else reverse[key]) for key,value in base.items()}
    source={key:aliases[value] for key,value in roles(native).items()}
    target=target_roles(proposal,frame)
    native_edges={row['relation_id']:row for row in native['relations']}
    mapped=[]
    for row in proposal['relations']:
        origin=native_edges[row['source_relation_id']]
        start,end=target[row['target_from_id']],target[row['target_to_id']]
        if row['target_direction']=='unknown' or 'unknown' in (start[1],end[1]):
            return None
        mapped.append((source[origin['from_entity_id']],source[origin['to_entity_id']],start,end,row['target_direction']))
    pairs=sorted((source[row['source_entity_id']],target[row['target_entity_id']],
                  normalized_text(row['extra_assumption'])) for row in proposal['mapping'])
    scope={'pairs':pairs,'directions':sorted(mapped),
           **{key:sorted(normalized_text(item) for item in proposal.get(key,[])) for key in ('conditions','failures')}}
    if detailed:
        axes={}
        mapped_targets={item['source_entity_id']:item['target_entity_id'] for item in proposal['mapping']}
        source_roles={item['entity_id']:item for item in native['entities']}
        target_entities={item['entity_id']:item for item in proposal['target_entities']}
        for identifier,axis in (component.get('calibrations') or {}).items():
            target_id=mapped_targets.get(identifier)
            if not target_id or axis['binding']!={'source':source_roles[identifier],'target':target_entities[target_id]}:
                return None
            axes[source[identifier]]={'target':target[target_id],'parameters':axis['parameters'],
                'points':sorted(axis['points'],key=lambda item:item['source_value']),
                'range':normalized_text(axis['application_range'])}
        scope.update(axes=axes, methods={source[key]:value for key,value in (component.get('methods') or {}).items()})
    return {'sha256':digest(scope),'source_key':anchor['key']}


def linked_scope(candidate,frame,link,side):
    """Replay the original single-mechanism receipt format."""
    if candidate.get('composition') or candidate.get('calibrations'):
        return None
    return component_scope(candidate,frame,link,side)


def linked_scopes(candidate,frame,link,side,*,excluded=()):
    """Compare one linked component at a time in the full frozen transfer."""
    composition=candidate.get('composition')
    if not (composition or candidate.get('calibrations') or candidate.get('methods')):
        scope=linked_scope(candidate,frame,link,side)
        return [scope] if scope else []

    base=candidate['id']
    members={base:candidate}
    if composition:
        for member in composition['components']:
            if member['id']!=base:
                members[member['id']]={**member,'native_mechanism':member.get('native')}
    for member in members.values():
        if (any(anchor['source_key'] in excluded for axis in (member.get('calibrations') or {}).values()
                for anchor in axis['anchors']) or
            any(public_source_key(record) in excluded for record in member.get('sources',[]))):
            return []

    targets={identifier:target_roles(member['proposal'],frame) for identifier,member in members.items()}
    scopes=[]
    for identifier,member in members.items():
        scope=component_scope(member,frame,link,side,detailed=True)
        if scope is None:
            continue
        kind='calibration' if member.get('calibrations') else 'method'
        context={'component':scope['sha256']}
        if composition:
            kind='composition'
            # Secondary components carry their full transfer-version hash. The
            # base version also covers the combination, so hash its mapping separately.
            member_keys={key:['fixed',key,(value['sha256'] if key!=base else digest({
                'proposal':value['proposal'],'methods':value.get('methods') or {},
                'calibrations':value.get('calibrations') or {},
            }))] for key,value in members.items() if key!=identifier}
            member_keys[identifier]=['linked']
            interfaces=sorted((member_keys[item['source']],targets[item['source']][item['source_role']],
                member_keys[item['target']],targets[item['target']][item['target_role']],normalized_text(item['relationship']))
                for item in composition['interfaces'])
            context.update(base=member_keys[base],members=sorted(member_keys.values()),interfaces=interfaces,
                assumptions=sorted(normalized_text(item) for item in composition['assumptions']),
                conflict_notes=normalized_text(composition['conflict_notes']))
        scopes.append({'sha256':digest([kind,context]),'source_key':scope['source_key'],
                       'component_id':identifier,'scope_kind':kind})
    return scopes
