"""Application operations shared by HTTP routes; each call owns its DB connection."""

from pathlib import Path

from .api_models import (
    DraftUpdate, FrameConfirmation, SavedEvaluation, SourceData,
    TopicCreate, TopicImport, record_data,
)
from .contracts import ResearchCase
from .evaluation import evaluate_case
from .storage import ResearchStore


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
