"""Obsidian: export the story to a vault folder, and import the author's notes from it."""

from fastapi import APIRouter, HTTPException, status

from app.api.deps import OpenRouterDep, SessionDep, SettingsDep, get_or_404
from app.api.images import QueueDep
from app.api.tasks import _require_deep_model
from app.core.config import Settings
from app.models import Project, SessionLog
from app.schemas.obsidian import (
    ObsidianImportRequest,
    ObsidianSettings,
    ObsidianStatus,
    ObsidianSyncResult,
    VaultNoteRead,
)
from app.schemas.sessions import SessionSummary
from app.services import deep_tasks, obsidian

router = APIRouter(prefix="/api/projects/{project_id}/obsidian", tags=["obsidian"])


def _status(project: Project, settings: Settings) -> ObsidianStatus:
    folder = project.obsidian_folder
    prefix = settings.obsidian_vault_prefix.strip("/")
    return ObsidianStatus(
        available=bool(settings.obsidian_vault_dir),
        folder=folder,
        vault_path=(f"{prefix}/{folder}" if prefix else folder) if folder else None,
        synced_at=project.obsidian_synced_at,
    )


@router.get("", response_model=ObsidianStatus)
async def get_status(project_id: int, session: SessionDep, settings: SettingsDep) -> ObsidianStatus:
    return _status(await get_or_404(session, Project, project_id), settings)


@router.put("", response_model=ObsidianStatus)
async def set_folder(
    project_id: int, data: ObsidianSettings, session: SessionDep, settings: SettingsDep
) -> ObsidianStatus:
    """Choose the vault folder (null turns the export off). Notes already written stay."""
    project = await get_or_404(session, Project, project_id)
    if data.folder is None or not data.folder.strip():
        project.obsidian_folder = None
    else:
        folder = obsidian.safe_name(data.folder)
        if not folder:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Folder name is empty")
        project.obsidian_folder = folder
    await session.commit()
    return _status(project, settings)


@router.post("/sync", response_model=ObsidianSyncResult)
async def sync_now(
    project_id: int, session: SessionDep, settings: SettingsDep
) -> ObsidianSyncResult:
    project = await get_or_404(session, Project, project_id)
    try:
        result = await obsidian.sync_project(session, settings, project_id)
    except obsidian.ObsidianError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except OSError as exc:
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR, f"Could not write the notes: {exc.strerror}"
        ) from exc
    await session.refresh(project)
    return ObsidianSyncResult(
        written=result.written, unchanged=result.unchanged, status=_status(project, settings)
    )


IMPORT_CHAR_BUDGET = 200_000  # Notes sent in one import (about 50k tokens).


@router.get("/notes", response_model=list[VaultNoteRead])
async def list_notes(
    project_id: int, session: SessionDep, settings: SettingsDep
) -> list[VaultNoteRead]:
    """Notes that can be imported: My notes in this project's notes, and the author's own."""
    await get_or_404(session, Project, project_id)
    try:
        notes = await obsidian.list_notes(session, settings, project_id)
    except obsidian.ObsidianError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return [
        VaultNoteRead(
            path=n.path,
            kind=n.kind,
            status=n.status,
            imported_at=n.imported_at,
            characters=len(n.text),
            preview=" ".join(n.text.split())[:160],
        )
        for n in notes
    ]


@router.post("/import", response_model=SessionSummary, status_code=status.HTTP_202_ACCEPTED)
async def import_notes(
    project_id: int,
    data: ObsidianImportRequest,
    session: SessionDep,
    settings: SettingsDep,
    openrouter: OpenRouterDep,
    queue: QueueDep,
) -> SessionLog:
    """Send the chosen notes to the deep reasoning model; its proposals arrive in a session."""
    await get_or_404(session, Project, project_id)
    await _require_deep_model(session, openrouter)
    try:
        available = {n.path: n for n in await obsidian.list_notes(session, settings, project_id)}
    except obsidian.ObsidianError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    missing = [p for p in data.paths if p not in available]
    if missing:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Not found or empty: {', '.join(missing)}")
    notes = [available[p] for p in dict.fromkeys(data.paths)]
    per_note = IMPORT_CHAR_BUDGET // len(notes)
    body = "\n\n".join(
        f"## {n.path}"
        + (" (my notes)" if n.kind == "my_notes" else "")
        + "\n"
        + n.text[:per_note]
        + ("\n[…truncated]" if len(n.text) > per_note else "")
        for n in notes
    )
    log = await deep_tasks.start(
        session, project_id, "obsidian", f"Import from Obsidian:\n\n{body}"
    )
    log.title = "Obsidian: " + ", ".join(
        p.rsplit("/", 1)[-1].removesuffix(".md") for p in data.paths
    )
    log.title = log.title[:200]
    await obsidian.record_imports(session, project_id, notes, log.id)
    await session.commit()
    await queue.enqueue("run_deep_task", log.id, "obsidian")
    return log
