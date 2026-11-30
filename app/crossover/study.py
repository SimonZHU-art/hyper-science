"""Compile auditable prior-work comparisons and directional tests from frozen input."""
import re

from app.crossover.graph import native_graph_errors
from app.crossover.increment import MODES as PRIOR_MODES
from app.crossover.recall import structural_score, structure_model
from app.evidence import normalized_text, public_source_key


STUDY_VERSION='study_harness_v1'
ORIGINALITY_CLAIM=re.compile(r'世界首[个次创]|全球首[个次创]|首次提出|首创|专利新颖性|world[’\']?s first|first ever|unprecedented|patent novelty|\bfirst (?:study|work|method) to\b',re.I)
UNVERIFIED_EFFECT=re.compile(r'\d+(?:[.,]\d+)?\s*(?:%|％|个百分点|百分比|倍(?:数)?|percent(?:age points?)?\b|fold\b|times\b)',re.I)


def bounded_claim(text):
    if ORIGINALITY_CLAIM.search(text):
        return '当前只能核对本轮检索范围内的差异，仍需补充已有工作对照。'
    return text


def directional_text(text):
    if UNVERIFIED_EFFECT.search(text):
        return '待以绑定的观测量和对照确认预测方向；效应大小需要实际资料或测量。'
    return text


def valid_public_anchor(anchor, sources, *, require_abstract=True):
    item=sources.get(anchor['source_id'])
    locator=anchor['locator']
    if not item or locator not in (('abstract',) if require_abstract else ('title','abstract')):
        return None
    text=item.get(locator) or ''
    quote=normalized_text(anchor['quote'])
    if not quote or quote not in normalized_text(text):
        return None
    return {**anchor,'source_sha256':item.get('sha256'),'source_key':public_source_key(item),'reading_scope':item.get('retrieval_scope'),
            'basis':'quote_located_not_entailment_review'}


def target_method_graph(proposal):
    return {'entities':proposal['target_entities'],'relations':[
        {'relation_id':row['source_relation_id'],'from_entity_id':row['target_from_id'],
         'to_entity_id':row['target_to_id'],'direction':row['target_direction']} for row in proposal['relations']]}


def evaluate_prior_work(proposal, comparisons, sources, coverage):
    index={item['id']:item for item in sources}
    graph=structure_model(target_method_graph(proposal))
    rows={}
    rejected=[]
    for entry in comparisons:
        source_id=entry['anchor']['source_id']
        anchor=valid_public_anchor(entry['anchor'],index)
        if not anchor:
            rejected.append({'source_id':source_id,'reason':'unavailable_or_unanchored_comparison'})
            continue
        if source_id in rows:
            rejected.append({'source_id':source_id,'reason':'duplicate_comparison'})
            continue
        method_graph=entry.get('method_graph')
        match=bool(method_graph and not native_graph_errors(method_graph) and structural_score(graph,method_graph)[1])
        overlap=entry['relation']=='same_method' or match
        rows[source_id]={**entry,'anchor':anchor,'method':bounded_claim(entry['method']),
            'difference':bounded_claim(entry['difference']),'typed_structure_match':match,
            'assessment':'overlap_to_verify' if overlap else 'tentative_difference' if entry['relation']=='distinct' else 'needs_review',
            'increment':'undetermined' if overlap else entry['increment'],'origin':'same_model_draft'}
    matrix=[{'source_id':item['id'],'title':item['title'],'year':item.get('year'),'url':item.get('url'),
             'reading_scope':item.get('retrieval_scope','metadata_only'),**rows.get(item['id'],{'assessment':'not_compared'})}
            for item in sources]
    state='overlap_to_verify' if any(row['assessment']=='overlap_to_verify' for row in matrix) else 'needs_review'
    if not matrix:
        state='no_hits_in_scope' if any(row.get('status')=='completed' for row in coverage) else 'coverage_incomplete'
    return {'version':STUDY_VERSION,'state':state,'coverage':coverage,'matrix':matrix,'rejected':rejected,
            'increment':'unknown','originality':'not_assessed'}


def prediction_issues(item, proposal, frame, anchor):
    observable={normalized_text(value) for value in frame.get('observables',[])}
    observable.update(normalized_text(row['label']) for row in frame.get('review_items',[]) if row['kind']=='observable')
    target={row['entity_id']:row for row in proposal['target_entities']}.get(item['target_id'])
    issues=[]
    if not target or normalized_text(item['observable']) not in observable:
        issues.append('unbound_measurement')
    if not anchor:
        issues.append('missing_evidence_anchor')
    if item['expected']==item['competing'] or normalized_text(item['intervention'])==normalized_text(item['control']):
        issues.append('indistinguishable_outcomes')
    if item['falsifier']==item['expected']:
        issues.append('invalid_falsifier')
    return issues


def evaluate_predictions(proposal, raw, frame, anchors, *, assessment=None, purpose='new_exploration', joint=False):
    targets={row['entity_id']:row for row in proposal['target_entities']}
    rows=[]
    seen=set()
    for item,anchor in zip(raw,anchors,strict=True):
        issues=prediction_issues(item,proposal,frame,anchor)
        key=(item['target_id'],normalized_text(item['observable']),normalized_text(item['intervention']))
        if key in seen:
            issues.append('duplicate_prediction')
        seen.add(key)
        rows.append({**item,'anchor':anchor,'target_label':targets.get(item['target_id'],{}).get('label'),
                     'issues':issues,'assessment':'needs_exploration' if issues else 'directional_contrast'})
    checks=(assessment or {}).get('methods',{})
    conditions={item['key']:item['value'] for item in frame.get('applicability',[])}

    def readiness(key,method):
        sign=conditions.get(key,'unknown')
        reviewed=checks.get(method,{}).get('status','unknown')
        if sign=='absent' or reviewed=='not_met':return 'not_met'
        return 'met' if sign=='present' or reviewed=='met' else 'unknown'

    availability={'measurement':readiness('calibrated_measurements','measurement'),
                  'resources':readiness('validation_resources_available','resources')}
    complete=bool(rows) and all(not row['issues'] for row in rows)
    state='ready_for_comparison' if (complete and all(value=='met' for value in availability.values())
                                      and (assessment or {}).get('action')!='blocked') else 'needs_exploration'
    return {'version':STUDY_VERSION,'state':state,'purpose':purpose,'predictions':rows,
            'availability':availability,'joint':joint,'auto_execute':False,'scientific_review':'not_run'}
