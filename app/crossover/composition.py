"""Compare directional claims within the shared scope of a proposed combination."""
from collections import defaultdict

from app.evidence import normalized_text
from app.frame_structure import mapping_frame_bindings


COMPOSITION_CHECK_VERSION = 'target_role_direction_v1'


def composition_directions(components, frame):
    """Use confirmed target IDs when available, preserving each original claim."""
    registered=any(row.get('target_term') for row in frame.get('review_items', []))
    basis='reviewed_target_roles' if registered else 'literal_typed_roles'
    unresolved=[]
    conflicts=[]
    signed=defaultdict(list)
    for component in components:
        proposal=component['proposal']
        targets={item['entity_id']:item for item in proposal['target_entities']}
        binding=mapping_frame_bindings(proposal,frame) if registered else None
        roles=(binding or {}).get('roles',{})
        duplicates=set((binding or {}).get('duplicate_targets', []))
        for edge in proposal['relations']:
            sign=edge['target_direction']
            if sign not in ('promotes','inhibits'):
                continue
            endpoints=[edge['target_from_id'],edge['target_to_id']]
            nodes=[targets[identifier] for identifier in endpoints]
            claim={'component_id':component['id'],'relation_id':edge['source_relation_id'],
                   'direction':sign,'target_labels':[node['label'] for node in nodes]}
            identities=[]
            displays=[]
            issues=[]
            for identifier,node in zip(endpoints,nodes,strict=True):
                role=roles.get(identifier)
                declared=role['role_type'] if role else 'unknown'
                actual=node['role_type']
                if identifier in duplicates:
                    issues.append('duplicate_role_binding')
                elif registered and not role:
                    issues.append('unregistered_role')
                elif actual=='unknown' or (registered and declared!=actual):
                    issues.append('role_type_unresolved')
                else:
                    display=role['term'] if role else node['label']
                    identities.append((role['item_id'] if role else normalized_text(display),actual))
                    displays.append(display)
            if issues:
                unresolved.append({**claim,'issues':sorted(set(issues))})
                continue
            pair=tuple(identities)
            for prior in signed[pair]:
                if prior['component_id']!=claim['component_id'] and prior['direction']!=sign:
                    conflicts.append({'roles':displays,'role_ids':[key for key,_ in pair] if registered else [],
                        'components':[prior['component_id'],claim['component_id']],
                        'directions':[prior['direction'],sign],'claims':[prior,claim],'basis':basis})
            signed[pair].append(claim)
    return {'version':COMPOSITION_CHECK_VERSION,'basis':basis,
            'frame_id':frame.get('id'),'frame_version':frame.get('version'),
            'status':'not_met' if conflicts else 'unknown' if unresolved or not signed else 'met',
            'conflicts':conflicts,'unresolved':unresolved}
