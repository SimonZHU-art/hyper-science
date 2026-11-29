"""Deterministic comparison of observations under a frozen measurement specification."""
from statistics import mean
from unicodedata import normalize


def analyze_trial(spec, contrasts, groups):
    if set(contrasts)|{'intervention'}!=set(groups):
        raise ValueError('试次数据需要覆盖冻结方案中的全部实验组')
    if any(len(values)<spec['minimum_samples'] for values in groups.values()):
        raise ValueError('各实验组须达到冻结方案的最低观测数')
    averages={key:mean(values) for key,values in groups.items()}
    limit=spec['minimum_effect']
    comparisons=[]
    for key,expected in contrasts.items():
        difference=averages['intervention']-averages[key]
        direction='higher' if difference>=limit else 'lower' if difference<=-limit else 'unchanged'
        comparisons.append({'group':key,'delta':difference,'direction':direction,
             'main':direction==expected['expected'],'competing':direction==expected['competing'],
             'refuted':direction==expected['falsifier']})
    main=all(item['main'] for item in comparisons)
    competing=all(item['competing'] for item in comparisons)
    if main and not competing:
        outcome='supports_main'
    elif competing and not main:
        outcome='supports_competing'
    elif any(item['refuted'] for item in comparisons):
        outcome='refutes_main'
    else:
        outcome='inconclusive'
    return {'outcome':outcome,'comparisons':comparisons,'means':averages,'counts':{key:len(values) for key,values in groups.items()}}


def _normalized(value):
    return ' '.join(normalize('NFKC',value).casefold().split())


def trial_maturity(records,scope,anchors,rules,*,increment_predictions=None):
    """Raise rubric levels from admitted, eligible trial evidence only."""
    completed=[row for row in records if scope and row['scope_sha256']==scope and row['validated'] and row['source_eligible']
               and row['result']['within_authorization'] and not row['result'].get('reuses_observations')]
    decisive=[row for row in completed if row['result']['analysis']['outcome']!='inconclusive']
    within_cost=[row for row in completed if row['result']['within_resource_limits']]
    improvements={}
    if decisive:
        improvements['testability']={'level':3,'basis':'decisive_pilot','trial_ids':[decisive[0]['id']]}
    if within_cost:
        improvements['cost']={'level':3,'basis':'measured_trial_resources','trial_ids':[within_cost[0]['id']]}
    stress=next((row for row in within_cost if row['admission']['scenario']=='pressure'),None)
    if stress:
        other=next((row for row in within_cost if _normalized(row['admission']['batch'])!=_normalized(stress['admission']['batch'])),None)
        if other:improvements['cost']={'level':4,'basis':'repeated_resource_limits_under_pressure','trial_ids':[stress['id'],other['id']]}
    base={row['id']:row for row in decisive if row['admission']['scenario']!='replication'}
    def covers_increment(row):
        return increment_predictions is None or increment_predictions=={row['admission']['setup']['specification']['prediction_index']}

    supported=next((row for row in base.values() if row['result']['analysis']['outcome']=='supports_main' and
                    row['admission']['scenario']!='boundary' and covers_increment(row)),None)
    if supported and rules['DN06']=='met' and anchors['increment']['level']==2:
        improvements['increment']={'level':3,'basis':'tested_anchored_increment','trial_ids':[supported['id']]}
    for row in decisive:
        original=base.get(row['admission']['reference_trial_id'])
        if not original or not row['signature']:
            continue
        outcome=row['result']['analysis']['outcome']
        group_directions={entry['group']:entry['direction'] for entry in row['result']['analysis']['comparisons']}
        recorded={entry['group']:entry['direction'] for entry in original['result']['analysis']['comparisons']}
        if outcome!=original['result']['analysis']['outcome'] or group_directions!=recorded:
            continue
        pair=[original['id'],row['id']]
        improvements['testability']={'level':4,'basis':'signed_independent_repetition','trial_ids':pair}
        different_target=_normalized(row['result']['log']['target_context'])!=_normalized(original['result']['log']['target_context'])
        if outcome!='supports_main' or not different_target:
            continue
        if anchors['structure']['level']==3:
            improvements['structure']={'level':4,'basis':'signed_support_in_new_target_context','trial_ids':pair}
        boundary=next((item for item in decisive if item['admission']['scenario']=='boundary' and
            item['result']['analysis']['outcome'] in ('supports_competing','refutes_main') and
            _normalized(item['result']['log']['conditions'])!=_normalized(original['result']['log']['conditions'])),None)
        if boundary and rules['DN06']=='met' and anchors['increment']['level']==2 and covers_increment(original):
            improvements['increment']={'level':4,'basis':'independent_increment_and_boundary_trial','trial_ids':[*pair,boundary['id']]}
    return improvements
