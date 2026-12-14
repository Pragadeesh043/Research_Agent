"""HTTP request and response models for the research API."""
from typing import Annotated, Literal

from pydantic import Base64Bytes, BaseModel, Field, StringConstraints


class ChatCreated(BaseModel):
    chat_id: str


class ChatSummary(BaseModel):
    id: str
    title: str


class ModelUsage(BaseModel):
    agent: str
    model: str
    capacity: int | None = None
    input: int | None = None
    output: int | None = None


class DocumentList(BaseModel):
    documents: list[str]


class Approval(BaseModel):
    interrupt_id: str
    name: str
    args: dict
    deadline: float


class TurnRequest(BaseModel):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    additions: dict[str, Base64Bytes] = Field(default_factory=dict, max_length=5)
    removals: list[str] = Field(default_factory=list, max_length=5)
    verbose: bool = False


class ApprovalDecision(BaseModel):
    action: Literal['approve', 'reject', 'edit']
    args: dict | None = None
    feedback: str | None = None
    verbose: bool = False


class TurnResponse(BaseModel):
    status: Literal['completed', 'approval_required']
    answer: str | None
    approval: Approval | None
    activity: list[str]


class TranscriptTurn(BaseModel):
    query: str
    answer: str
    created_at: str
    activity: list[str]


class ChatDetail(ChatCreated, DocumentList):
    transcript: list[TranscriptTurn]
    pending_query: str | None
    approval: Approval | None
    activity: list[str]
    model_usage: list[ModelUsage]


class ReportCreated(BaseModel):
    report_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class Report(ReportCreated):
    topic: str
    report: str
    sources: list[dict]
    created_at: str


class ModelConfiguration(BaseModel):
    planner: str
    writer: str
    fallback: str | None
