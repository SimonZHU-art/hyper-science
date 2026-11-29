"""Local HTTP interface to research records and offline judgment."""

from contextlib import asynccontextmanager
import json
import logging
import os
from pathlib import Path as FilePath
import sqlite3
from typing import Annotated

from fastapi import Depends, FastAPI, Path, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

from . import __version__
from .api_models import (
    CaseRequest, DraftUpdate, DraftView, ErrorResponse, EvaluationResult, ExtractionContext,
    FrameConfirmation, FrameSnapshot, HealthResponse, MechanismComparison, MechanismComparisonResult,
    MechanismCreate, MechanismRecord, MechanismReview, MechanismRevision, MechanismScreenResult, SavedEvaluation,
    SavedEvaluationResult, SourceData, SourceVersion, TopicCreate,
    TopicImport, TopicSummary, TopicView, record_data,
)
from .contracts import CaseError, ResearchCase
from .evaluation import evaluate_case
from .discovery_models import DiscoveryAdvance, DiscoveryCreate, DiscoveryRunView, DiscoveryStop
from .service import ResearchService
from .storage import Conflict, NotFound, StoreError


logger = logging.getLogger(__name__)
VersionPath = Annotated[int, Path(ge=1)]


def get_service(request: Request) -> ResearchService:
    # No connection is shared between the dependency worker and route worker.
    return ResearchService(request.app.state.database)


Service = Annotated[ResearchService, Depends(get_service)]


def error_response(status: int, code: str, message: str, *, details=None, headers=None):
    return JSONResponse(status_code=status, headers=headers,
                        content={"error": {"code": code, "message": message, "details": details or []}})


def create_app(database: FilePath | str | None = None, *, frontend: FilePath | str | None = None) -> FastAPI:
    database = FilePath(database if database is not None else os.environ.get("HYPERSCIENCE_DB", "data/hyperscience.sqlite3"))

    @asynccontextmanager
    async def lifespan(app):
        ResearchService(app.state.database).initialize()
        yield

    app = FastAPI(
        title="Hyper Science local API", version=__version__, lifespan=lifespan,
        docs_url=None, redoc_url=None, openapi_url="/api/openapi.json",
        responses={code: {"model": ErrorResponse} for code in (404, 409, 422, 500, 503)},
    )
    app.state.database = database

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, error):
        details = [{"location": list(item["loc"]), "message": item["msg"], "type": item["type"]}
                   for item in error.errors()]
        return error_response(422, "validation_error", "The request has invalid or unexpected fields.", details=details)

    @app.exception_handler(CaseError)
    async def invalid_case(request, error):
        return error_response(422, "invalid_input", str(error))

    @app.exception_handler(NotFound)
    async def not_found(request, error):
        return error_response(404, "not_found", str(error))

    @app.exception_handler(Conflict)
    async def conflict(request, error):
        return error_response(409, "conflict", str(error))

    @app.exception_handler(sqlite3.IntegrityError)
    async def integrity_error(request, error):
        return error_response(409, "integrity_conflict", "The change conflicts with a saved record; reload and review it.")

    @app.exception_handler(sqlite3.Error)
    @app.exception_handler(StoreError)
    @app.exception_handler(OSError)
    async def storage_error(request, error):
        logger.error("Research storage operation failed: %s", type(error).__name__)
        return error_response(503, "storage_unavailable", "Research storage is unavailable; retry after checking the local service.",
                              headers={"Retry-After": "1"})

    @app.exception_handler(HTTPException)
    async def http_error(request, error):
        code = "not_found" if error.status_code == 404 else "http_error"
        return error_response(error.status_code, code, str(error.detail), headers=error.headers)

    @app.exception_handler(Exception)
    async def unexpected_error(request, error):
        logger.error("Unexpected research service failure: %s", type(error).__name__)
        return error_response(500, "internal_error", "The service could not complete this request.")

    @app.get("/api/health", response_model=HealthResponse)
    def health():
        return {"status": "ok", "version": __version__, "mode": "offline"}

    @app.get("/api/examples/baseline")
    def baseline_example():
        # Deliver the unchanged synthetic input, never an expected result.
        # The evaluator does not call this route or branch on its case ID.
        path = FilePath(__file__).resolve().parents[1] / "fixtures" / "01-baseline.json"
        return json.loads(path.read_text(encoding="utf-8"))

    @app.get("/api/topics", response_model=list[TopicSummary])
    def list_topics(service: Service):
        return service.list_topics()

    @app.post("/api/topics", status_code=201, response_model=TopicView)
    def create_topic(body: TopicCreate, service: Service):
        return service.create_topic(body)

    @app.post("/api/topics/import", status_code=201, response_model=TopicView)
    def import_topic(body: TopicImport, service: Service):
        return service.import_topic(body)

    @app.get("/api/topics/{topic_id}", response_model=TopicView)
    def get_topic(topic_id: str, service: Service):
        return service.get_topic(topic_id)

    @app.put("/api/topics/{topic_id}/draft", response_model=DraftView)
    def save_draft(topic_id: str, body: DraftUpdate, service: Service):
        return service.save_draft(topic_id, body)

    @app.post("/api/topics/{topic_id}/frames", response_model=FrameSnapshot)
    def confirm_frame(topic_id: str, body: FrameConfirmation, service: Service):
        return service.confirm_frame(topic_id, body)

    @app.get("/api/topics/{topic_id}/frames/{version}", response_model=FrameSnapshot)
    def get_frame(topic_id: str, version: VersionPath, service: Service):
        return service.get_frame(topic_id, version)

    @app.post("/api/topics/{topic_id}/sources", response_model=SourceVersion)
    def save_source(topic_id: str, body: SourceData, service: Service):
        return service.save_source(topic_id, body)

    @app.get("/api/topics/{topic_id}/sources/{source_id}/versions/{version}", response_model=SourceVersion)
    def get_source(topic_id: str, source_id: str, version: VersionPath, service: Service):
        return service.get_source(topic_id, source_id, version)

    @app.post("/api/evaluations/offline", response_model=EvaluationResult)
    def evaluate_offline(body: CaseRequest):
        return evaluate_case(ResearchCase.from_dict(record_data(body)))

    @app.get("/api/topics/{topic_id}/sources/{source_id}/versions/{version}/extraction-context", response_model=ExtractionContext)
    def extraction_context(topic_id: str, source_id: str, version: VersionPath, service: Service):
        return service.get_extraction_context(topic_id, source_id, version)

    @app.post("/api/topics/{topic_id}/mechanisms", status_code=201, response_model=MechanismRecord)
    def create_mechanism(topic_id: str, body: MechanismCreate, service: Service):
        return service.create_mechanism(topic_id, body)

    @app.get("/api/topics/{topic_id}/mechanisms", response_model=list[MechanismRecord])
    def list_mechanisms(topic_id: str, service: Service):
        return service.list_mechanisms(topic_id)

    @app.post("/api/topics/{topic_id}/mechanisms/compare", response_model=MechanismComparisonResult)
    def compare_mechanisms(topic_id: str, body: MechanismComparison, service: Service):
        return service.compare_mechanisms(topic_id, body)

    @app.get("/api/topics/{topic_id}/mechanisms/{native_id}", response_model=MechanismRecord)
    def get_mechanism(topic_id: str, native_id: str, service: Service):
        return service.get_mechanism(topic_id, native_id)

    @app.get("/api/topics/{topic_id}/mechanisms/{native_id}/versions/{version}", response_model=MechanismRecord)
    def get_mechanism_version(topic_id: str, native_id: str, version: VersionPath, service: Service):
        return service.get_mechanism(topic_id, native_id, version)

    @app.put("/api/topics/{topic_id}/mechanisms/{native_id}", response_model=MechanismRecord)
    def revise_mechanism(topic_id: str, native_id: str, body: MechanismRevision, service: Service):
        return service.revise_mechanism(topic_id, native_id, body)

    @app.post("/api/topics/{topic_id}/mechanisms/{native_id}/reviews", response_model=MechanismRecord)
    def review_mechanism(topic_id: str, native_id: str, body: MechanismReview, service: Service):
        return service.review_mechanism(topic_id, native_id, body)

    @app.get("/api/topics/{topic_id}/frames/{version}/mechanisms", response_model=MechanismScreenResult)
    def screen_mechanisms(topic_id: str, version: VersionPath, service: Service):
        return service.screen_mechanisms(topic_id, version)

    @app.post("/api/topics/{topic_id}/frames/{version}/evaluate", response_model=SavedEvaluationResult)
    def evaluate_saved(topic_id: str, version: VersionPath, body: SavedEvaluation, service: Service):
        return service.evaluate_saved(topic_id, version, body)

    @app.post("/api/topics/{topic_id}/discovery", status_code=201, response_model=DiscoveryRunView)
    def create_discovery(topic_id: str, body: DiscoveryCreate, service: Service):
        return service.create_discovery(topic_id, body)

    @app.get("/api/topics/{topic_id}/discovery", response_model=list[DiscoveryRunView])
    def list_discovery(topic_id: str, service: Service):
        return service.list_discovery(topic_id)

    @app.get("/api/topics/{topic_id}/discovery/{run_id}", response_model=DiscoveryRunView)
    def get_discovery(topic_id: str, run_id: str, service: Service):
        return service.get_discovery(topic_id, run_id)

    @app.get("/api/topics/{topic_id}/discovery/{run_id}/revisions/{revision}", response_model=DiscoveryRunView)
    def get_discovery_revision(topic_id: str, run_id: str, revision: VersionPath, service: Service):
        return service.get_discovery(topic_id, run_id, revision)

    @app.post("/api/topics/{topic_id}/discovery/{run_id}/advance", response_model=DiscoveryRunView)
    def advance_discovery(topic_id: str, run_id: str, body: DiscoveryAdvance, service: Service):
        return service.advance_discovery(topic_id, run_id, body)

    @app.post("/api/topics/{topic_id}/discovery/{run_id}/stop", response_model=DiscoveryRunView)
    def stop_discovery(topic_id: str, run_id: str, body: DiscoveryStop, service: Service):
        return service.stop_discovery(topic_id, run_id, body)

    web_root = FilePath(frontend) if frontend is not None else FilePath(__file__).resolve().parents[1] / "frontend" / "dist"
    if (web_root / "index.html").is_file():
        app.mount("/", StaticFiles(directory=web_root, html=True), name="workbench")
    return app


app = create_app()
