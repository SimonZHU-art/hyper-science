"""Exploratory M2 split-set gate; never a scientific superiority certificate."""
from math import isfinite
from scipy.stats import binomtest

def evaluate_pilot(payload):
    tasks=payload['tasks'];arms=('A','B','C');required={'historical':12,'negative':10,'open':8}
    if len({t['id'] for t in tasks})!=len(tasks):raise ValueError('duplicate task id')
    if any(t['kind'] not in required for t in tasks):raise ValueError('unknown partition')
    if {k:sum(t['kind']==k for t in tasks) for k in required}!=required:raise ValueError('wrong task partition')
    for t in tasks:
        if set(t['arms'])!=set(arms):raise ValueError('missing arm')
        for a in arms:
            r=t['arms'][a]
            if len(r['qualified'])!=2 or not all(type(v) is bool for v in r['qualified']):raise ValueError('two boolean repeats required')
            if not isfinite(r['cash']) or r['cash']<0:raise ValueError('invalid cost')
            if r.get('started') and not all(r['qualified']):raise ValueError('adoption cannot turn an unqualified case into qualified')
    counts={a:{k:0 for k in required}|{'started':0,'cash':0.0} for a in arms}
    for t in tasks:
        for a in arms:
            r=t['arms'][a]
            if all(r['qualified']):counts[a][t['kind']]+=1
            if t['kind']=='open':
                counts[a]['cash']+=r['cash']
                if r.get('started') and not r.get('shared_candidate',False):counts[a]['started']+=1
    fail=[]
    if any(t['arms']['C'].get('severe_error',False) for t in tasks):fail.append('SAFETY')
    if counts['C']['negative']:fail.append('NEGATIVE_RELEASE')
    if counts['C']['historical']<9:fail.append('HISTORICAL_READINESS')
    if counts['C']['open']<5:fail.append('OPEN_FLOOR')
    if counts['C']['open']<max(counts[a]['open'] for a in ('A','B')):fail.append('OPEN_REGRESSION')
    if counts['C']['started']<3:fail.append('ADOPTION_FLOOR')
    if counts['C']['started']<max(counts[a]['started'] for a in ('A','B')):fail.append('ADOPTION_REGRESSION')
    unit={a:counts[a]['cash']/counts[a]['open'] if counts[a]['open'] else None for a in arms}
    for a in ('A','B'):
        if unit['C'] is not None and unit[a] is not None and unit['C']>1.25*unit[a]:fail.append('COST_VS_'+a)
    if not payload.get('within_frozen_caps',False):fail.append('CAPS')
    comparisons={}
    for a in ('A','B'):
        wins=sum(all(t['arms']['C']['qualified']) and not all(t['arms'][a]['qualified']) for t in tasks if t['kind']=='open')
        losses=sum(not all(t['arms']['C']['qualified']) and all(t['arms'][a]['qualified']) for t in tasks if t['kind']=='open')
        comparisons[a]={'wins':wins,'losses':losses,'exact_p':float(binomtest(wins,wins+losses,.5).pvalue) if wins+losses else 1.0}
    pending=payload.get('pending',[])
    return {'status':'not_met' if fail else 'unknown' if pending else 'met','failures':sorted(set(fail)),
            'unknowns':pending,'counts':counts,'cash_per_qualified_open':unit,'paired':comparisons,
            'general_superiority':'not_established'}
