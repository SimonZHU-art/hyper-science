"""Typed proposals exchanged across the three responsibility layers."""
from typing import Literal
from pydantic import Field, model_validator
from app.schemas import StrictModel

SystemKind=Literal['artificial_computation','biological_system','ecosystem','physical_engineering','chemical_material','social_organization','mathematical_formal','other']
RoleType=Literal['structure','component','process','state','parameter','observable','unknown']
Direction=Literal['promotes','inhibits','associates','unknown']


class ExplorationDefaults(StrictModel):
    query_budget: int = Field(default=40, ge=8, le=60)
    source_budget: int = Field(default=120, ge=12, le=300)
    native_budget: int = Field(default=20, ge=1, le=80)
    candidate_budget: int = Field(default=8, ge=1, le=40)
    recommendation_budget: int = Field(default=3, ge=1, le=12)
    exploration_rounds: int = Field(default=3, ge=1, le=6)
    model_call_budget: int = Field(default=28, ge=4, le=64)
    repair_budget: int = Field(default=3, ge=0, le=8)


class DiscoveryRequest(ExplorationDefaults):
    consent_to_external_discovery: bool = False
    allow_arxiv_search: bool = False
    continue_from: str | None = Field(default=None,pattern=r'^[a-f0-9]{32}$')
    revisit_task_id: str | None = Field(default=None,pattern=r'^[a-f0-9]{32}$')
    results_per_query: int = Field(default=6, ge=3, le=12)
    source_batch_size: int = Field(default=6, ge=1, le=12)
    mapping_batch_size: int = Field(default=2, ge=1, le=3)


class SearchRoute(StrictModel):
    route: Literal['baseline', 'source', 'challenge']
    domain: str = Field(min_length=2, max_length=120)
    query: str = Field(min_length=5, max_length=250)
    reason: str = Field(min_length=5, max_length=600)
    field_id: int | None = Field(default=None,ge=11,le=36)


class Agenda(StrictModel):
    target_field_id: int = Field(ge=11,le=36)
    target_system_kind: SystemKind
    target_terms: list[str] = Field(min_length=1,max_length=8)
    abstraction: str = Field(min_length=15, max_length=1600)
    competing_explanations: list[str] = Field(min_length=2, max_length=5)
    queries: list[SearchRoute] = Field(min_length=5, max_length=10)
    unknowns: list[str] = Field(min_length=1, max_length=10)
    target_graph: 'TargetGraph | None' = None

    @model_validator(mode='after')
    def three_routes(self):
        routes={q.route for q in self.queries}
        domains={q.field_id for q in self.queries if q.route=='source' and q.field_id is not None}
        if routes!={'baseline','source','challenge'} or len(domains)<3 or self.target_field_id in domains:
            raise ValueError('Need baseline, challenge and three distinct external catalog fields')
        if len({q.query.casefold() for q in self.queries})!=len(self.queries):
            raise ValueError('Duplicate queries do not count as independent search routes')
        return self


class EvidenceClaim(StrictModel):
    source_id: str = Field(min_length=2, max_length=80)
    quote: str = Field(min_length=8, max_length=600)
    claim: str = Field(min_length=8, max_length=800)
    role: Literal['origin', 'baseline', 'challenge']


class Mapping(StrictModel):
    source_entity_id: str = Field(min_length=1, max_length=40)
    target_entity_id: str = Field(min_length=1, max_length=40)
    preserved_relation: str = Field(min_length=5, max_length=650)
    extra_assumption: str = Field(min_length=1, max_length=650)


class Experiment(StrictModel):
    prediction: str = Field(min_length=12, max_length=1600)
    refutation: str = Field(min_length=12, max_length=1600)
    baseline: str = Field(min_length=2, max_length=1000)
    competing_prediction: str = Field(min_length=8, max_length=1200)
    protocol: str = Field(min_length=15, max_length=2200)
    metric: str = Field(min_length=2, max_length=700)
    resources: str = Field(min_length=2, max_length=700)


class Relation(StrictModel):
    source_relation_id: str = Field(min_length=1,max_length=40)
    target_from_id: str = Field(min_length=1,max_length=40)
    target_to_id: str = Field(min_length=1,max_length=40)
    target_direction: Literal['promotes','inhibits','associates','unknown']
    basis: str = Field(min_length=8,max_length=700)


class Entity(StrictModel):
    entity_id: str = Field(min_length=1,max_length=40)
    label: str = Field(min_length=2,max_length=250)
    role_type: RoleType = 'unknown'


class NativeRelation(StrictModel):
    relation_id: str = Field(min_length=1,max_length=40)
    from_entity_id: str = Field(min_length=1,max_length=40)
    to_entity_id: str = Field(min_length=1,max_length=40)
    direction: Literal['promotes','inhibits','associates','unknown']


class TargetGraph(StrictModel):
    entities: list[Entity] = Field(min_length=2,max_length=12)
    relations: list[NativeRelation] = Field(min_length=1,max_length=12)


class NativeMechanism(StrictModel):
    native_id: str = Field(min_length=1,max_length=40)
    source_id: str = Field(min_length=2,max_length=80)
    title: str = Field(min_length=4,max_length=180)
    system_kind: SystemKind
    source_object: str = Field(min_length=3,max_length=160)
    object_quote: str = Field(min_length=8,max_length=600)
    original_problem: str = Field(min_length=12,max_length=1200)
    mechanism: str = Field(min_length=20,max_length=1800)
    mechanism_quote: str = Field(min_length=8,max_length=600)
    entities: list[Entity] = Field(min_length=2,max_length=12)
    relations: list[NativeRelation] = Field(min_length=1,max_length=12)
    conditions: list[str] = Field(min_length=1,max_length=6)
    failures: list[str] = Field(min_length=1,max_length=6)


class NativeSet(StrictModel):
    mechanisms: list[NativeMechanism] = Field(max_length=4)
    gaps: list[str] = Field(default_factory=list,max_length=10)


class UnmappedEntity(StrictModel):
    source_entity_id: str = Field(min_length=1,max_length=40)
    reason: str = Field(min_length=5,max_length=600)


class UnmappedRelation(StrictModel):
    source_relation_id: str = Field(min_length=1,max_length=40)
    reason: str = Field(min_length=5,max_length=600)


class ProposalNarrative(StrictModel):
    native_id: str = Field(min_length=1,max_length=40)
    draft_id: str = Field(min_length=1, max_length=30)
    title: str = Field(min_length=5, max_length=180)
    source_domain: str = Field(min_length=2, max_length=150)
    mechanism: str = Field(min_length=20, max_length=2000)
    evidence: list[EvidenceClaim] = Field(min_length=1, max_length=6)
    unmapped: list[str] = Field(min_length=1, max_length=6)
    conditions: list[str] = Field(min_length=1, max_length=6)
    failures: list[str] = Field(min_length=1, max_length=6)
    hypothesis: str = Field(min_length=15, max_length=1600)
    experiment: Experiment
    prior_work_ids: list[str] = Field(max_length=8)
    overlap: str = Field(min_length=10, max_length=1400)
    proposed_increment: str = Field(min_length=10, max_length=1400)
    prior_art_query: str = Field(min_length=5, max_length=250)
    synonym_query: str | None = Field(default=None,min_length=5,max_length=250)
    prediction_query: str | None = Field(default=None,min_length=5,max_length=250)
    missing_evidence: list[str] = Field(min_length=1, max_length=8)


class TypeBridge(StrictModel):
    transformation: str = Field(pattern=r'\S',max_length=480)
    condition: str = Field(pattern=r'\S',max_length=360)
    falsifier: str = Field(pattern=r'\S',max_length=480)


class EntityChoice(StrictModel):
    target_label: str | None = Field(default=None,min_length=2,max_length=250)
    target_type: RoleType = 'unknown'
    rationale: str = Field(min_length=5,max_length=650)
    assumption: str = Field(default='',max_length=650)
    bridge: TypeBridge | None = None


class RelationChoice(StrictModel):
    target_direction: Direction | None = None
    rationale: str = Field(min_length=5,max_length=700)


class Proposal(ProposalNarrative):
    entity_choices: dict[str,EntityChoice] = Field(max_length=12)
    relation_choices: dict[str,RelationChoice] = Field(max_length=12)


class Synthesis(StrictModel):
    candidates: list[Proposal] = Field(max_length=3)
    zero_candidate_reason: str = Field(default='', max_length=1400)

    @model_validator(mode='after')
    def unambiguous(self):
        ids=[c.draft_id for c in self.candidates]
        if len(ids)!=len(set(ids)):raise ValueError('Duplicate draft references')
        if not ids and len(self.zero_candidate_reason)<8:raise ValueError('Zero candidates require a reason')
        return self


OutcomeDirection = Literal['higher','lower','unchanged']
IncrementType = Literal['explanation','prediction','robustness','cost','replication','counterexample','undetermined']


class StudyAnchor(StrictModel):
    source_id: str = Field(min_length=1,max_length=80)
    locator: str = Field(min_length=1,max_length=240)
    quote: str = Field(min_length=8,max_length=620)


class PriorWorkComparison(StrictModel):
    anchor: StudyAnchor
    relation: Literal['same_method','related','distinct','unclear']
    same_task: Literal['yes','no','unknown']
    method: str = Field(min_length=4,max_length=600)
    difference: str = Field(min_length=4,max_length=600)
    increment: IncrementType = 'undetermined'
    method_graph: TargetGraph | None = None


class DiscriminatingPrediction(StrictModel):
    target_id: str = Field(min_length=1,max_length=40)
    observable: str = Field(min_length=1,max_length=250)
    measurement: str = Field(min_length=5,max_length=600)
    intervention: str = Field(min_length=5,max_length=600)
    control: str = Field(min_length=5,max_length=600)
    expected: OutcomeDirection
    competing: OutcomeDirection
    falsifier: OutcomeDirection
    rationale: str = Field(min_length=5,max_length=600)
    anchor: StudyAnchor


class Challenge(StrictModel):
    draft_id: str
    objection: str = Field(min_length=10, max_length=1600)
    alternative: str = Field(min_length=10, max_length=1400)
    discriminating_test: str = Field(min_length=10, max_length=1600)
    source_ids: list[str] = Field(max_length=8)
    overlap_assessment: str = Field(min_length=10, max_length=1400)
    evidence_assessment: Literal['needs_more_evidence','sufficient_for_comparison'] = 'needs_more_evidence'
    evidence_gaps: list[str] = Field(default_factory=list,max_length=8)
    prior_comparisons: list[PriorWorkComparison] = Field(default_factory=list,max_length=6)
    predictions: list[DiscriminatingPrediction] = Field(default_factory=list,max_length=3)


class Challenges(StrictModel):
    candidates: list[Challenge] = Field(max_length=3)


class ExpansionPlan(StrictModel):
    queries: list[SearchRoute] = Field(max_length=4)
    reason: str = Field(min_length=8,max_length=1000)


class SaveDiscovery(StrictModel):
    title: str = Field(min_length=2, max_length=200)
    note: str = Field(default='', max_length=8000)
    candidate_id: str | None = Field(default=None, min_length=1, max_length=128)
