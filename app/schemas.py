from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True, allow_inf_nan=False)


ResearchQuestion = Annotated[str, Field(min_length=1, max_length=12000)]


class BriefDefinition(StrictModel):
    title: str = Field(min_length=2, max_length=160)
    goal: str = Field(default='', max_length=4000)
    baseline: str = Field(default='', max_length=4000)
    constraints: str = Field(default='', max_length=4000)


class Brief(BriefDefinition):
    question: ResearchQuestion


class Variable(StrictModel):
    role: Literal['drive','flow','resistance']
    name: str = Field(min_length=1, max_length=100)
    unit: str = Field(min_length=1, max_length=100)
    scale: float = Field(default=1, gt=0, le=1e15)


class FrameDraft(StrictModel):
    kind: Literal['linear_transport','open_problem'] = 'linear_transport'
    domain: str = Field(min_length=2, max_length=120)
    variables: list[Variable] = Field(default_factory=list, max_length=3)
    relationship: str = Field(default='', max_length=500)
    linearity: Literal['met','not_met','unknown'] = 'unknown'
    steady: Literal['met','not_met','unknown'] = 'unknown'
    parameter_fixed: Literal['met','not_met','unknown'] = 'unknown'
    assumptions: str = Field(default='', max_length=4000)
    unknowns: list[str] = Field(default_factory=list, max_length=30)
    entities: list[str] = Field(default_factory=list, max_length=20)
    relations: list[str] = Field(default_factory=list, max_length=20)
    observables: list[str] = Field(default_factory=list, max_length=20)


FrameItem = Annotated[str, Field(min_length=1, max_length=500)]
MAX_FRAME_REVIEW_ITEMS = 80


class FrameEvidence(StrictModel):
    source_id: str = Field(min_length=1, max_length=80)
    locator: str = Field(min_length=1, max_length=240)
    quote: str = Field(min_length=2, max_length=4000)


class FrameRelation(StrictModel):
    from_item: str = Field(pattern=r'^[A-Za-z0-9_-]{1,50}$')
    to_item: str = Field(pattern=r'^[A-Za-z0-9_-]{1,50}$')
    direction: Literal['promotes','inhibits','associates','unknown']


class FrameReviewItem(StrictModel):
    id: str = Field(pattern=r'^[A-Za-z0-9_-]{1,50}$')
    kind: Literal['entity','variable','relation','resource','feedback','time_scale','space_scale','constraint','goal','baseline','observable']
    label: FrameItem
    basis: Literal['assumption','unknown','question','material'] = 'unknown'
    unit: str = Field(default='', max_length=100)
    evidence: FrameEvidence | None = None
    question_quote: str | None = Field(default=None,min_length=1,max_length=500)
    conflict_with: str | None = Field(default=None, pattern=r'^[A-Za-z0-9_-]{1,50}$')
    target_term: str | None = Field(default=None,min_length=1,max_length=250)
    target_type: Literal['structure','component','process','state','parameter','observable','unknown'] | None = None
    target_aliases: list[Annotated[str,Field(min_length=1,max_length=250)]] = Field(default_factory=list,max_length=12)
    target_relation: FrameRelation | None = None


class ApplicabilityCondition(StrictModel):
    key: str = Field(pattern=r'^[a-z][a-z0-9_]{1,47}$')
    value: Literal['present','absent','unknown']
    reason: str = Field(min_length=2, max_length=600)


def check_condition_keys(conditions):
    if len({condition.key for condition in conditions}) != len(conditions):
        raise ValueError('同一前提只能填写一次')


class Frame(FrameDraft):
    review_items: list[FrameReviewItem] = Field(default_factory=list, max_length=MAX_FRAME_REVIEW_ITEMS)
    applicability: list[ApplicabilityCondition] = Field(default_factory=list, max_length=16)

    @model_validator(mode='after')
    def unique_conditions(self):
        check_condition_keys(self.applicability)
        return self


class OpenTopicFrame(Frame):
    kind: Literal['open_problem'] = 'open_problem'
    variables: list[Variable] = Field(default_factory=list, max_length=0)
    linearity: Literal['unknown'] = 'unknown'
    steady: Literal['unknown'] = 'unknown'
    parameter_fixed: Literal['unknown'] = 'unknown'
    entities: list[FrameItem] = Field(min_length=1, max_length=20)
    relations: list[FrameItem] = Field(min_length=1, max_length=20)
    observables: list[FrameItem] = Field(min_length=1, max_length=20)
    unknowns: list[FrameItem] = Field(min_length=1, max_length=30)


def frame_for_model(frame):
    """Expose the confirmed problem fields; local review notes stay in the snapshot."""
    allowed = set(FrameDraft.model_fields) | {'id', 'version', 'confirmed'}
    return {key: value for key, value in frame.items() if key in allowed}


class TopicDraftRequest(StrictModel):
    question: ResearchQuestion
    language: Literal['zh-CN', 'en'] = 'zh-CN'
    consent_to_send_question: bool = False


class TopicAdoption(StrictModel):
    brief_draft_id: str | None = Field(default=None, pattern=r'^[a-f0-9]{32}$')
    frame_draft_id: str | None = Field(default=None, pattern=r'^[a-f0-9]{32}$')


class NewProject(Brief):
    draft_adoption: TopicAdoption | None = None


class ConfirmFrame(StrictModel):
    frame: Frame
    confirmed: bool


class Decision(StrictModel):
    action: Literal['adopt','park','reject','needs_evidence']
    reason: str = Field(min_length=2, max_length=4000)
    revisit_when: str = Field(default='', max_length=2000)


class SearchQuery(StrictModel):
    query: str = Field(min_length=2, max_length=500)


class EvidenceReview(StrictModel):
    action: Literal['include', 'exclude', 'annotate']
    reason: str = Field(min_length=2, max_length=2000)
    locator: str | None = Field(default=None, max_length=200)
    quote: str | None = Field(default=None, max_length=4000)
    expected_seq: int | None = Field(default=None, ge=1)


class ReferenceImport(StrictModel):
    doi: str = Field(min_length=4, max_length=300)


class PlanInput(StrictModel):
    candidate_id: str
    dataset_id: str
    baseline: Literal['train_mean','linear_intercept'] = 'train_mean'
    holdout_fraction: float = Field(default=.3, ge=.2, le=.5)
    relative_rmse_limit: float = Field(default=.1, gt=0, le=2)
    baseline_ratio_limit: float = Field(default=1, gt=0, le=2)
    minimum_points: int = Field(default=10, ge=10, le=5000)
    prediction: str = Field(min_length=8, max_length=4000)
    refutation: str = Field(min_length=8, max_length=4000)
    exploratory_consent: bool


class SaveAsset(StrictModel):
    run_id: str
    title: str = Field(min_length=2, max_length=200)
    note: str = Field(default='', max_length=8000)


class ModelAssist(StrictModel):
    consent_to_send_question: bool = False


class CandidateAdvice(StrictModel):
    candidate_id: str
    mapping_rationale: str = Field(min_length=8,max_length=4000)
    hypothesis: str = Field(min_length=8,max_length=4000)
    key_risks: list[str] = Field(min_length=1,max_length=8)
    prediction: str = Field(min_length=8,max_length=4000)
    refutation: str = Field(min_length=8,max_length=4000)
    novelty_caveat: str = Field(min_length=8,max_length=2000)


class AdviceSet(StrictModel):
    candidates: list[CandidateAdvice] = Field(min_length=1,max_length=3)
