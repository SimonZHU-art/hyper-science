"""Compile model annotations against the frozen source graph and check role types."""
import re
from app.serialization import digest


COMPILER = 'source_slots_v1'
TYPES = {'structure', 'component', 'process', 'state', 'parameter', 'observable'}

# Use narrow label patterns as a second check on the model's type annotations.
# Context-dependent names remain unknown. The checks are versioned with exports.
SIGNALS = {
    'structure': re.compile(r'^(?:(?:a|the|strongly connected|directed|undirected|interdependent) )*(?:digraphs?|graphs?|network of networks)\b|^(?:强连通有向图|有向图|无向图|道路网络图|相互依赖网络)|(?:拓扑|网络图|图族|图结构|有向图)$', re.I),
    'observable': re.compile(r'未服务需求比例|配送总时长|准时送达率|服务率|服务缺口比例|(?:率|比率|时长|时间|比例|指标|得分|损失量)$|\b(?:proportion|percentage|delivery time|response time|recovery time|unserved demand|performance score|measured output)\b', re.I),
}


def mapping_skeleton(native):
    return {
        'scheme': COMPILER,
        'native_id': native['native_id'],
        'entity_slots': [{**entity, 'target_slot_id': f'T{index}'}
                         for index, entity in enumerate(native['entities'], 1)],
        'relation_slots': native['relations'],
    }


def compile_mapping(native, draft):
    """Only the compiler creates target IDs, registers mapped roles and wires edges."""
    skeleton = mapping_skeleton(native)
    entity_choices = draft['entity_choices']
    relation_choices = draft['relation_choices']
    pool_ids = {slot['entity_id'] for slot in skeleton['entity_slots']}
    relation_ids = {slot['relation_id'] for slot in skeleton['relation_slots']}
    unknown_entities = sorted(set(entity_choices) - pool_ids)
    unknown_relations = sorted(set(relation_choices) - relation_ids)
    targets, mappings, relations, unmapped_entities, unmapped_relations = [], [], [], [], []
    lookup = {}
    for slot in skeleton['entity_slots']:
        source_id = slot['entity_id']
        choice = entity_choices.get(source_id)
        if not choice or not choice['target_label'] or not choice['target_label'].strip():
            unmapped_entities.append({'source_entity_id': source_id,
                'reason': choice['rationale'] if choice else '模型未填写该实体槽位，需补充对应关系。'})
            continue
        target_id = slot['target_slot_id']
        lookup[source_id] = target_id
        targets.append({'entity_id': target_id, 'label': choice['target_label'].strip(), 'role_type': choice['target_type']})
        mappings.append({'source_entity_id': source_id, 'target_entity_id': target_id,
            'preserved_relation': choice['rationale'], 'extra_assumption': choice['assumption'] or '适用条件待核。'})

    for slot in skeleton['relation_slots']:
        relation_id = slot['relation_id']
        choice = relation_choices.get(relation_id)
        start, end = lookup.get(slot['from_entity_id']), lookup.get(slot['to_entity_id'])
        if not choice or choice['target_direction'] is None or not (start and end):
            reason = choice['rationale'] if choice else '模型未填写该关系槽位，需补充方向和依据。'
            if choice and choice['target_direction'] is not None:
                reason = '至少一个端点没有目标角色。' + reason
            unmapped_relations.append({'source_relation_id': relation_id, 'reason': reason})
            continue
        relations.append({'source_relation_id': relation_id, 'target_from_id': start, 'target_to_id': end,
                          'target_direction': choice['target_direction'], 'basis': choice['rationale']})

    return {**draft, 'target_entities': targets, 'mapping': mappings, 'relations': relations,
            'unmapped_entities': unmapped_entities, 'unmapped_relations': unmapped_relations,
            'mapping_compilation': {'scheme': COMPILER, 'skeleton_sha256': digest(skeleton),
                'unknown_entities': unknown_entities, 'unknown_relations': unknown_relations,
                'unanswered_entities': sorted(pool_ids - set(entity_choices)),
                'unanswered_relations': sorted(relation_ids - set(relation_choices))}}


def recover_extra_slots(native,compiled):
    """Isolate out-of-graph annotations if an independently registered edge remains."""
    receipt=compiled['mapping_compilation']
    choices={'entity_choices':receipt['unknown_entities'],'relation_choices':receipt['unknown_relations']}
    if not compiled['relations'] or not any(choices.values()):
        return None
    retained={key:{identifier:value for identifier,value in compiled[key].items() if identifier not in extras}
              for key,extras in choices.items()}
    return compile_mapping(native,{**compiled,**retained})


def _role_type(entity):
    claimed = entity.get('role_type', 'unknown')
    signals = [name for name, pattern in SIGNALS.items() if pattern.search(entity['label'])]
    # A label with both signals is ambiguous even when a type was declared.
    if len(signals) > 1:
        return 'unknown', 'ambiguous_label'
    if signals:
        return signals[0], 'label_conflicts_with_annotation' if claimed in TYPES - set(signals) else 'label'
    return (claimed, 'model_annotation') if claimed in TYPES else ('unknown', 'unresolved')


def type_check(proposal, native):
    sources = {slot['entity_id']: slot for slot in native['entities']}
    targets = {slot['entity_id']: slot for slot in proposal['target_entities']}
    checks, pending = [], []
    for binding in proposal['mapping']:
        source = sources[binding['source_entity_id']]
        target = targets[binding['target_entity_id']]
        source_type, source_basis = _role_type(source)
        target_type, target_basis = _role_type(target)
        bridge = proposal['entity_choices'][source['entity_id']].get('bridge')
        status = 'compatible'
        if 'unknown' in (source_type, target_type):
            status = 'unresolved'
        elif source_type != target_type:
            status = 'bridge_proposed' if bridge else 'bridge_required'
        elif 'label_conflicts_with_annotation' in (source_basis, target_basis):
            status = 'unresolved'
        checks.append({'source_entity_id': source['entity_id'], 'target_entity_id': target['entity_id'],
                       'source_type': source_type, 'target_type': target_type,
                       'source_basis': source_basis, 'target_basis': target_basis, 'status': status,
                       'bridge': bridge})
        pair = f"{source['label']} → {target['label']}（{source_type} → {target_type}）"
        if status == 'bridge_required':
            pending.append(f'跨类型对应待解释 {pair}：补充转换关系、成立条件和可反驳的观测。')
        elif status == 'bridge_proposed':
            pending.append(f'跨类型假设待验证 {pair}：{bridge["falsifier"]}')
        elif status == 'unresolved':
            pending.append(f'角色类型待核 {pair}')
    statuses = {check['status'] for check in checks}
    status = next((item for item in ('bridge_required','unresolved','bridge_proposed') if item in statuses), 'compatible')
    return {'status': status, 'checks': checks, 'pending': pending,
            'scope': '类型差异提示补证；跨类型转换、成立条件及反驳方式由程序记录，科学解释需另行验证。'}
