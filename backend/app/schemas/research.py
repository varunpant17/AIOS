from pydantic import BaseModel, Field

from app.research.types import OutputFormat, ProgressEvent, ResearchMode, ResearchStatus


class DocumentInput(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    content: str = Field(min_length=1)
    url: str | None = None


class ResearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    mode: ResearchMode = ResearchMode.QUICK
    output_format: OutputFormat = OutputFormat.MARKDOWN
    goals: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    domain: str | None = None
    time_range: str | None = None
    max_sources: int = Field(default=10, ge=1, le=100)
    citation_required: bool = True
    documents: list[DocumentInput] = Field(default_factory=list)
    wait: bool = Field(
        default=False,
        description="Run synchronously and return the completed session.",
    )


class ResearchStatusResponse(BaseModel):
    session_id: str
    status: ResearchStatus
    error: str | None = None
    progress: list[ProgressEvent] = Field(default_factory=list)


class ExtractedDocumentResponse(BaseModel):
    title: str
    content: str
    file_type: str
    pages: int | None = None
    truncated: bool = False
    characters: int
