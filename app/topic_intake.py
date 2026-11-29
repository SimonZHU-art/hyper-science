"""Structural and provenance checks for suggested briefs and problem frames."""
import re
from typing import Literal
from unicodedata import normalize

from pydantic import Field, ValidationError

from app.schemas import BriefDefinition, FrameItem, OpenTopicFrame, StrictModel
from app.evidence import normalized_text
from app.serialization import digest


POLICY = {
    'id': 'topic-intake-v3',
    'brief': 'original question preserved; focus quoted; stated baseline and constraints copied from question',
    'frame': 'build editable review items from verified question excerpts and checked references; ground explicit observable unit annotations in the original question; proposed directions stay unknown',
    'authority': 'adoption saves an editable draft; confirmation and discovery consent are separate actions',
}
POLICY_HASH = digest(POLICY)


class QualifiedField(StrictModel):
    status: Literal['stated', 'suggested', 'unknown']
    text: str = Field(default='', max_length=4000)
    quote: str = Field(default='', max_length=500)


class ProposedBrief(StrictModel):
    title: str = Field(min_length=2, max_length=160)
    focus_quote: str = Field(min_length=1, max_length=500)
    goal: str = Field(min_length=1, max_length=4000)
    baseline: QualifiedField
    constraints: QualifiedField


class EntitySlot(StrictModel):
    id: str = Field(pattern=r'^E[1-9][0-9]?$')
    label: FrameItem
    quote: str = Field(default='', max_length=500)


class RelationSlot(StrictModel):
    source_id: str
    target_id: str
    hypothesis: FrameItem
    kind: Literal['relation','feedback'] = 'relation'
    quote: str = Field(default='',max_length=500)


class ObservableSlot(StrictModel):
    entity_id: str
    description: FrameItem
    quote: str = Field(default='',max_length=500)
    unit: str = Field(default='',max_length=100)


class ReviewSlot(StrictModel):
    kind: Literal['variable','resource','time_scale','space_scale','constraint','goal','baseline']
    description: FrameItem
    quote: str = Field(default='',max_length=500)
    unit: str = Field(default='',max_length=100)
    status: Literal['suggested','unknown'] = 'suggested'


class ProposedFrame(StrictModel):
    domain: str = Field(min_length=2, max_length=120)
    entities: list[EntitySlot] = Field(min_length=1, max_length=20)
    relations: list[RelationSlot] = Field(min_length=1, max_length=20)
    observables: list[ObservableSlot] = Field(min_length=1, max_length=20)
    review_slots: list[ReviewSlot] = Field(default_factory=list,max_length=12)
    assumptions: str = Field(default='', max_length=4000)
    unknowns: list[FrameItem] = Field(min_length=1, max_length=30)


class ProposedTopic(StrictModel):
    brief: ProposedBrief
    frame: ProposedFrame


def _matches_question(quote, question):
    return bool(quote and any(char.isalnum() for char in quote) and quote in question)


def _declared_unit(label, unit, quote):
    """Use a literal unit only when attached to its item in the submitted question."""
    if not unit or unit not in quote:
        return ''
    term,measurement,excerpt=(normalize('NFKC',item) for item in (label,unit,quote))
    attached=rf'{re.escape(term)}\s*(?:\(\s*{re.escape(measurement)}\s*\)|(?:的)?单位(?:为|是|\s*:)\s*{re.escape(measurement)}(?=$|[\s，。；,.;)？?]))'
    return unit if re.search(attached,excerpt) else ''


def _observable_label(metric, entity):
    if not metric.unit or not _declared_unit(entity, metric.unit, metric.quote):
        return metric.description
    name,unit,description=(normalize('NFKC', item) for item in (entity,metric.unit,metric.description))
    unit=re.escape(unit)
    annotation=rf'(?:\(\s*{unit}\s*\)|以\s*{unit}\s*计|(?:measured|reported)\s+in\s+{unit})'
    if re.fullmatch(rf'{re.escape(name)}\s*,?\s*{annotation}\s*[.。]?',description):
        return entity
    return metric.description


def _review_item(identifier,kind,label,question,quote='',*,unit='',term=None,role=None,edge=None):
    quote=quote or (label if _matches_question(label,question) else '')
    return {'id':identifier,'kind':kind,'label':label,
            'basis':'question' if quote and label in quote else 'assumption',
            'question_quote':quote or None,'unit':_declared_unit(label,unit,quote),
            'target_term':term,'target_type':role if term else None,'target_relation':edge}


def _check_brief(data, question, language):
    brief = ProposedBrief.model_validate(data)
    issues = []
    if not _matches_question(brief.focus_quote, question):
        issues.append('课题定义缺少能在原问题中定位的研究重点。')
    fields = {}
    for name in ('baseline', 'constraints'):
        field = getattr(brief, name)
        if field.status == 'unknown':
            fields[name] = ''
        elif field.status == 'suggested' and field.text:
            prefix = 'Suggested: ' if language == 'en' else '建议：'
            fields[name] = prefix + field.text
        elif field.status == 'stated' and _matches_question(field.quote, question):
            fields[name] = field.quote
        else:
            issues.append('已有方法或约束缺少可定位原文，或建议内容为空。')
    if issues:
        return None, issues
    result = BriefDefinition(title=brief.title, goal=brief.goal, **fields)
    return result.model_dump(), []


def _check_frame(data, question, language):
    frame = ProposedFrame.model_validate(data)
    labels = {entity.id: entity.label for entity in frame.entities}
    issues = []
    if len(labels) != len(frame.entities) or len({normalized_text(label) for label in labels.values()}) != len(labels):
        issues.append('问题结构存在重复的研究对象。')
    anchors = {entity.id: entity.quote or entity.label for entity in frame.entities
               if _matches_question(entity.quote or entity.label,question)}
    involved = {identifier for edge in frame.relations for identifier in (edge.source_id, edge.target_id)}
    if not involved.intersection(anchors) or any(
        item.quote and not _matches_question(item.quote,question)
        for item in [*frame.entities,*frame.relations,*frame.observables,*frame.review_slots]
    ):
        issues.append('问题结构中的原文锚点缺失或无法在研究问题中找到。')
    if any(edge.source_id not in labels or edge.target_id not in labels for edge in frame.relations):
        issues.append('有待检验关系引用了未定义的研究对象。')
    if any(edge.source_id==edge.target_id and edge.kind!='feedback' for edge in frame.relations):
        issues.append('同一个对象作为起点和终点时需标明反馈。')
    if any(metric.entity_id not in labels for metric in frame.observables):
        issues.append('有观测指标引用了未定义的研究对象。')
    if issues:
        return None, issues
    separator = ': ' if language == 'en' else '：'
    review_items=[]
    bindings={}
    bound_terms=set()
    for entity in frame.entities:
        identifier=f'topic-{entity.id.lower()}'
        term=entity.label if len(entity.label)<=250 else None
        review_items.append(_review_item(identifier,'entity',entity.label,question,entity.quote,term=term,role='unknown'))
        if term:
            bindings[entity.id]=identifier
            bound_terms.add(normalized_text(term))
    relations=[]
    for index,edge in enumerate(frame.relations,1):
        label=f'{labels[edge.source_id]} → {labels[edge.target_id]}{separator}{edge.hypothesis}'
        relations.append(label)
        bound=None
        if edge.source_id in bindings and edge.target_id in bindings:
            bound={'from_item':bindings[edge.source_id],'to_item':bindings[edge.target_id],'direction':'unknown'}
        review_items.append(_review_item(f'topic-r{index}',edge.kind,label,question,edge.quote,edge=bound))
    observables=[]
    for index,metric in enumerate(frame.observables,1):
        entity=labels[metric.entity_id]
        text=f'{entity}{separator}{metric.description}'
        observables.append(text)
        normalized=normalized_text(text)
        term=text if len(text)<=250 and normalized not in bound_terms else None
        if term:
            bound_terms.add(normalized)
        review_items.append(_review_item(f'topic-m{index}','observable',_observable_label(metric,entity),question,metric.quote,
                                         unit=metric.unit,term=term,role='observable'))
    for index,slot in enumerate(frame.review_slots,1):
        unit=slot.unit if slot.kind in ('variable','resource','time_scale','space_scale') else ''
        item=_review_item(f'topic-s{index}',slot.kind,slot.description,question,slot.quote,unit=unit)
        if slot.status=='unknown':
            item.update(basis='unknown',unit='')
        review_items.append(item)
    result = OpenTopicFrame(
        domain=frame.domain,
        entities=list(labels.values()),
        relations=relations,
        observables=observables,
        review_items=review_items,
        assumptions=frame.assumptions,
        unknowns=frame.unknowns,
    )
    return result.model_dump(), []


def review_topic(proposal, question, language):
    result = {'policy': POLICY['id'], 'policy_hash': POLICY_HASH, 'checks': {}, 'grounding': {}}
    for part, check in (('brief', _check_brief), ('frame', _check_frame)):
        try:
            accepted, issues = check(proposal.get(part), question, language)
        except ValidationError:
            accepted, issues = None, ['这一部分缺少必填信息或超出填写范围，可重新生成或手动补全。']
        result[part] = accepted
        result['checks'][part] = {'status': 'ready_for_review' if accepted is not None else 'needs_edit',
                                  'issues': issues}
        if accepted is not None:
            result['grounding'][part] = proposal[part]
    return result
