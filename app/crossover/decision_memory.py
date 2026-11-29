"""Recognize repeated rejected mappings without depending on their display titles."""
import re

from app.evidence import normalized_text, public_source_key
from app.crossover.publication_identity import publication_identifier
from app.frame_structure import mapping_frame_bindings
from app.literature import VERSION_RELATIONS, literature_groups
from app.serialization import digest


RELATED_SCORE_MINIMUM=0.82
FAILURE_SIGNATURE_VERSION=5


def _indexed_source_key(source):
    if source and (source.get('doi') or (source.get('provider')=='OpenAlex' and
        re.fullmatch(r'https://openalex\.org/W[0-9]+/?',source.get('url') or ''))):
        return public_source_key(source)
    if source and source.get('provider')=='arXiv':
        kind,identifier=publication_identifier(source)
        if kind=='arxiv' and re.search(r'v[1-9][0-9]*$',identifier):
            return public_source_key(source)
    return None


def with_failure_origin(candidate,source):
    native=candidate.get('native_mechanism')
    key=_indexed_source_key(source)
    if not native or native.get('origin_fingerprint') or not key or not all(
        native.get(key) for key in ('source_object','mechanism_quote')
    ):
        return candidate
    anchor=digest([key,normalized_text(native['source_object']),normalized_text(native['mechanism_quote'])])
    return {**candidate,'native_mechanism':{**native,'origin_fingerprint':anchor}}


def _composition_context(candidate):
    composition=candidate.get('composition')
    if not composition:
        return None
    components={ref['id']:(ref.get('sha256') or 'primary') for ref in composition['components']}
    interfaces=sorted((components[link['source']],link['source_role'],components[link['target']],link['target_role'],
                       normalized_text(link['relationship'])) for link in composition['interfaces'])
    return {'components':sorted(components.values()),'interfaces':interfaces,
            'assumptions':sorted(normalized_text(item) for item in composition['assumptions'])}


def _axis_context(candidate):
    return {key:{'parameters':item['parameters'],'range':normalized_text(item['application_range']),
                 'units':[[point['source_unit'],point['target_unit']] for point in item['points']]}
            for key,item in candidate.get('calibrations',{}).items()}

def mapping_signature(candidate, frame=None):
    proposal = candidate.get('proposal') or {}
    native = candidate.get('native_mechanism') or {}
    if not native.get('native_id') or not proposal.get('target_entities'):
        return None
    source = {entry['entity_id']: (normalized_text(entry['label']), entry.get('role_type', 'unknown'))
              for entry in native['entities']}
    target = {entry['entity_id']: (normalized_text(entry['label']), entry.get('role_type', 'unknown'))
              for entry in proposal['target_entities']}
    if frame and any(row.get('target_aliases') for row in frame.get('review_items',[])):
        binding=mapping_frame_bindings(proposal,frame) or {}
        duplicates=set(binding.get('duplicate_targets',[]))
        for identifier,role in binding.get('roles',{}).items():
            if (role.get('matched_alias') and identifier not in duplicates and
                role['role_type']!='unknown' and role['role_type']==role['target_type']):
                target[identifier]=(normalized_text(role['term']),role['role_type'])
    pairs = sorted((source[row['source_entity_id']], target[row['target_entity_id']])
                   for row in proposal['mapping'])
    edges = sorted((source[row['from_entity_id']], source[row['to_entity_id']], row['direction'])
                   for row in native['relations'])
    target_edges = sorted((target[row['target_from_id']], target[row['target_to_id']], row['target_direction'])
                          for row in proposal['relations'])
    conditions = {
        name: sorted(normalized_text(item) for item in proposal.get(name, []))
        for name in ('conditions', 'failures')
    }
    payload={
        'native_id': native.get('origin_fingerprint',native['native_id']), 'source_graph': edges, 'mapped_graph': target_edges,
        'mapping': pairs, 'conditions': conditions,
        'assumptions': sorted(normalized_text(row['extra_assumption']) for row in proposal['mapping']),
        'hypothesis': normalized_text(proposal.get('hypothesis', '')),
    }
    if native.get('origin_fingerprint'):
        payload['source_scope']={'system_kind':native.get('system_kind'),
            **{key:sorted(normalized_text(item) for item in native.get(key,[])) for key in ('conditions','failures')},
            'requirements':sorted({(item['key'],item['required']) for item in native.get('recall_preconditions',[])})}
    if composition:=_composition_context(candidate):
        payload['composition']=composition
    if axes:=_axis_context(candidate):
        payload['axes']=axes
    return digest(payload)


def structural_scope_signature(candidate):
    """Recall a possible repeat separately from exact hypothesis-level suppression."""
    proposal=candidate.get('proposal') or {}
    native=candidate.get('native_mechanism') or {}
    if not native.get('native_id') or not proposal.get('target_entities'):
        return None
    targets={node['entity_id']:node.get('role_type','unknown') for node in proposal['target_entities']}
    relations=sorted((targets[edge['target_from_id']],edge['target_direction'],targets[edge['target_to_id']])
                     for edge in proposal.get('relations',[]))
    if not relations or any('unknown' in edge for edge in relations):return None
    payload=[native.get('origin_fingerprint',native['native_id']),relations,sorted(normalized_text(text) for text in proposal.get('conditions',[]))]
    if composition:=_composition_context(candidate):
        payload.append(composition)
    if axes:=_axis_context(candidate):
        payload.append(axes)
    return digest(payload)


def related_failure_profile(candidate,frame,public_sources):
    """Use article identity and typed directions to bound semantic recall."""
    proposal=candidate.get('proposal') or {}
    native=candidate.get('native_mechanism') or {}
    record=public_sources.get(native.get('source_id'))
    source_key=_indexed_source_key(record)
    if not source_key or not proposal.get('mapping_compilation') or not proposal.get('relations'):
        return None
    source={item['entity_id']:item.get('role_type','unknown') for item in native['entities']}
    target={item['entity_id']:item.get('role_type','unknown') for item in proposal['target_entities']}
    edges={item['relation_id']:item for item in native['relations']}
    signatures=[]
    for link in proposal['relations']:
        edge=edges[link['source_relation_id']]
        signatures.append((source[edge['from_entity_id']],edge['direction'],source[edge['to_entity_id']],
                           target[link['target_from_id']],link['target_direction'],target[link['target_to_id']]))
    if any('unknown' in row for row in signatures):
        return None
    coverage=sorted((row['key'],row['value']) for row in frame.get('applicability',[]) if row['value']!='unknown')
    context=[sorted(signatures),coverage,frame.get('kind'),_composition_context(candidate)]
    if axes:=_axis_context(candidate):
        context.append(axes)
    scope=digest([source_key,*context])
    conditions=[*proposal.get('conditions',[]),*proposal.get('failures',[]),frame.get('assumptions','')]
    return {'scope':scope,'source_key':source_key,'conditions':' '.join(conditions)[:1800],
            'hypothesis':proposal.get('hypothesis','')[:1000], 'structural_context':digest(context),
            'publication':{'doi':record.get('doi'),'url':record.get('url'),'version_links':[item for item in record.get('version_links',[])
                                                               if item.get('relation') in VERSION_RELATIONS]}}


def find_related_failures(profiles,known,encoder):
    suggestions={}
    publications=[profile['publication'] for profile in [*profiles.values(),*(row['profile'] for row in known)]
                  if profile and profile.get('publication')]
    source_families={}
    for group in literature_groups(publications):
        source_families.update({public_source_key(publications[index]):group[0] for index in group})

    def related(left,right):
        if left['scope']==right['scope']:
            return True
        a,b=source_families.get(left['source_key']),source_families.get(right['source_key'])
        return (a is not None and a==b and left.get('structural_context') and
                left['structural_context']==right.get('structural_context'))

    for draft,profile in profiles.items():
        if not profile or not profile['conditions'].strip() or not profile['hypothesis'].strip():
            continue
        possible=[row for row in known if related(profile,row['profile'])][:12]
        if not possible:
            continue
        condition_scores,model=encoder(profile['conditions'],[row['profile']['conditions'] for row in possible])
        hypothesis_scores,_=encoder(profile['hypothesis'],[row['profile']['hypothesis'] for row in possible])
        ranked=[]
        for row,condition,hypothesis in zip(possible,condition_scores,hypothesis_scores,strict=True):
            if condition is not None and hypothesis is not None and min(condition,hypothesis)>=RELATED_SCORE_MINIMUM:
                ranked.append((min(condition,hypothesis),row,condition,hypothesis))
        if ranked:
            _,best,condition,hypothesis=max(ranked,key=lambda item:item[0])
            suggestions[draft]={**{key:value for key,value in best.items() if key!='profile'},
                                'match':'semantic_review','condition_similarity':condition,'hypothesis_similarity':hypothesis,
                                'source_relation':'same_publication' if profile['source_key']==best['profile']['source_key'] else 'linked_publication_versions',
                                'retrieval_model':model.get('model'),'revision':model.get('revision')}
    return suggestions
