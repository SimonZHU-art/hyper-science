"""Source affiliation evidence. Never infer discipline from model prose alone."""
import re


# Use the work's primary category. Cross-listings do not establish a source field.
# Each entry maps a bounded category family to a field in the recall catalogue.
ARXIV_FIELDS={
    17:('Computer Science',('cs.*',)),
    20:('Economics, Econometrics and Finance',('econ.*',)),
    22:('Engineering',('eess.*',)),
    26:('Mathematics',('math.*',)),
    31:('Physics and Astronomy',('physics.*','astro-ph.*','cond-mat.*','hep-*','gr-qc','quant-ph','math-ph','nucl-*')),
}


def arxiv_taxonomy(category,field_id):
    entry=ARXIV_FIELDS.get(field_id)
    if not entry or not any(category.startswith(pattern[:-1]) if pattern.endswith('*') else category==pattern
                            for pattern in entry[1]):
        return None
    domain=(2,'Social Sciences') if field_id==20 else (3,'Physical Sciences')
    return {'field':{'id':f'https://openalex.org/fields/{field_id}','display_name':entry[0]},
            'domain':{'id':f'https://openalex.org/domains/{domain[0]}','display_name':domain[1]},'subfield':{}}


def number(identifier):
    try:return int(str(identifier).rstrip('/').rsplit('/',1)[-1])
    except (ValueError,TypeError):return None


def classify(native,source,target):
    taxonomy=source.get('taxonomy') or {};field=taxonomy.get('field') or {}
    field_id=number(field.get('id'));target_id=target.get('field_id')
    label='unverified_source';reason='资料缺少可追溯的学科分类，不能计为跨学科来源。'
    provider=source.get('provider')
    verified_arxiv=(provider=='arXiv' and source.get('taxonomy_provider')=='arXiv primary category'
                    and arxiv_taxonomy(source.get('source_category') or '',field_id)==taxonomy)
    if (provider=='OpenAlex' or verified_arxiv) and field_id is not None and native['system_kind']!='other' and target.get('system_kind')!='other':
        if field_id==target_id:
            label='same_domain_reference';reason='来源文献的索引学科与目标学科相同，作为同领域参照。'
        elif native['system_kind']==target.get('system_kind'):
            label='adjacent_domain_reference';reason='索引学科不同，但来源研究对象仍属于与目标相同的系统类型，作为相邻方法参照。'
        else:
            label='cross_domain_candidate';reason='索引学科与来源系统类型均有区别；可进入跨学科迁移探索，科学对应仍待核。'
    return {'classification':label,'reason':reason,'source_field':field,'source_domain':taxonomy.get('domain') or {},
        'target_field':target.get('field') or {},'source_system_kind':native['system_kind'],
        'target_system_kind':target.get('system_kind'),'source_object':native['source_object'],
        'basis':('arXiv primary category mapped to the recall field + target-blind source extraction; not independent domain review' if verified_arxiv
                 else 'OpenAlex assigned field + target-blind, quote-grounded source-system extraction; not independent domain review'),
        'scientific_equivalence':'unknown'}


def target_terms_in_query(query,terms):
    text=query.casefold()
    return [t for t in terms if len(t.strip())>=3 and re.search(r'(?<!\w)'+re.escape(t.casefold().strip())+r'(?!\w)',text)]
