"""Deep reasoning tasks: chapter review, import of existing writing, translation.

Each starts a session at once (202) and runs in the worker; the result arrives in that
session as the assistant's message with proposals.
"""

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import func, select

from app.api.deps import OpenRouterDep, SessionDep, get_or_404
from app.api.images import QueueDep
from app.models import Chapter, ContextDocument, Project, SessionLog
from app.schemas.sessions import SessionSummary
from app.services import deep_tasks
from app.services.model_choice import active_model

router = APIRouter(prefix="/api", tags=["tasks"])


class ImportRequest(BaseModel):
    document_ids: list[int] | None = None  # None: every uploaded document


async def _require_deep_model(session: SessionDep, openrouter: OpenRouterDep) -> None:
    settings = openrouter.settings
    key = settings.openrouter_api_key
    if key is None or not key.get_secret_value():
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "OpenRouter API key is not set (OPENROUTER_API_KEY)",
        )
    if not await active_model(session, settings, "deep_reasoning"):
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "No deep_reasoning model is set (OPENROUTER_MODEL_DEEP_REASONING)",
        )


async def _chapter_task(
    chapter_id: int,
    kind: deep_tasks.TaskKind,
    session: SessionDep,
    openrouter: OpenRouterDep,
    queue: QueueDep,
) -> SessionLog:
    chapter = await get_or_404(session, Chapter, chapter_id)
    await _require_deep_model(session, openrouter)
    earlier = await session.scalar(
        select(func.count()).where(
            Chapter.project_id == chapter.project_id,
            Chapter.position < chapter.position,
            Chapter.is_unsorted.is_(False),
        )
    )
    ordinal = (earlier or 0) + 1
    verb = "Review" if kind == "review" else "Translate to English:"
    log = await deep_tasks.start(
        session, chapter.project_id, kind, f"{verb} chapter {ordinal}, {chapter.title}"
    )
    await session.commit()
    await queue.enqueue("run_deep_task", log.id, kind, chapter_id)
    return log


@router.post(
    "/chapters/{chapter_id}/review",
    response_model=SessionSummary,
    status_code=status.HTTP_202_ACCEPTED,
)
async def review_chapter(
    chapter_id: int, session: SessionDep, openrouter: OpenRouterDep, queue: QueueDep
) -> SessionLog:
    return await _chapter_task(chapter_id, "review", session, openrouter, queue)


@router.post(
    "/chapters/{chapter_id}/translate",
    response_model=SessionSummary,
    status_code=status.HTTP_202_ACCEPTED,
)
async def translate_chapter(
    chapter_id: int, session: SessionDep, openrouter: OpenRouterDep, queue: QueueDep
) -> SessionLog:
    return await _chapter_task(chapter_id, "translate", session, openrouter, queue)


@router.post(
    "/projects/{project_id}/import",
    response_model=SessionSummary,
    status_code=status.HTTP_202_ACCEPTED,
)
async def import_writing(
    project_id: int,
    data: ImportRequest,
    session: SessionDep,
    openrouter: OpenRouterDep,
    queue: QueueDep,
) -> SessionLog:
    await get_or_404(session, Project, project_id)
    await _require_deep_model(session, openrouter)
    query = select(ContextDocument.filename).where(ContextDocument.project_id == project_id)
    if data.document_ids:
        query = query.where(ContextDocument.id.in_(data.document_ids))
    names = list(await session.scalars(query.order_by(ContextDocument.id)))
    if not names:
        raise HTTPException(status.HTTP_409_CONFLICT, "Upload your writing first (Context)")
    log = await deep_tasks.start(session, project_id, "import", f"Import {', '.join(names)}")
    await session.commit()
    await queue.enqueue("run_deep_task", log.id, "import", None, data.document_ids)
    return log
