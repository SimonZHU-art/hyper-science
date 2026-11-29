"""Judgment layer. Pure, versioned policy; workers cannot self-certify gates."""
import re
import networkx as nx
from app.serialization import digest
from app.crossover.discipline import classify
from app.crossover.graph import native_graph_errors,closure,as_legacy
from app.crossover.mapping import COMPILER, compile_mapping, type_check

POLICY={
    'id':'active-crossover-judgment-v4-compiled-mapping',
    'required_routes':['baseline','source','challenge'],
    'minimum_source_domains':3,
    'minimum_portfolio_fields':2,
    'model_call_limit':'frozen request model_call_budget; every repair and expansion counts',
    'source_first':'target-blind native mechanism extraction; actual indexed discipline and source system differ from target',
    'relation_check':'stable entity IDs; account for every native entity and relation; direction preservation is not scientific equivalence',
    'mapping_compiler':COMPILER,
    'role_type_check':'compatible, unresolved, bridge_required or bridge_proposed; cross-type pairs stay exploratory pending evidence; narrow label signals cross-check annotations',
    'exploration':'field-balanced batches; format repair and evidence expansion have distinct journaled paths',
    'origin_eligibility':'registered source and anchored quotation; retrieval route does not certify or disqualify mechanism applicability',
    'scientific_review':'not_run',
    'automatic_execution':False,
    'priority_basis':'traceability/completeness only; not probability of scientific validity',
    'priority_weights':{'origin_abstract':3,'baseline_evidence':2,'challenge_evidence':2,'model_objection':1},
}
POLICY_HASH=digest(POLICY)


def compact(text):return re.sub(r'\s+',' ',text).strip().casefold()


def review_native(native,sources,target):
    source=next((s for s in sources if s['id']==native['source_id']),None);errors=[]
    if not source:return {'accepted':False,'errors':['原生机制引用未登记来源']}
    abstract=compact(source.get('abstract',''))
    for key in ('object_quote','mechanism_quote'):
        if not abstract or compact(native[key]) not in abstract:errors.append('原生机制引文未在摘要中定位：'+key)
    if compact(native['source_object']) not in compact(native['object_quote']):errors.append('来源对象未在对象引文中定位')
    if native['entities'] and isinstance(native['entities'][0],dict):errors.extend(native_graph_errors(native))
    else:
        if len(set(native['entities']))!=len(native['entities']):errors.append('原生实体重复')
        for relation in native['relations']:
            if relation['from_entity'] not in native['entities'] or relation['to_entity'] not in native['entities']:
                errors.append('原生关系引用未登记实体')
    result=classify(native,source,target)
    return {'accepted':not errors,'errors':errors,**result,'quote_traceability':'met' if not errors else 'not_met',
            'source_content_hash':digest({k:source.get(k) for k in ('title','abstract','doi','taxonomy')}),
            'claim_entailment':'not_verified'}


def review(proposal,sources,challenge=None,native=None,target=None):
    if 'target_entities' in proposal:
        integrity=closure(proposal,native)
        if not integrity['accepted']:return {'accepted':False,'errors':integrity['errors'],'error_kind':'mapping_format','mapping_closure':integrity,'draft_id':proposal['draft_id'],'anchors':[]}
        if 'mapping_compilation' in proposal:
            error = _compiled_mapping_error(proposal, native)
            if error:
                return {'accepted':False,'errors':error[1],'error_kind':error[0],'mapping_closure':integrity,
                        'draft_id':proposal['draft_id'],'anchors':[]}
            semantic = type_check(proposal, native)
        else:
            semantic = None
        p,n=as_legacy(proposal,native)
        result=_review(p,sources,challenge,n,target)
        result['mapping_closure']=integrity
        if semantic is not None:result['semantic_types']=semantic
        if result['accepted']:
            incomplete=bool(proposal['unmapped_entities'] or proposal['unmapped_relations'])
            ready=bool(challenge and challenge.get('evidence_assessment')=='sufficient_for_comparison' and
                       result['priority_components']['baseline_evidence'] and result['priority_components']['challenge_evidence'] and
                       result['formal_structure']['status']=='met' and not incomplete and
                       (semantic is None or semantic['status']=='compatible'))
            result['exploration_status']='ready_for_comparison' if ready else 'needs_more_evidence'
            result['exploration_scope']='routing signal only; neither scientific approval nor independent peer review'
            if incomplete:result['gaps'].append('原生图含明确未对应项；闭合仅表示这些缺口已交代，结构迁移仍待核。')
            if semantic is not None:result['gaps'].extend(semantic['pending'])
        return result
    return _review(proposal,sources,challenge,native,target)


def _compiled_mapping_error(proposal,native):
    generated_fields = {'target_entities','mapping','relations','unmapped_entities','unmapped_relations','mapping_compilation'}
    draft = {key:value for key,value in proposal.items() if key not in generated_fields}
    if compile_mapping(native,draft) != proposal:
        return 'mapping_format', ['冻结槽位与编译产物不一致']
    record = proposal['mapping_compilation']
    errors = []
    if record['unknown_entities']:errors.append('引用未登记实体槽位：'+'、'.join(record['unknown_entities']))
    if record['unknown_relations']:errors.append('引用未登记关系槽位：'+'、'.join(record['unknown_relations']))
    if errors:return 'mapping_format', errors
    labels = [compact(role['label']) for role in proposal['target_entities']]
    if len(set(labels)) != len(labels):
        return 'semantic_type', ['多个来源角色共用同一目标名称，需明确角色区别']
    if len(proposal['mapping']) < 2 or not proposal['relations']:
        return 'mapping_incomplete', ['缺少至少两个可对应角色和一条可讨论的迁移关系']
    return None


def _review(proposal,sources,challenge=None,native=None,target=None):
    """Check references/quotes, never infer truth from string matching or scores."""
    index={s['id']:s for s in sources};errors=[];anchors=[]
    for evidence in proposal['evidence']:
        source=index.get(evidence['source_id'])
        if not source:
            errors.append('引用未登记来源：'+evidence['source_id']);continue
        quote=compact(evidence['quote']);abstract=compact(source.get('abstract',''))
        if quote in abstract and abstract:
            locator='abstract';scope='abstract_only'
        elif quote in compact(source['title']):
            locator='title';scope='metadata_only'
        else:
            errors.append('引文未出现在取回文本：'+source['id']);continue
        anchors.append({**evidence,'locator':locator,'read_scope':scope,'source_sha256':source.get('sha256') or digest(source),
                        'quote_verified':True,'claim_entailment':'not_verified'})
    unknown=set(proposal['prior_work_ids'])-set(index)
    if unknown:errors.append('已有工作引用未登记：'+','.join(sorted(unknown)))
    if not any(a['role']=='origin' for a in anchors):
        errors.append('没有可定位的来源机制依据')
    if challenge and (set(challenge['source_ids'])-set(index)):
        errors.append('质疑引用未登记来源')
    qualification=None
    if target is not None:
        if native is None or proposal.get('native_id')!=native.get('native_id'):
            errors.append('迁移提案未绑定已登记原生机制')
        else:
            qualification=review_native(native,sources,target)
            if not qualification['accepted']:errors.extend(qualification['errors'])
            if qualification.get('classification')!='cross_domain_candidate':errors.append('来源仅为同领域、相邻方法或未核学科，不计入跨领域迁移候选')
            if any(e['source_id']!=native['source_id'] for e in proposal['evidence'] if e['role']=='origin'):
                errors.append('来源证据与冻结原生机制不一致')
            if any(m['source_element'] not in native['entities'] for m in proposal['mapping']):errors.append('来源实体在迁移阶段被改写')
            native_edges={(r['from_entity'],r['to_entity'],r['direction']) for r in native['relations']}
            if any((r['source_from'],r['source_to'],r['source_direction']) not in native_edges for r in proposal['relations']):
                errors.append('来源关系在迁移阶段被改写')
    mapping={m['source_element']:m['target_element'] for m in proposal['mapping']}
    if len(mapping)!=len(proposal['mapping']) or len(set(mapping.values()))!=len(mapping):
        errors.append('来源或目标角色重复，需拆分或解释组合关系')
    source_graph=nx.DiGraph();target_graph=nx.DiGraph();directions=[]
    for relation in proposal.get('relations',[]):
        sf,st,tf,tt=(relation[k] for k in ('source_from','source_to','target_from','target_to'))
        if mapping.get(sf)!=tf or mapping.get(st)!=tt:
            errors.append('关系端点与逐项映射不一致：'+sf+' → '+st);continue
        sd,td=relation['source_direction'],relation['target_direction']
        source_graph.add_edge(tf,tt,direction=sd);target_graph.add_edge(tf,tt,direction=td)
        directions.append('unknown' if 'unknown' in (sd,td) else 'met' if sd==td else 'not_met')
    if 'not_met' in directions:errors.append('所提结构的作用方向不一致，当前映射未通过形式检查')
    if errors:return {'accepted':False,'errors':errors,'draft_id':proposal['draft_id'],'anchors':anchors}
    origin=any(a['role']=='origin' and a['locator']=='abstract' for a in anchors)
    baseline=any(a['role']=='baseline' and 'baseline' in index[a['source_id']].get('routes',[]) for a in anchors)
    contrary=any(a['role']=='challenge' and 'challenge' in index[a['source_id']].get('routes',[]) for a in anchors)
    priority=3*int(origin)+2*int(baseline)+2*int(contrary)+int(bool(challenge))
    gaps=list(proposal['missing_evidence'])
    if not origin:gaps.append('来源机制仅有题名级依据，需读取摘要或可用正文')
    if not baseline:gaps.append('未建立与检索取得的同领域基线的有定位对照')
    if not contrary:gaps.append('尚未取得支持具体反对意见的可定位证据；检索无结果不表示不存在反证')
    gaps.extend(['引文与主张的语义蕴含尚待核查','结构对应、适用条件和真实增量尚待领域评议'])
    return {'accepted':True,'anchors':anchors,'priority':priority,'priority_max':8,
            'cross_domain':qualification,
            'policy_ref':POLICY['id'],'policy_hash':POLICY_HASH,
            'status':'exploratory_proposal' if origin else 'needs_evidence',
            'formal_structure':{'status':'met' if directions and all(d=='met' for d in directions) else 'unknown',
                'relation_count':len(directions),'source_edges':nx.to_dict_of_dicts(source_graph),
                'target_edges':nx.to_dict_of_dicts(target_graph),
                'scope':'仅检查提案图的端点与方向；模型提出的图尚未证明科学等价。'},
            'gates':{'source_traceability':'met','structural_correspondence':'unknown',
                     'boundary_applicability':'unknown','increment':'unknown','validation':'proposed',
                     'scientific_review':'not_run','auto_execute':False},'gaps':gaps,
            'priority_components':{'origin_abstract':origin,'baseline_evidence':baseline,
                                   'challenge_evidence':contrary,'model_objection':bool(challenge)}}
