"""Bibliographic grouping and local reranking keep every source version addressable."""
from collections import defaultdict

import networkx as nx

from app.embeddings import semantic_scores
from app.evidence import normalized_text, public_source_key


VERSION_RELATIONS = {'is-preprint-of', 'has-preprint', 'is-version-of',
                     'has-version', 'is-identical-to', 'is-same-as'}


def explicit_version_links(work):
    return [{'relation': kind, 'doi': entry['id']}
            for kind, items in (work.get('relation') or {}).items() if kind in VERSION_RELATIONS
            for entry in items if entry.get('id-type') == 'doi' and entry.get('id')]


def literature_groups(records):
    """Use clear bibliographic links. Equal titles alone cannot merge distinct DOIs."""
    graph = nx.Graph()
    titles = defaultdict(list)
    keys = [public_source_key(record) for record in records]
    for index, (record, key) in enumerate(zip(records, keys, strict=True)):
        graph.add_node(index)
        if not key.startswith('title:'):
            graph.add_edge(index, key)
        for link in record.get('version_links', []):
            if link.get('relation') in VERSION_RELATIONS and link.get('doi'):
                graph.add_edge(index, public_source_key(link))
        title = normalized_text(record.get('title') or '')
        author = normalized_text(record.get('lead_author') or '')
        if title and author and record.get('year'):
            titles[title, author, record['year']].append(index)
    for members in titles.values():
        known_dois = {keys[index] for index in members if keys[index].startswith('doi:')}
        if len(known_dois) <= 1:
            for index in members[1:]:
                graph.add_edge(members[0], index)
    return sorted(sorted(node for node in group if isinstance(node, int))
                  for group in nx.connected_components(graph))


def screen_literature(query, records):
    """Fuse provider and semantic ranks without interpreting distance as proof."""
    documents = [' '.join(filter(None,(row['title'],row.get('abstract')))) for row in records]
    scores, backend = semantic_scores(query, documents)
    vector_order = sorted((index for index, score in enumerate(scores) if score is not None),
                          key=scores.__getitem__, reverse=True)
    vector_rank = {index: rank for rank, index in enumerate(vector_order, 1)}
    order = sorted(range(len(records)), key=lambda index: (
        -(1 / (12 + index + 1) + (1 / (12 + vector_rank[index]) if index in vector_rank else 0)), index))
    screened = [records[index] for index in order]
    receipt = {'backend': backend, 'records': [
        {'key': public_source_key(records[index]), 'provider_rank': index+1, 'semantic_rank': vector_rank.get(index),
         'semantic_similarity': scores[index], 'rank': position}
        for position, index in enumerate(order, 1)]}
    return screened, receipt
