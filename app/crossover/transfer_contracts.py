"""Researcher-controlled revisions and scoped review actions."""
from typing import Annotated, Literal

from pydantic import Field

from app.crossover.contracts import EntityChoice, RelationChoice
from app.schemas import StrictModel


class Scale(StrictModel):
    unit: str = Field(default='',max_length=100)
    value: float | None = None


class MappingMethod(StrictModel):
    mode: Literal['qualitative','same_dimension','nondimensional']
    source_unit: str = Field(default='',max_length=100)
    target_unit: str = Field(default='',max_length=100)
    source_scale: Scale | None = None
    target_scale: Scale | None = None
    explanation: str = Field(min_length=5,max_length=1200)


class ComponentRef(StrictModel):
    candidate_id: str = Field(pattern=r'^[a-f0-9]{32}$')
    version: int = Field(ge=1)


class Interface(StrictModel):
    source: str = Field(pattern=r'^[a-f0-9]{32}$')
    target: str = Field(pattern=r'^[a-f0-9]{32}$')
    source_role: str = Field(min_length=1,max_length=40)
    target_role: str = Field(min_length=1,max_length=40)
    relationship: str = Field(min_length=5,max_length=1200)


class Composition(StrictModel):
    components: list[ComponentRef] = Field(min_length=1,max_length=3)
    interfaces: list[Interface] = Field(min_length=1,max_length=12)
    assumptions: list[Annotated[str,Field(min_length=2,max_length=600)]] = Field(min_length=1,max_length=8)
    conflict_notes: str = Field(min_length=5,max_length=2000)


class ReviewAnchor(StrictModel):
    source_id: str = Field(min_length=1,max_length=80)
    locator: str = Field(min_length=1,max_length=240)
    quote: str = Field(min_length=2,max_length=4000)
    scope: Literal['project_material','discovery_source']


class CalibrationPoint(StrictModel):
    source_value: float = Field(strict=True,ge=-1e100,le=1e100)
    target_value: float = Field(strict=True,ge=-1e100,le=1e100)
    source_unit: str = Field(min_length=1,max_length=100)
    target_unit: str = Field(min_length=1,max_length=100)


class AxisCalibration(StrictModel):
    anchors: list[ReviewAnchor] = Field(min_length=2,max_length=2)
    application_range: str = Field(min_length=8,max_length=1200)


class TransferRevision(StrictModel):
    expected_version: int = Field(ge=1)
    reason: str = Field(min_length=2,max_length=2000)
    entity_changes: dict[str,EntityChoice] = Field(default_factory=dict,max_length=12)
    relation_changes: dict[str,RelationChoice] = Field(default_factory=dict,max_length=12)
    methods: dict[str,MappingMethod | None] = Field(default_factory=dict,max_length=12)
    calibrations: dict[str,AxisCalibration | None] = Field(default_factory=dict,max_length=12)
    composition: Composition | None = None
    clear_composition: bool = False


class TransferReview(StrictModel):
    expected_version: int = Field(ge=1)
    kind: Literal['entity','relation','method']
    subject: str = Field(min_length=1,max_length=80)
    verdict: Literal['met','not_met','unknown']
    reason: str = Field(min_length=4,max_length=2000)
    minimum_evidence: str = Field(default='',max_length=2000)
    evidence: ReviewAnchor | None = None
    supersedes: str | None = Field(default=None,pattern=r'^[a-f0-9]{32}$')
    expected_study_sha256: str | None = Field(default=None,pattern=r'^[a-f0-9]{64}$')
