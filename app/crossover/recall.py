"""Mechanism recall scores retrieval signals; only reviewed constraints can exclude."""
from collections import Counter
import re

import networkx as nx

from app.crossover.graph import native_graph_errors
from app.embeddings import semantic_scores
from app.evidence import normalized_text, public_source_key
from app.frame_structure import reviewed_target_graph
from app.mechanisms import equivalence_key
from app.serialization import digest


def mechanism_origin(source, native):
    return digest([public_source_key(source), normalized_text(native['source_object']),
                   normalized_text(native['mechanism_quote'])])


def version_mechanism_key(native):
    """Require the same anchor, graph and boundaries within a bibliographic family."""
    if any(not isinstance(node,dict) for node in native['entities']) or native_graph_errors(native):
        return None
    labels = [normalized_text(node['label']) for node in native['entities']]
    if not all(labels) or len(labels) != len(set(labels)):
        return None
    content = {
        **native, 'kind':'mechanism', 'mechanism':native['mechanism_quote'],
        'units':{}, 'assumptions':[], 'scale':'',
        'requirements':[{'key':item['key'],'value':item['required']} for item in native.get('recall_preconditions',[])],
    }
    return digest([normalized_text(native['source_object']), equivalence_key(content)])


def mapping_evidence_band(receipt):
    if receipt['exact_typed_graph']:
        return 0
    return 1 if receipt['structure'] > 0 else 2


def check_requirements(frame, requirements):
    available = {item['key']:item for item in frame.get('applicability', [])}
    checks = []
    for requirement in requirements:
        observed = available.get(requirement['key'], {})
        actual = observed.get('value', 'unknown')
        needed = requirement['value']
        status = 'unknown' if 'unknown' in (needed, actual) else 'met' if needed == actual else 'not_met'
        checks.append({'key':requirement['key'],'status':status,'required':needed,'available':actual})
    return checks


def target_graph(agenda, frame):
    reviewed = reviewed_target_graph(frame)
    if reviewed and not native_graph_errors(reviewed):
        return reviewed, 'researcher_reviewed'
    proposal = agenda.get('target_graph')
    if not proposal:
        return None, 'no_graph'
    known = {normalized_text(label) for label in frame.get('entities', []) + frame.get('observables', [])}
    labels = {normalized_text(item['label']) for item in proposal['entities']}
    if len(labels) != len(proposal['entities']) or labels - known or native_graph_errors(proposal):
        return None, 'invalid_or_unanchored_graph'
    return proposal, 'anchored_draft'


def structure_model(content):
    graph = nx.MultiDiGraph()
    for node in content['entities']:
        graph.add_node(node['entity_id'], role=node['role_type'])
    for edge in content['relations']:
        graph.add_edge(edge['from_entity_id'],edge['to_entity_id'],direction=edge['direction'])
    return graph


def structural_score(target, content):
    if target is None:
        return 0.0, False
    source = structure_model(content)

    def signatures(graph):
        edges = ((graph.nodes[a]['role'], attrs['direction'], graph.nodes[b]['role'])
                 for a, b, attrs in graph.edges(data=True))
        return Counter(item for item in edges if 'unknown' not in item)

    target_edges, source_edges = signatures(target), signatures(source)
    common = sum((target_edges & source_edges).values())
    covered = 2 * common / (target.number_of_edges() + source.number_of_edges())
    exact = covered == 1 and nx.is_isomorphic(
        target, source, node_match=nx.algorithms.isomorphism.categorical_node_match('role','unknown'),
        edge_match=nx.algorithms.isomorphism.categorical_multiedge_match('direction','unknown'),
    )
    return round(covered, 6), exact


def terms(text):
    fragments = re.findall(r'[\u3400-\u9fff]+|[^\W\d_]+', normalized_text(text))
    items = set()
    for fragment in fragments:
        if '\u3400' <= fragment[0] <= '\u9fff':
            items.update(fragment[i:i+2] for i in range(len(fragment)-1))
        elif len(fragment) >= 3:
            items.add(fragment)
    return items


def rank_mechanisms(brief, frame, agenda, entries, *, embed=semantic_scores):
    """One entry per mechanism, with an immutable ranking receipt for every lane."""
    graph, graph_status = target_graph(agenda, frame)
    graph = structure_model(graph) if graph else None
    query=' '.join([brief['question'], frame.get('relationship',''), agenda['abstraction']])
    qterms = terms(query)
    rows = []
    eligible = []
    for entry in entries:
        content = entry['content']
        checks = entry['checks'] if 'checks' in entry else check_requirements(frame, entry.get('requirements', []))
        receipt = {'id':entry['id'],'title':content['title'],'requirements':checks,
                   'verification_effort':entry.get('verification_effort','unknown')}
        if entry.get('reference'):
            receipt['card'] = entry['reference']
        row = {**receipt, 'status':'blocked_precondition' if any(c['status']=='not_met' for c in checks) else 'ranked'}
        rows.append(row)
        if row['status'] == 'ranked':
            doc = ' '.join([content['title'], content['mechanism'], *(node['label'] for node in content['entities'])])
            dterms = terms(doc)
            lexical = len(qterms & dterms) / max(1, len(qterms | dterms))
            structure, exact = structural_score(graph, content)
            row.update(lexical=round(lexical, 6), structure=structure, exact_typed_graph=exact, semantic=None)
            eligible.append((row, doc))

    scores, backend = embed(query, [doc for _, doc in eligible])
    for (row, _), similarity in zip(eligible, scores, strict=True):
        row['semantic'] = similarity
        row['lanes'] = []
        row['fusion'] = 0.0
    for name in ('structure','lexical','semantic'):
        lane = sorted((row for row, _ in eligible if row[name] is not None and row[name]>0),
                      key=lambda row: row[name], reverse=True)
        last_score, position = None, None
        for index, row in enumerate(lane, 1):
            if row[name]!=last_score:
                last_score, position=row[name],index
            row['lanes'].append(name)
            row['fusion'] += 1 / (10+position)

    effort = {'standard':1,'unknown':0,'specialized':-1}
    ordered=sorted((row for row, _ in eligible), key=lambda row:(row['exact_typed_graph'],row['structure'],
                   effort[row['verification_effort']],round(row['fusion'],8)), reverse=True)
    for rank, row in enumerate(ordered,1):
        row['rank']=rank
        row['fusion']=round(row['fusion'],6)
    return ordered, {'target_graph':graph_status, 'vector':backend, 'records':rows,
                     'policy':'traceable condition filter; typed graph, estimated verification effort and reciprocal ranks; retrieval only'}
