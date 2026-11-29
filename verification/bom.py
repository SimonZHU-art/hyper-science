"""Stage-aware BOM validation and decimal arithmetic; no spending actions."""
from decimal import Decimal

SCENARIOS=('low','base','high')
DIMS=('cash','owner_hours','team_hours','tokens','relationship_uses')
CATS={'inference','infrastructure','tool_licenses','human_delivery','support_rework','acquisition',
      'materials_equipment','tax_payment','shutdown_migration'}
def total(rows):
    return {s:{d:float(sum(Decimal(str(x['quantity'][s]))*Decimal(str(x['per_quantity'][d][s])) for x in rows))
               for d in DIMS} for s in SCENARIOS}
def validate_bom(bom):
    rows=bom['rows'];by={x['id']:x for x in rows};assigned=[]
    if len(by)!=len(rows):raise ValueError('duplicate BOM id')
    for mid,ids in bom['milestone_lines'].items():
        if any(x not in by or by[x]['milestone_id']!=mid for x in ids):raise ValueError('wrong milestone assignment')
        if len(ids)!=len(set(ids)):raise ValueError('duplicate assignment')
        assigned.extend(ids)
        if {by[x]['category'] for x in ids}!=CATS:raise ValueError('incomplete stage categories')
        sums=total([by[x] for x in ids])
        for s in SCENARIOS:
            if sums[s]['team_hours']!=bom['milestone_totals_team_hours'][mid][s]:raise ValueError('team hours duplicate or missing')
    increments=[x['id'] for x in rows if x['phase'] in ('validation','development')]
    if sorted(assigned)!=sorted(increments):raise ValueError('orphan or multiply assigned increment')
    for row in rows:
        if set(row['per_quantity'])!=set(DIMS):raise ValueError('missing resource')
        if not row['reason'] or not row['unit']:raise ValueError('missing costing basis')
        for vals in [row['quantity'],*row['per_quantity'].values()]:
            if not 0<=vals['low']<=vals['base']<=vals['high']:raise ValueError('unordered range')
    trial=by['M2-TRIAL-INF']
    if trial['quantity']['base']!=180 or trial['per_quantity']['tokens']['base']!=200000:raise ValueError('M2 volume mismatch')
    return {'status':'passed','lines':len(rows),'milestones':len(bom['milestone_lines']),
            'M2_trial_tasks':180,'M2_trial_base_tokens':36000000,
            'stage_totals':{mid:total([by[x] for x in ids]) for mid,ids in bom['milestone_lines'].items()},
            'phase_totals':{p:total([x for x in rows if x['phase']==p]) for p in ('validation','development','operation','exit')}}
