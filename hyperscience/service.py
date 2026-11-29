"""Application operations shared by HTTP routes; each call owns its DB connection."""

from pathlib import Path

from .api_models import (
    DraftUpdate, FrameConfirmation, MechanismComparison, MechanismCreate,
    MechanismReview, MechanismRevision, SavedEvaluation, SourceData,
    TopicCreate, TopicImport, record_data,
)
from .contracts import ResearchCase
from .evaluation import evaluate_case
from .storage import ResearchStore
from .discovery_store import DiscoveryStore, advance_run


class ResearchService:
    def __init__(self, database: Path):
        self.database = database

    def initialize(self):
        with ResearchStore(self.database):
            pass

    def create_topic(self, request: TopicCreate) -> dict:
        with ResearchStore(self.database) as store:
            return store.create_topic(
                request.original_question, record_data(request.frame), title=request.title,
                brief=record_data(request.brief) if request.brief is not None else None,
                sources=[record_data(source) for source in request.sources],
            )

    def import_topic(self, request: TopicImport) -> dict:
        with ResearchStore(self.database) as store:
            return store.create_from_case(ResearchCase.from_dict(record_data(request)))

    def list_topics(self) -> list[dict]:
        with ResearchStore(self.database) as store:
            return store.list_topics()

    def get_topic(self, topic_id: str) -> dict:
        with ResearchStore(self.database) as store:
            return store.get_topic(topic_id)

    def save_draft(self, topic_id: str, request: DraftUpdate) -> dict:
        with ResearchStore(self.database) as store:
            return store.save_draft(topic_id, record_data(request.frame), expected_revision=request.expected_revision)

    def confirm_frame(self, topic_id: str, request: FrameConfirmation) -> dict:
        with ResearchStore(self.database) as store:
            return store.confirm_frame(topic_id, expected_revision=request.expected_revision, confirmed_by=request.confirmed_by)

    def get_frame(self, topic_id: str, version: int) -> dict:
        with ResearchStore(self.database) as store:
            return store.get_frame(topic_id, version)

    def save_source(self, topic_id: str, request: SourceData) -> dict:
        with ResearchStore(self.database) as store:
            return store.save_source(topic_id, record_data(request))

    def get_source(self, topic_id: str, source_id: str, version: int) -> dict:
        with ResearchStore(self.database) as store:
            return store.get_source(topic_id, source_id, version)

    def evaluate_saved(self, topic_id: str, version: int, request: SavedEvaluation) -> dict:
        saved = self.get_frame(topic_id, version)
        # Use this immutable frame and its pinned source versions. The client
        # supplies only the mechanism and mapping proposal, never replacements
        # for the historical question, frame, source content or authorization.
        case = ResearchCase.from_dict({
            "case_id": request.case_id,
            "input": {"brief": saved["brief"], "frame": saved["frame"],
                      "sources": [{**entry["source"], "version": entry["version"]} for entry in saved["sources"]],
                      "native": request.native, "draft": request.draft},
        })
        return {
            "frame_reference": {"topic_id": topic_id, "frame_id": saved["frame_id"], "version": version},
            "source_references": [{key: source[key] for key in ("source_id", "external_id", "version")} for source in saved["sources"]],
            "evaluation": evaluate_case(case),
        }

    def get_extraction_context(self, topic_id: str, source_id: str, version: int) -> dict:
        with ResearchStore(self.database) as store:
            return store.get_extraction_context(topic_id, source_id, version)

    def create_mechanism(self, topic_id: str, request: MechanismCreate) -> dict:
        with ResearchStore(self.database) as store:
            return store.create_mechanism(topic_id, request.source_id, request.source_version,
                                          record_data(request.annotation), actor=request.actor)

    def list_mechanisms(self, topic_id: str) -> list[dict]:
        with ResearchStore(self.database) as store:
            return store.list_mechanisms(topic_id)

    def get_mechanism(self, topic_id: str, native_id: str, version: int | None = None) -> dict:
        with ResearchStore(self.database) as store:
            return store.get_mechanism(topic_id, native_id, version)

    def revise_mechanism(self, topic_id: str, native_id: str, request: MechanismRevision) -> dict:
        with ResearchStore(self.database) as store:
            return store.revise_mechanism(topic_id, native_id, request.source_version, record_data(request.annotation),
                                          expected_version=request.expected_version, actor=request.actor, note=request.note)

    def review_mechanism(self, topic_id: str, native_id: str, request: MechanismReview) -> dict:
        with ResearchStore(self.database) as store:
            return store.review_mechanism(topic_id, native_id, expected_version=request.expected_version,
                                          action=request.action, actor=request.actor, note=request.note)

    def compare_mechanisms(self, topic_id: str, request: MechanismComparison) -> dict:
        with ResearchStore(self.database) as store:
            return store.compare_mechanisms(topic_id, request.left.native_id, request.left.version,
                                           request.right.native_id, request.right.version)

    def screen_mechanisms(self, topic_id: str, frame_version: int) -> dict:
        with ResearchStore(self.database) as store:
            return store.screen_mechanisms(topic_id, frame_version)

    def create_discovery(self, topic_id, request):
        with DiscoveryStore(self.database) as store:
            return store.create_run(topic_id, record_data(request))

    def list_discovery(self, topic_id):
        with DiscoveryStore(self.database) as store:
            return store.list_runs(topic_id)

    def get_discovery(self, topic_id, run_id, revision=None):
        with DiscoveryStore(self.database) as store:
            return store.get_run(topic_id, run_id, revision)

    def advance_discovery(self, topic_id, run_id, request):
        return advance_run(self.database, topic_id, run_id, request.expected_revision)

    def stop_discovery(self, topic_id, run_id, request):
        with DiscoveryStore(self.database) as store:
            return store.stop_run(topic_id, run_id, expected_revision=request.expected_revision,
                                  actor=request.actor, note=request.note, action=request.action)
