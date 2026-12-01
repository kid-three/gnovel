"""Context upload: background notes and drafts the AI can read later."""

import asyncio
from pathlib import PurePath

from fastapi import APIRouter, HTTPException, UploadFile, status
from sqlalchemy import select

from app.api.deps import SessionDep, get_or_404
from app.models import ContextDocument, Project
from app.schemas.context import ContextDocumentRead, ContextDocumentSummary
from app.services.documents import CONTENT_TYPES, UnreadableDocument, extract_text

router = APIRouter(prefix="/api", tags=["context"])

MAX_CONTEXT_BYTES = 10_000_000
ALLOWED_EXTENSIONS = CONTENT_TYPES


@router.get("/projects/{project_id}/context", response_model=list[ContextDocumentSummary])
async def list_context(project_id: int, session: SessionDep) -> list[ContextDocument]:
    await get_or_404(session, Project, project_id)
    result = await session.scalars(
        select(ContextDocument)
        .where(ContextDocument.project_id == project_id)
        .order_by(ContextDocument.created_at, ContextDocument.id)
    )
    return list(result)


@router.post(
    "/projects/{project_id}/context",
    response_model=ContextDocumentSummary,
    status_code=status.HTTP_201_CREATED,
)
async def upload_context(project_id: int, file: UploadFile, session: SessionDep) -> ContextDocument:
    await get_or_404(session, Project, project_id)

    filename = PurePath(file.filename or "").name
    extension = PurePath(filename).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            f"Only {', '.join(sorted(ALLOWED_EXTENSIONS))} files are supported",
        )

    raw = await file.read(MAX_CONTEXT_BYTES + 1)
    if len(raw) > MAX_CONTEXT_BYTES:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            f"File is larger than {MAX_CONTEXT_BYTES // 1_000_000} MB",
        )
    try:
        text = await asyncio.to_thread(extract_text, raw, extension)
    except UnreadableDocument as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc

    document = ContextDocument(
        project_id=project_id,
        filename=filename,
        content_type=ALLOWED_EXTENSIONS[extension],
        size_bytes=len(raw),
        text=text.replace("\x00", ""),  # Postgres text cannot hold NUL bytes.
    )
    session.add(document)
    await session.commit()
    await session.refresh(document)
    return document


@router.get("/context/{document_id}", response_model=ContextDocumentRead)
async def get_context(document_id: int, session: SessionDep) -> ContextDocument:
    return await get_or_404(session, ContextDocument, document_id)


@router.delete("/context/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_context(document_id: int, session: SessionDep) -> None:
    await session.delete(await get_or_404(session, ContextDocument, document_id))
    await session.commit()
