"""Brainstorming sessions: chat with the live_chat model, which may propose story changes."""

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.api.deps import OpenRouterDep, SessionDep, get_or_404
from app.models import Project, Proposal, SessionLog, SessionMessage
from app.schemas.proposals import ProposalRead
from app.schemas.sessions import (
    MessageCreate,
    MessageRead,
    SessionCreate,
    SessionDetail,
    SessionSummary,
    TurnResult,
)
from app.services import brainstorm
from app.services.openrouter import OpenRouterError, OpenRouterNotConfigured

router = APIRouter(prefix="/api", tags=["sessions"])

TITLE_LENGTH = 60


@router.get("/projects/{project_id}/sessions", response_model=list[SessionSummary])
async def list_sessions(project_id: int, session: SessionDep) -> list[SessionLog]:
    await get_or_404(session, Project, project_id)
    result = await session.scalars(
        select(SessionLog)
        .where(SessionLog.project_id == project_id)
        .order_by(SessionLog.started_at.desc(), SessionLog.id.desc())
    )
    return list(result)


@router.post(
    "/projects/{project_id}/sessions",
    response_model=SessionSummary,
    status_code=status.HTTP_201_CREATED,
)
async def create_session(project_id: int, data: SessionCreate, session: SessionDep) -> SessionLog:
    await get_or_404(session, Project, project_id)
    log = SessionLog(project_id=project_id, channel="text", title=data.title.strip())
    session.add(log)
    await session.commit()
    await session.refresh(log)
    return log


@router.get("/sessions/{session_id}", response_model=SessionDetail)
async def get_session_detail(session_id: int, session: SessionDep) -> SessionDetail:
    log = await get_or_404(session, SessionLog, session_id)
    messages = await session.scalars(
        select(SessionMessage)
        .where(SessionMessage.session_log_id == session_id)
        .order_by(SessionMessage.id)
    )
    proposals = await session.scalars(
        select(Proposal).where(Proposal.session_log_id == session_id).order_by(Proposal.id)
    )
    return SessionDetail(
        **SessionSummary.model_validate(log).model_dump(),
        messages=[MessageRead.model_validate(m) for m in messages],
        proposals=[ProposalRead.model_validate(p) for p in proposals],
    )


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_session(session_id: int, session: SessionDep) -> None:
    await session.delete(await get_or_404(session, SessionLog, session_id))
    await session.commit()


@router.post("/sessions/{session_id}/messages", response_model=TurnResult)
async def send_message(
    session_id: int, data: MessageCreate, session: SessionDep, openrouter: OpenRouterDep
) -> TurnResult:
    log = await get_or_404(session, SessionLog, session_id)
    text = data.content.strip()
    if not text:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Message is empty")

    try:
        reply, result = await brainstorm.run_turn(
            session, openrouter, project_id=log.project_id, session_log_id=log.id, user_text=text
        )
    except OpenRouterNotConfigured as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except OpenRouterError as exc:
        # A failed call may still have cost money; keep its UsageRecord if one was made.
        await session.commit()
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc

    user_message = SessionMessage(session_log_id=log.id, role="user", content=text)
    assistant_message = SessionMessage(
        session_log_id=log.id,
        role="assistant",
        content=reply.reply or ("Here is a proposal." if reply.proposals else "…"),
    )
    session.add_all([user_message, assistant_message])
    await session.flush()

    proposals = [
        Proposal(
            project_id=log.project_id,
            session_log_id=log.id,
            message_id=assistant_message.id,
            summary=draft.summary,
            operations=[op.model_dump(exclude_none=True) for op in draft.operations],
        )
        for draft in reply.proposals
    ]
    session.add_all(proposals)
    if not log.title:
        log.title = text if len(text) <= TITLE_LENGTH else text[: TITLE_LENGTH - 1] + "…"
    log.updated_at = datetime.now(UTC)
    await session.commit()
    for obj in (user_message, assistant_message, *proposals):
        await session.refresh(obj)

    return TurnResult(
        user_message=MessageRead.model_validate(user_message),
        assistant_message=MessageRead.model_validate(assistant_message),
        proposals=[ProposalRead.model_validate(p) for p in proposals],
        model=result.model,
        cost_usd=result.usage.cost_usd,
    )
