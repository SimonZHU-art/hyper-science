"""Compile fixed comparison groups from a frozen combination and its interfaces."""
from unicodedata import normalize

from app.serialization import digest


def joint_template(composition):
    if not composition:
        return None
    components=[{key:item[key] for key in ('id','title','version')} for item in composition['components']]
    members=[item['id'] for item in components]
    arms=[{'id':'baseline','kind':'baseline','enabled':[]},
          {'id':'combination','kind':'combination','enabled':members}]
    for identifier in members:
        arms.append({'id':'single:'+identifier,'kind':'single','enabled':[identifier],'component':identifier})
    if len(members)>2:
        for identifier in members:
            arms.append({'id':'omit:'+identifier,'kind':'omit','enabled':[item for item in members if item!=identifier],
                         'component':identifier})
    interfaces=[]
    for index,link in enumerate(composition['interfaces']):
        endpoints={link['source'],link['target']}
        key=digest([index,*(link[field] for field in ('source','source_role','target','target_role'))])
        comparators=[arm['id'] for arm in arms if len(endpoints&set(arm['enabled']))==1]
        interfaces.append({'id':key,'source_label':link['source_label'],'target_label':link['target_label'],
                           'relationship':link['relationship'],'comparators':comparators})
    return {'components':components,'arms':arms,'interfaces':interfaces}


def normalized(text):
    return ' '.join(normalize('NFKC',text).casefold().split())


def compile_joint_design(composition,design,predictions):
    """Assess whether a plan names genuinely different tests; no scientific result is inferred."""
    template=joint_template(composition)
    if not template:
        if design is not None:
            raise ValueError('共同验证方案须绑定当前机制组合')
        return None
    if design is None:
        return {**template,'state':'needs_exploration','issues':['joint_design_missing']}
    if not 0<=design['prediction_index']<len(predictions):
        raise ValueError('请选择共同验证使用的主预测')
    primary=predictions[design['prediction_index']]
    protocols=design['protocols']
    contrasts=design['contrasts']
    interface_checks=design['interface_checks']
    expected_arms={arm['id'] for arm in template['arms'] if arm['kind'] in ('single','omit')}
    if set(protocols)!=expected_arms or set(contrasts)!=expected_arms:
        raise ValueError('须为每个单独和移除组件对照登记步骤与预期结果')
    if set(interface_checks)!={item['id'] for item in template['interfaces']}:
        raise ValueError('须为每个组合接口登记一个可反驳的对照')
    checks=[]
    for interface in template['interfaces']:
        specified=interface_checks[interface['id']]
        if specified['comparator'] not in interface['comparators']:
            raise ValueError('接口对照须保留一个端点并移除另一个端点')
        checks.append({**interface,**specified})
    base={field:primary[field] for field in ('expected','competing','falsifier')}
    arms=[]
    for arm in template['arms']:
        identifier=arm['id']
        if arm['kind']=='baseline':
            arms.append({**arm,'protocol':primary['control'],'contrast':base})
        elif arm['kind']=='combination':
            arms.append({**arm,'protocol':primary['intervention'],'contrast':None})
        else:
            arms.append({**arm,'protocol':protocols[identifier],'contrast':contrasts[identifier]})
    issues=[]
    readable=[normalized(arm['protocol']) for arm in arms]
    if not all(readable) or len(set(readable))!=len(arms):
        issues.append('joint_indistinguishable_protocols')
    if not any(entry['expected']!=entry['competing'] for entry in contrasts.values()):
        issues.append('joint_no_component_contrast')
    if any(entry['expected']==entry['falsifier'] for entry in contrasts.values()):
        issues.append('joint_invalid_falsifier')
    if not normalized(design['shared_conditions']) or any(not normalized(item['failure_condition']) for item in checks):
        issues.append('joint_conditions_missing')
    return {**template,'arms':arms,'interfaces':checks,'issues':issues,'shared_conditions':design['shared_conditions'],
            'measurement':{field:primary[field] for field in ('target_id','observable','measurement')},
            'prediction_index':design['prediction_index'],'state':'needs_exploration' if issues else 'ready_for_comparison'}
