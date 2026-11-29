"""HTTP contracts for explicit, bounded discovery batches."""

from typing import Annotated, Any, Literal
from pydantic import Field

from .api_models import Command, Revision, SourceData, Text


class DiscoveryConsent(Command):
    allow_external: bool
    reading_scopes: list[Literal["metadata_only", "abstract_only"]] = Field(min_length=1, max_length=2)
    fields: list[Text] = Field(min_length=1, max_length=40)


class DiscoveryBudget(Command):
    mechanisms: Annotated[int, Field(strict=True, ge=0, le=20)] = 20
    deep_evaluations: Annotated[int, Field(strict=True, ge=0, le=8)] = 8
    priority_comparisons: Annotated[int, Field(strict=True, ge=0, le=3)] = 3
    query_groups: Annotated[int, Field(strict=True, ge=0, le=40)] = 40
    sources: Annotated[int, Field(strict=True, ge=0, le=120)] = 120
    model_calls: Annotated[int, Field(strict=True, ge=0, le=28)] = 28


class DiscoveryQuery(Command):
    text: Text = Field(max_length=500)
    field: Text
    purpose: Literal["baseline", "transfer", "counterevidence"]


class DiscoveryCatalog(Command):
    version: Text
    sources: list[SourceData] = Field(max_length=120)


class ProviderObservation(Command):
    provider: Text
    operation: Literal["catalog", "search"]
    http_status: Annotated[int, Field(strict=True, ge=100, le=599)]
    retry_after_seconds: Annotated[int, Field(strict=True, ge=0, le=86400)] = 0
    source_ids: list[Text] = Field(default_factory=list, max_length=120)


class DiscoveryReplay(Command):
    primary: ProviderObservation
    fallback: ProviderObservation | None = None


class DiscoveryCreate(Command):
    frame_version: Revision
    actor: Text
    consent: DiscoveryConsent
    budget: DiscoveryBudget = Field(default_factory=DiscoveryBudget)
    queries: list[DiscoveryQuery] = Field(min_length=1, max_length=40)
    catalog: DiscoveryCatalog | None = None
    replay: DiscoveryReplay | None = None


class DiscoveryAdvance(Command):
    expected_revision: Revision


class DiscoveryStop(DiscoveryAdvance):
    action: Literal["cancel", "fail"] = "cancel"
    actor: Text
    note: Text


class DiscoveryRunView(Command):
    run_id: str
    topic_id: str
    created_at: str
    request_sha256: str
    request: dict[str, Any]
    revision: Revision
    action: str
    updated_at: str
    state: dict[str, Any]
    batches: list[dict[str, Any]]
    ranked: Literal[False]
    auto_execute: Literal[False]
