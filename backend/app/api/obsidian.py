"""Export a project's story to an Obsidian vault folder (see services.obsidian)."""

from fastapi import APIRouter, HTTPException, status

from app.api.deps import SessionDep, SettingsDep, get_or_404
from app.core.config import Settings
from app.models import Project
from app.schemas.obsidian import ObsidianSettings, ObsidianStatus, ObsidianSyncResult
from app.services import obsidian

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
