"""DN03–DN04 material checks; favorable results never grant scientific authority."""
from decimal import Decimal, localcontext
import json
from math import isfinite

from pint import UnitRegistry
from pint.errors import PintError
from app.crossover.mapping import compile_mapping
from app.serialization import digest


BOUNDARY_VERSION = 'transfer_boundaries_v1'
UREG = UnitRegistry()
BOUNDARY_CHECKS = ('source_support','mathematical_form','scale','boundary','conservation_or_identification',
                   'measurement','necessary_conditions','mechanism_conflict','empirical_equivalence','resources','increment_review')
SIGNED_DIRECTIONS={'promotes':1,'inhibits':-1}


def aggregate(statuses):
    values = set(statuses)
    if 'not_met' in values:
        return 'not_met'
    return 'unknown' if not values or 'unknown' in values else 'met'


def condition_measurement(quote, unit):
    """Read an explicit measurement from the cited record and convert its unit."""
    try:
        pairs=json.loads(quote,object_pairs_hook=list)
    except (ValueError,RecursionError) as exc:
        raise ValueError('请引用一条含 value 和 unit 的 JSON 测量记录') from exc
    if not isinstance(pairs,list) or len(pairs)!=2 or not all(isinstance(pair,tuple) for pair in pairs):
        raise ValueError('请引用一条含 value 和 unit 的 JSON 测量记录')
    point=dict(pairs)
    if set(point)!={'value','unit'} or type(point['value']) not in (int,float) or not isinstance(point['unit'],str):
        raise ValueError('请引用一条含 value 和 unit 的 JSON 测量记录')
    if not point['unit'].strip() or len(point['unit'])>100 or not -1e100<=point['value']<=1e100:
        raise ValueError('测量值和单位无效')
    try:
        value=UREG.Quantity(point['value'],UREG.Unit(point['unit'])).to(UREG.Unit(unit)).magnitude
    except (PintError, ValueError, ArithmeticError) as exc:
        raise ValueError('引用的测量单位无法换算到规则单位') from exc
    if not isfinite(value):
        raise ValueError('测量换算结果超出范围')
    return float(value)


def check_project_conditions(profile, frame_binding, excluded=()):
    rules=[]
    mapped_ids={role['item_id'] for role in (frame_binding or {}).get('roles',{}).values()}
    for condition in profile['rules']:
        row={key:condition[key] for key in ('id','label','check','minimum_evidence','role_id')}
        row.update(status='unknown',reason='condition_evidence_missing')
        rules.append(row)
        if condition['role_id'] and condition['role_id'] not in mapped_ids:
            complete=frame_binding and not frame_binding['unbound_targets'] and not frame_binding['duplicate_targets']
            row.update(status='not_applicable' if complete else 'unknown',reason='condition_role_unmapped')
            continue
        if observation:=condition.get('observation'):
            evidence=observation['evidence']
            quote=evidence['quote']
            location=evidence['excerpt']
            if digest(location)!=evidence['excerpt_sha256'] or quote not in location:
                raise ValueError('适用条件引文指纹异常')
            row['evidence']={key:evidence[key] for key in ('source_id','source_name','locator')}
            row['observation_reason']=observation['reason']
            if evidence['source_key'] in excluded:
                row['reason']='condition_evidence_excluded'
                continue
            if condition['kind']=='fact':
                met=observation['value']==condition['expected']
                row.update(required=condition['expected'],observed=observation['value'])
            else:
                value=condition_measurement(quote,condition['unit'])
                met=condition['minimum']<=value<=condition['maximum']
                row.update(required=[condition['minimum'],condition['maximum']],observed=value,unit=condition['unit'])
            row.update(status='met' if met else 'not_met',reason='condition_observation_reviewed')
    return rules


def check_units(spec):
    if not spec or spec['mode']=='qualitative':
        return 'unknown','quantitative_transformation_missing'
    source,target=spec.get('source_unit'),spec.get('target_unit')
    if not source or not target:
        return 'unknown','unit_missing'
    try:
        units=[UREG.Unit(value) for value in (source,target)]
        if spec['mode']=='same_dimension':
            return ('met','compatible_units') if units[0].is_compatible_with(units[1]) else ('not_met','incompatible_dimensions')
        scales=[spec.get('source_scale'),spec.get('target_scale')]
        for unit,scale in zip(units,scales):
            if scale is None:
                continue
            count=scale.get('value')
            scale_unit=scale.get('unit')
            if (count is not None and (not isfinite(count) or count<=0)) or (
                scale_unit and not unit.is_compatible_with(UREG.Unit(scale_unit))
            ):
                return 'not_met','invalid_normalizer'
        if any(not scale or scale.get('value') is None or not scale.get('unit') for scale in scales):
            return 'unknown','normalizer_missing'
        return 'met','valid_normalizers'
    except (PintError,ValueError,TypeError,ArithmeticError):
        return 'not_met','unrecognized_unit'


def check_frame_unit(spec, role):
    status,reason=check_units(spec)
    if not role or status=='not_met':
        return status,reason
    expected=role['unit']
    if role['quantified'] and not expected:
        return 'unknown','frame_unit_missing'
    if expected and spec and spec.get('mode')!='qualitative' and spec.get('target_unit'):
        try:
            if UREG.Unit(expected)!=UREG.Unit(spec['target_unit']):
                return 'not_met','frame_unit_mismatch'
        except (PintError,ValueError,TypeError,ArithmeticError):
            return 'not_met','unrecognized_frame_unit'
    return status,reason


def check_frame_direction(proposed, declared):
    reference={item['direction'] for item in declared}
    if len(reference)!=1 or 'unknown' in reference or proposed=='unknown':
        return 'unknown'
    direction=next(iter(reference))
    if direction==proposed:
        return 'met'
    return 'unknown' if 'associates' in (direction,proposed) else 'not_met'


def axis_parameters(points):
    coordinates=[(Decimal(str(point['source_value'])),Decimal(str(point['target_value']))) for point in points]
    (x1,y1),(x2,y2)=coordinates
    if x1==x2 or y1==y2:
        raise ValueError('两个校准点须在来源和目标坐标上各不相同')
    with localcontext() as context:
        context.prec=34
        slope=(y2-y1)/(x2-x1)
        offset=y1-slope*x1
    return {'scale':str(slope),'offset':str(offset),'sign':-1 if slope<0 else 1,
            'source_interval':[str(value) for value in sorted((x1,x2))],
            'target_interval':[str(value) for value in sorted((y1,y2))]}


def axis_binding(native,proposal,identifier):
    source=next((item for item in native['entities'] if item['entity_id']==identifier),None)
    mapping=next((item for item in proposal['mapping'] if item['source_entity_id']==identifier),None)
    if not source or not mapping:
        return None
    target=next(item for item in proposal['target_entities'] if item['entity_id']==mapping['target_entity_id'])
    return {'source':source,'target':target}


def transformed_direction(direction,source_edge,calibrations):
    applied=[calibrations[key] for key in (source_edge['from_entity_id'],source_edge['to_entity_id']) if key in calibrations]
    if not applied or direction not in SIGNED_DIRECTIONS:
        return direction
    sign=SIGNED_DIRECTIONS[direction]
    for item in applied:
        sign*=axis_parameters(item['points'])['sign']
    return 'promotes' if sign>0 else 'inhibits'


def reference_direction_proposal(native,proposal,calibrations):
    """Replay graph/provenance checks in source coordinates without mutating the author's proposal."""
    edges={item['relation_id']:item for item in native['relations']}
    choices=dict(proposal['relation_choices'])
    changed=False
    for row in proposal['relations']:
        identifier=row['source_relation_id']
        edge=edges[identifier]
        direction=edge['direction']
        projected=transformed_direction(direction,edge,calibrations)
        if projected!=direction and projected==row['target_direction']:
            choices[identifier]={**choices[identifier],'target_direction':direction}
            changed=True
    if not changed:
        return proposal
    generated={'mapping_compilation','target_entities','mapping','relations','unmapped_entities','unmapped_relations'}
    draft={key:value for key,value in proposal.items() if key not in generated}
    return compile_mapping(native,{**draft,'relation_choices':choices})


def check_axis(native,proposal,identifier,calibration,method,excluded):
    if axis_binding(native,proposal,identifier)!=calibration['binding']:
        return 'unknown','axis_binding_changed'
    if any(anchor['source_key'] in excluded for anchor in calibration['anchors']):
        return 'unknown','axis_evidence_excluded'
    if not method or method['mode']=='qualitative' or not all(method.get(key) for key in ('source_unit','target_unit')):
        return 'unknown','axis_units_needed'
    try:
        for point in calibration['points']:
            if any(UREG.Unit(point[key])!=UREG.Unit(method[key]) for key in ('source_unit','target_unit')):
                return 'not_met','axis_unmatched_units'
    except (PintError,ValueError,TypeError,ArithmeticError):
        return 'not_met','axis_unmatched_units'
    return check_units(method)


def evaluate_transfer(native, proposal, judgment, preconditions, methods, reviews, composition, *,
                      frame_binding=None, calibrations=None, calibration_exclusions=None, reference_judgment=None,
                      condition_profile=None, condition_exclusions=None):
    """Recompute action gates from the mapping and controlled review records."""
    mapped=proposal.get('mapping',[])
    bound_roles=(frame_binding or {}).get('roles',{})
    bound_relations=(frame_binding or {}).get('relations',{})
    calibrations=calibrations or {}
    axis_checks={}
    units=[]
    for pair in mapped:
        identifier=pair.get('source_entity_id')
        target=pair.get('target_entity_id')
        role=bound_roles.get(target)
        state,reason=check_frame_unit(methods.get(identifier),role)
        record={'id':identifier,'status':state,'reason':reason}
        if role:
            record['target_id']=target
        if cal:=calibrations.get(identifier):
            axis_status,axis_reason=check_axis(native,proposal,identifier,cal,methods.get(identifier),calibration_exclusions or ())
            axis_checks[identifier]={'status':axis_status,'reason':axis_reason,**axis_parameters(cal['points'])}
            record['status']=aggregate([record['status'],axis_status])
        units.append(record)
    by_subject={}
    for item in reviews:
        key=item['kind'],item['subject']
        previous=by_subject.get(key)
        if previous and previous['verdict']=='not_met' and item.get('supersedes')!=previous['id']:
            continue
        by_subject[key]=item
    checks={name:{'status':by_subject.get(('method',name),{}).get('verdict','unknown'),
                  'review_id':by_subject.get(('method',name),{}).get('id')} for name in BOUNDARY_CHECKS}
    if study_sha:=by_subject.get(('method','increment_review'),{}).get('study_sha256'):
        checks['increment_review']['study_sha256']=study_sha
    statuses=[item['status'] for item in preconditions]
    if statuses:
        checks['necessary_conditions']['status']=aggregate([checks['necessary_conditions']['status'],*statuses])
    condition_details={}
    if condition_profile:
        conditions=check_project_conditions(condition_profile,frame_binding,condition_exclusions or ())
        for check in checks:
            relevant=[row['status'] for row in conditions if row['check']==check and row['status']!='not_applicable']
            if relevant:
                checks[check]['status']=aggregate([checks[check]['status'],*relevant])
        condition_details={'condition_rules':conditions,'condition_exclusions':sorted(condition_exclusions or ()),
            'condition_profile_version':condition_profile['version'],'condition_profile_sha256':condition_profile['sha256']}
    if composition and composition['conflicts']:
        checks['mechanism_conflict']['status']='not_met'
    elif composition and composition.get('direction_check',{}).get('status')=='unknown':
        checks['mechanism_conflict']['status']=aggregate([checks['mechanism_conflict']['status'],'unknown'])
    edges={edge['relation_id']:edge for edge in native['relations']}
    relations=[]
    for edge in proposal['relations']:
        identifier=edge['source_relation_id']
        source_edge=edges[identifier]
        start,end=source_edge['direction'],edge['target_direction']
        projected=transformed_direction(start,source_edge,calibrations)
        status='unknown' if 'unknown' in (projected,end) else 'met' if projected==end else 'not_met'
        relation={'id':identifier,'source':start,'target':end,'status':status}
        affected=[key for key in (source_edge['from_entity_id'],source_edge['to_entity_id']) if key in axis_checks]
        if affected:
            assessment=aggregate(axis_checks[key]['status'] for key in affected)
            if assessment!='met':
                status=assessment
            elif status=='met' and by_subject.get(('relation',identifier),{}).get('verdict')!='met':
                status='unknown'
            relation.update(status=status,transformed=projected,calibrated_roles=affected,
                            calibration_review=by_subject.get(('relation',identifier),{}).get('verdict','unknown'))
        if declared:=bound_relations.get(identifier):
            relation['frame_status']=check_frame_direction(end,declared)
            relation['status']=aggregate([status,relation['frame_status']])
        relations.append(relation)
    disagreeing_roles=[key for key,item in bound_roles.items() if item['role_type']!='unknown' and
                       item['role_type']!=item['target_type']]
    pending_roles=[*disagreeing_roles,*(frame_binding or {}).get('unbound_targets',[]),
                   *(frame_binding or {}).get('duplicate_targets',[])]
    structural=(reference_judgment or judgment).get('formal_structure',{}).get('status','unknown')
    relationship=aggregate([structural,
                            *(entry['status'] for entry in relations),
                            *('unknown' for _ in pending_roles),
                            *(entry['verdict'] for (kind,_),entry in by_subject.items() if kind in ('entity','relation'))])
    dn03=aggregate([item['status'] for item in units])
    dn04=aggregate(checks[name]['status'] for name in ('scale','boundary','conservation_or_identification',
                    'measurement','necessary_conditions','mechanism_conflict'))
    if (frame_binding or {}).get('conflicts'):
        dn04='not_met'
    rules={'DN01':checks['source_support']['status'],'DN02':relationship,'DN03':dn03,'DN04':dn04,'DN07':'unknown','DN08':'unknown'}
    status=aggregate(value for key,value in rules.items() if key not in ('DN07','DN08'))
    claims={'structural_correspondence':relationship,
            'mathematical_form':aggregate((relationship,dn03,checks['mathematical_form']['status'])),
            'empirical_equivalence':checks['empirical_equivalence']['status']}
    if any(item=='not_met' for item in claims.values()):
        status='not_met'
    frame_details={'frame_binding':frame_binding,'frame_role_review':disagreeing_roles} if frame_binding else {}
    direction_details={'axis_checks':axis_checks,'calibration_exclusions':sorted(calibration_exclusions or ())} if calibrations else {}
    return {'version':'transfer_boundaries_v4' if condition_profile else 'transfer_boundaries_v3' if calibrations
                    else 'transfer_boundaries_v2' if frame_binding else BOUNDARY_VERSION,
            'status':status,'rules':rules,'units':units,'relations':relations,**frame_details,**direction_details,
            'methods':checks,'claims':claims,**condition_details,
            'necessary_preconditions':preconditions,'action':'blocked' if status=='not_met' else 'explore_only',
            'domain_review':'not_run','auto_execute':False}
