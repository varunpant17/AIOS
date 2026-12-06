import logging
from threading import Lock

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from fastapi.concurrency import run_in_threadpool

from app.core.database import get_session_factory
from app.core.security import get_current_user
from app.models.user import User
from app.repositories.research_session_repository import SqlResearchStore
from app.research import (
    InvalidResearchRequestError,
    ResearchReport,
    ResearchService,
    ResearchSession,
    ResearchSessionNotFoundError,
    ResearchSessionSummary,
    Source,
    build_brief,
    build_research_service,
)
from app.research.extraction import (
    MAX_UPLOAD_BYTES,
    DocumentExtractionError,
    UnsupportedDocumentError,
    extract_document,
)
from app.research.service import InputDocument
from app.schemas.research import (
    ExtractedDocumentResponse,
    ResearchRequest,
    ResearchStatusResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/research",
    tags=["Research"],
)

# Process-wide application service. Sessions are stored in PostgreSQL so they
# survive page refreshes and server restarts; the pipeline itself still runs in
# an in-process thread pool (see ROADMAP M-P3). Built lazily so importing the
# router has no side effects, and disposed by the application lifespan.
_service: ResearchService | None = None
_service_lock = Lock()


def get_research_service() -> ResearchService:
    global _service
    if _service is None:
        with _service_lock:
            if _service is None:
                service = build_research_service(
                    store=SqlResearchStore(get_session_factory())
                )
                # Anything still "running" in the database belonged to a
                # previous process and can never finish now.
                interrupted = service.recover_interrupted()
                if interrupted:
                    logger.info("Marked %d interrupted research session(s) as failed.",
                                interrupted)
                _service = service
    return _service


def shutdown_research_service() -> None:
    """Dispose the research service; called from the application lifespan."""
    global _service
    with _service_lock:
        if _service is not None:
            _service.shutdown()
            _service = None


def _owned_session(
    service: ResearchService, session_id: str, user: User
) -> ResearchSession:
    """Load a session the user may see; other users' sessions look missing."""
    try:
        session = service.get(session_id)
    except ResearchSessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Research session not found.") from exc
    if session.owner_id != user.id and not user.is_admin:
        raise HTTPException(status_code=404, detail="Research session not found.")
    return session


@router.get("", response_model=list[ResearchSessionSummary])
def list_research(
    current_user: User = Depends(get_current_user),
    service: ResearchService = Depends(get_research_service),
) -> list[ResearchSessionSummary]:
    """List the current user's research sessions, newest first."""
    return service.list_summaries(current_user.id)


@router.post("", response_model=ResearchSession)
def create_research(
    request: ResearchRequest,
    current_user: User = Depends(get_current_user),
    service: ResearchService = Depends(get_research_service),
) -> ResearchSession:
    try:
        brief = build_brief(
            request.query,
            mode=request.mode,
            output_format=request.output_format,
            goals=request.goals,
            constraints=request.constraints,
            domain=request.domain,
            time_range=request.time_range,
            max_sources=request.max_sources,
            citation_required=request.citation_required,
        )
    except InvalidResearchRequestError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    documents = [
        InputDocument(title=doc.title, content=doc.content, url=doc.url)
        for doc in request.documents
    ]
    return service.submit(
        brief, documents=documents, wait=request.wait, owner_id=current_user.id
    )


@router.post("/extract", response_model=ExtractedDocumentResponse)
async def extract_research_document(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
) -> ExtractedDocumentResponse:
    """Extract text from an uploaded PDF, Word, text, Markdown, CSV, JSON or HTML file."""
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.",
        )
    try:
        # Parsing is CPU-bound; keep it off the event loop.
        result = await run_in_threadpool(extract_document, file.filename or "", data)
    except UnsupportedDocumentError as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    except DocumentExtractionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return ExtractedDocumentResponse(
        title=result.title,
        content=result.content,
        file_type=result.file_type,
        pages=result.pages,
        truncated=result.truncated,
        characters=len(result.content),
    )


@router.get("/{session_id}", response_model=ResearchSession)
def get_research(
    session_id: str,
    current_user: User = Depends(get_current_user),
    service: ResearchService = Depends(get_research_service),
) -> ResearchSession:
    return _owned_session(service, session_id, current_user)


@router.delete("/{session_id}", status_code=204)
def delete_research(
    session_id: str,
    current_user: User = Depends(get_current_user),
    service: ResearchService = Depends(get_research_service),
) -> Response:
    _owned_session(service, session_id, current_user)
    try:
        service.delete(session_id)
    except ResearchSessionNotFoundError:
        pass  # already gone
    return Response(status_code=204)


@router.get("/{session_id}/status", response_model=ResearchStatusResponse)
def get_research_status(
    session_id: str,
    current_user: User = Depends(get_current_user),
    service: ResearchService = Depends(get_research_service),
) -> ResearchStatusResponse:
    session = _owned_session(service, session_id, current_user)
    return ResearchStatusResponse(
        session_id=session.session_id,
        status=session.status,
        error=session.error,
        progress=session.progress,
    )


@router.get("/{session_id}/sources", response_model=list[Source])
def get_research_sources(
    session_id: str,
    current_user: User = Depends(get_current_user),
    service: ResearchService = Depends(get_research_service),
) -> list[Source]:
    return _owned_session(service, session_id, current_user).sources


@router.get("/{session_id}/report", response_model=ResearchReport)
def get_research_report(
    session_id: str,
    current_user: User = Depends(get_current_user),
    service: ResearchService = Depends(get_research_service),
) -> ResearchReport:
    session = _owned_session(service, session_id, current_user)
    if session.report is None:
        raise HTTPException(
            status_code=409,
            detail=f"Report is not ready; session status is '{session.status.value}'.",
        )
    return session.report


@router.post("/{session_id}/cancel", response_model=ResearchSession)
def cancel_research(
    session_id: str,
    current_user: User = Depends(get_current_user),
    service: ResearchService = Depends(get_research_service),
) -> ResearchSession:
    _owned_session(service, session_id, current_user)
    try:
        return service.cancel(session_id)
    except ResearchSessionNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Research session not found.") from exc
