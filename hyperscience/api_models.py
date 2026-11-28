"""Strict command envelopes with extensible research records."""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints


Text = Annotated[str, StringConstraints(min_length=1, pattern=r"\S")]
Revision = Annotated[int, Field(strict=True, ge=1)]
Condition = Literal["present", "absent", "unknown"]


class Command(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class ResearchRecord(BaseModel):
    # Keep source provenance and future domain annotations; commands above do
    # not silently accept misspelled fields or additional authority.
    model_config = ConfigDict(strict=True, extra="allow", allow_inf_nan=False)


class EntityData(ResearchRecord):
    id: Text
    label: Text
    role_type: Text | None = None


class RelationData(ResearchRecord):
    id: Text
    from_id: Text = Field(alias="from")
    to: Text
    direction: Text | None = None


class ObservableData(ResearchRecord):
    entity_id: Text
    unit: Text | None = None


class FrameData(ResearchRecord):
    target_field: Text
    entities: list[EntityData]
    observables: list[ObservableData]
    relations: list[RelationData] = Field(default_factory=list)
    conditions: dict[str, Condition] = Field(default_factory=dict)
    version: Revision | None = None


class BriefData(ResearchRecord):
    original_question: Text


class SourceData(ResearchRecord):
    id: Text
    title: Text
    field: Text
    reading_scope: Literal["metadata_only", "abstract_only"]
    abstract: str | None = None
    excluded: bool = False


class TopicCreate(Command):
    original_question: Text
    title: str = ""
    frame: FrameData
    brief: BriefData | None = None
    sources: list[SourceData] = Field(default_factory=list)


class CaseRequest(Command):
    case_id: Text
    title: str = ""
    requirements: list[Text] = Field(default_factory=list)
    input: dict[str, Any] = Field(min_length=1)


class TopicImportData(ResearchRecord):
    brief: BriefData
    frame: FrameData
    sources: list[SourceData] = Field(default_factory=list)


class TopicImport(Command):
    case_id: Text
    title: str = ""
    requirements: list[Text] = Field(default_factory=list)
    input: TopicImportData


class DraftUpdate(Command):
    expected_revision: Revision
    frame: FrameData


class FrameConfirmation(Command):
    expected_revision: Revision
    confirmed_by: Text


class SavedEvaluation(Command):
    case_id: Text = "saved-frame-evaluation"
    native: dict[str, Any] = Field(min_length=1)
    draft: dict[str, Any] = Field(min_length=1)


class SourceReference(Command):
    source_id: str
    external_id: str
    version: Revision


class SourceVersion(SourceReference):
    content_sha256: str
    source: dict[str, Any]
    created_at: str


class DraftView(Command):
    revision: Revision
    frame: dict[str, Any]


class ConfirmedVersion(Command):
    version: Revision
    draft_revision: Revision
    confirmed_by: str
    confirmed_at: str


class TopicSummary(Command):
    topic_id: str
    title: str
    original_question: str
    created_at: str


class TopicView(TopicSummary):
    frame_id: str
    brief: dict[str, Any]
    draft: DraftView
    confirmed_versions: list[ConfirmedVersion]
    current_sources: list[SourceReference]


class FrameSnapshot(ConfirmedVersion):
    topic_id: str
    frame_id: str
    original_question: str
    brief: dict[str, Any]
    frame: dict[str, Any]
    sources: list[SourceVersion]


class EvaluationResult(ResearchRecord):
    case_id: str
    status: Literal["needs_evidence", "reference", "rejected_evidence", "invalid_mapping", "blocked"]
    auto_execute: Literal[False]
    notes: list[str] = Field(min_length=1)
    method_status: Literal["unknown"]
    empirical_status: Literal["unknown"]


class FrameReference(Command):
    topic_id: str
    frame_id: str
    version: Revision


class SavedEvaluationResult(Command):
    frame_reference: FrameReference
    source_references: list[SourceReference]
    evaluation: EvaluationResult


class ErrorDetail(Command):
    code: str
    message: str
    details: list[dict[str, Any]] = Field(default_factory=list)


class ErrorResponse(Command):
    error: ErrorDetail


class HealthResponse(Command):
    status: Literal["ok"]
    version: str
    mode: Literal["offline"]


class NativeEntity(Command):
    id: Text
    label: Text
    role_type: Literal["resource", "process", "observable", "context", "unknown"]


class NativeRelation(Command):
    id: Text
    from_id: Text = Field(alias="from")
    to: Text
    direction: Literal["inhibits", "promotes", "associated", "unknown"]
    quote: Text


class NativePrerequisite(Command):
    key: Text
    state: Condition
    quote: Text


class NativeAnnotation(Command):
    original_problem: Text
    locator: Literal["abstract"]
    quote: Text = Field(max_length=12000)
    entities: list[NativeEntity] = Field(min_length=1, max_length=8)
    relations: list[NativeRelation] = Field(min_length=1, max_length=16)
    prerequisites: list[NativePrerequisite] = Field(default_factory=list, max_length=16)


class MechanismCreate(Command):
    source_id: Text
    source_version: Revision
    annotation: NativeAnnotation
    actor: Text


class MechanismRevision(Command):
    source_version: Revision
    expected_version: Revision
    annotation: NativeAnnotation
    actor: Text
    note: Text


class MechanismReview(Command):
    expected_version: Revision
    action: Literal["verify", "retire"]
    actor: Text
    note: Text


class MechanismReference(Command):
    native_id: Text
    version: Revision


class MechanismComparison(Command):
    left: MechanismReference
    right: MechanismReference


class ExtractionContext(Command):
    source_id: str
    external_id: str
    version: Revision
    content_sha256: str
    title: str
    field: str
    reading_scope: Literal["metadata_only", "abstract_only"]
    excluded: bool
    nature: Any = None
    locator: Literal["abstract"] | None
    text: str | None


class MechanismSourceReference(SourceReference):
    content_sha256: str
    title: str
    field: str
    reading_scope: Literal["metadata_only", "abstract_only"]
    nature: Any = None


class MechanismRecord(Command):
    topic_id: str
    native_id: str
    version: Revision
    state: Literal["proposed", "verified", "retired"]
    action: Literal["extract", "revise", "verify", "retire"]
    actor: str
    note: str
    created_at: str
    content_sha256: str
    source_reference: MechanismSourceReference
    native: dict[str, Any]
    signatures: dict[str, Any]
    extraction: dict[str, Any]
    checks: dict[str, Any]


class MechanismComparisonResult(Command):
    left: MechanismReference
    right: MechanismReference
    signature_versions_compatible: bool
    same_structure: bool
    same_declared_scope: bool
    shared_keywords: list[str]
    source_references: list[MechanismSourceReference]
    distinct_source_records: bool
    independent_publications: Literal["not_established"]
    status: Literal["review_required"]
    auto_execute: Literal[False]
    notes: list[str]


class MechanismScreenEntry(Command):
    mechanism: MechanismRecord
    status: Literal["unavailable", "reference", "review_required", "blocked", "needs_evidence"]
    reasons: list[str]
    field_relation: Literal["same_field_reference", "different_field_label"]
    condition_check: dict[str, Any]


class MechanismScreenResult(Command):
    frame_reference: FrameReference
    records: list[MechanismScreenEntry]
    ranked: Literal[False]
    auto_execute: Literal[False]


def record_data(record: BaseModel) -> dict:
    """Preserve supplied values and aliases without adding unrequested defaults."""
    return record.model_dump(mode="json", by_alias=True, exclude_unset=True)
