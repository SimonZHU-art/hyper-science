"""Locate conservative, review-only links between new material and a watch condition."""

import re

from app.evidence import normalized_text
from app.serialization import digest


GENERIC = set('after another available becomes before confirm conditions controlled data dataset evidence experiment '
              'further independently material measured measurement measurements method model need obtain observation observations '
              'repeat repeated report research result results review same study testing trial validated verification with'.split())
MEASURES = re.compile(r'\b(?:data(?:set)?|observations?|measurements?)\b|数据|测量|观测')
QUOTED = re.compile(r'["“「『](.{3,120}?)["”」』]')
ZH_FILLERS = re.compile(r'出现|获得|取得|提供|完成|之后|以后|后复核|后重看|重新|如果|当|是否')


def _words(text):
    return {word for word in re.findall(r'[a-z][a-z0-9_-]{3,}',text) if word not in GENERIC}


def material_passages(source):
    """Keep real source locators and bounded text spans for the review receipt."""
    for page in source['pages']:
        text=page['text']
        page_sha256=digest(text)
        for start in range(0,len(text),1400):
            quote=text[start:start+1600].strip()
            if quote:
                yield {'locator':page['locator'],'quote':quote,'page_sha256':page_sha256}


def match_watch_condition(passages, condition):
    condition=normalized_text(condition)
    named=sorted(set(QUOTED.findall(condition)),key=lambda value:(-len(value),value))
    named.extend(term for term in ZH_FILLERS.split(condition)
                 if re.fullmatch(r'[\u3400-\u9fff]{5,30}',term) and term not in ('补充实验材料','有新的证据'))
    words=_words(condition)
    measures=bool(MEASURES.search(condition))
    for passage in passages:
        text=normalized_text(passage['quote'])
        if located:=next((phrase for phrase in named if phrase in text),None):
            return {**passage,'basis':'condition_phrase','terms':[located]}
        shared=words & _words(text)
        if (len(shared)>=2 and len(shared)*3>=len(words)*2) or (
            len(words)==len(shared)==1 and len(next(iter(shared)))>=8 and measures and MEASURES.search(text)
        ):
            return {**passage,'basis':'condition_terms','terms':sorted(shared)}
    return None
