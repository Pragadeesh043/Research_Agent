"""Local HTTP interface for the research chat workflow."""
import logging
import re
from typing import Annotated

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse

from models.ollama_models import planner_model, writing_model
from services import workflow as service
from services.chat_state import reset_context
from tools import research_db as db
from tools.document_loader import MAX_DOCUMENT_BYTES
from tools.research_mcp import ResearchMCPError, fetch_saved_report


from .schemas import (
    ApprovalDecision, ChatCreated, ChatDetail, ChatSummary, DocumentList, ModelConfiguration,
    Report, ReportCreated, TranscriptTurn, TurnRequest, TurnResponse,
)


app = FastAPI(title='Research Agents API', version='1.0.0')


@app.exception_handler(Exception)
async def unexpected_failure(_: Request, exc: Exception) -> JSONResponse:
    logging.getLogger(__name__).error('API request failed', exc_info=exc)
    return JSONResponse({'detail': 'The backend could not complete the request.'}, status_code=500)


@app.exception_handler(service.UnknownDocument)
@app.exception_handler(service.UnknownChat)
@app.exception_handler(service.UnknownReport)
async def not_found(_: Request, exc: LookupError) -> JSONResponse:
    return JSONResponse({'detail': str(exc)}, status_code=404)


@app.exception_handler(service.ChatConflict)
async def conflict(_: Request, exc: service.ChatConflict) -> JSONResponse:
    return JSONResponse({'detail': str(exc)}, status_code=409)


@app.exception_handler(ResearchMCPError)
async def storage_unavailable(_: Request, exc: ResearchMCPError) -> JSONResponse:
    return JSONResponse({'detail': 'Research storage is unavailable.'}, status_code=503)


def public_activity(trace: list[str]) -> list[str]:
    activity = []
    for event in trace:
        first_line = event.split('\n', 1)[0]
        if ' · ' in first_line:
            node, timing, *details = first_line.split(' · ')
            safe_details = [detail for detail in details if re.fullmatch(
                r'approved|revision requested|Approval expired|\d+ source records|'
                r'\d+/\d+ research objectives drafted', detail)]
            activity.append(' · '.join([node, timing, *safe_details]))
        elif first_line.startswith(('Paused for tool approval', 'Tool decision: ', 'Read saved report')):
            activity.append(first_line)
    return activity


def turn_response(result: service.TurnResult) -> TurnResponse:
    return TurnResponse(status='approval_required' if result.approval else 'completed',
                        answer=result.answer, approval=result.approval,
                        activity=public_activity(result.activity))


@app.post('/v1/chats', status_code=201)
def create_chat() -> ChatCreated:
    return ChatCreated(chat_id=db.new_thread(make_active=False))


@app.get('/v1/chats')
def list_chats() -> list[ChatSummary]:
    return [ChatSummary(**chat) for chat in db.list_chats()]


@app.get('/v1/models')
def get_models() -> ModelConfiguration:
    return ModelConfiguration(planner=planner_model.primary.model, writer=writing_model.primary.model,
                              fallback=writing_model.fallback.model if writing_model.fallback else None)


@app.post('/v1/chats/{chat_id}/context/reset', status_code=204)
def clear_context(chat_id: str) -> None:
    with service.chat_lock(chat_id):
        reset_context(chat_id)


@app.post('/v1/chats/{chat_id}/reports/open', status_code=204)
def open_report(chat_id: str, request: ReportCreated) -> None:
    service.display_saved_report(chat_id, request.report_id)


@app.get('/v1/chats/{chat_id}')
def get_chat(chat_id: str) -> ChatDetail:
    service.require_chat(chat_id)
    current = service.snapshot(chat_id)
    approval = service.pending_approval(current)
    trace = db.pending_trace(chat_id, approval['interrupt_id']) if approval else []
    transcript = [TranscriptTurn(**entry, activity=public_activity(entry.get('trace', [])))
                  for entry in db.conversation_history(chat_id, None)]
    return ChatDetail(chat_id=chat_id, documents=list(db.chat_documents(chat_id)),
                      transcript=transcript, approval=approval,
                      pending_query=current.values.get('query') if approval else None,
                      activity=public_activity(trace), model_usage=current.values.get('model_usage', []))


@app.post('/v1/chats/{chat_id}/documents', status_code=201)
def add_document(chat_id: str, file: Annotated[UploadFile, File()]) -> DocumentList:
    service.require_chat(chat_id)
    data = file.file.read(MAX_DOCUMENT_BYTES + 1)
    if len(data) > MAX_DOCUMENT_BYTES:
        raise HTTPException(413, 'Document exceeds 10 MB.')
    try:
        service.edit_document(chat_id, file.filename or '', data)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return DocumentList(documents=list(db.chat_documents(chat_id)))


@app.delete('/v1/chats/{chat_id}/documents/{name}')
def delete_document(chat_id: str, name: str) -> DocumentList:
    try:
        service.edit_document(chat_id, name, None)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return DocumentList(documents=list(db.chat_documents(chat_id)))


@app.post('/v1/chats/{chat_id}/turns')
def start_turn(chat_id: str, request: TurnRequest) -> TurnResponse:
    if any(len(content) > MAX_DOCUMENT_BYTES for content in request.additions.values()):
        raise HTTPException(413, 'Document exceeds 10 MB.')
    try:
        result = service.advance_chat(chat_id, request.query, additions=request.additions,
                                      removals=request.removals, verbose=request.verbose)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return turn_response(result)


@app.post('/v1/chats/{chat_id}/approvals/{interrupt_id}')
def resume_turn(chat_id: str, interrupt_id: str, request: ApprovalDecision) -> TurnResponse:
    try:
        result = service.advance_chat(chat_id, interrupt_id=interrupt_id,
                                      decision=request.model_dump(exclude_none=True, exclude={'verbose'}),
                                      verbose=request.verbose)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return turn_response(result)


@app.post('/v1/chats/{chat_id}/reports', status_code=201)
def save_report(chat_id: str) -> ReportCreated:
    try:
        return ReportCreated(report_id=service.save_report(chat_id))
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.get('/v1/chats/{chat_id}/reports/{report_id}')
def get_report(chat_id: str, report_id: str) -> Report:
    service.require_chat(chat_id)
    if len(report_id) > 100:
        raise HTTPException(404, 'Report not found.')
    report = fetch_saved_report(report_id, thread_id=chat_id)
    if report is None:
        raise HTTPException(404, 'Report not found.')
    return Report(report_id=report_id, **report)
