from pathlib import Path
from typing import Literal

from fastapi import APIRouter, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import selectinload
from starlette.background import BackgroundTask

from app.api.deps import SessionDep, SettingsDep, get_or_404
from app.models import Chapter, Project, Scene, StoryBible
from app.schemas.story import (
    ProjectCreate,
    ProjectOutline,
    ProjectRead,
    ProjectUpdate,
    StoryBibleRead,
    StoryBibleWrite,
)
from app.services.export import build_export

router = APIRouter(prefix="/api/projects", tags=["projects"])


@router.get("", response_model=list[ProjectRead])
async def list_projects(session: SessionDep) -> list[Project]:
    result = await session.scalars(select(Project).order_by(Project.updated_at.desc()))
    return list(result)


@router.post("", response_model=ProjectRead, status_code=status.HTTP_201_CREATED)
async def create_project(data: ProjectCreate, session: SessionDep) -> Project:
    project = Project(**data.model_dump(), story_bible=StoryBible())
    session.add(project)
    await session.commit()
    await session.refresh(project)
    return project


@router.get("/{project_id}", response_model=ProjectRead)
async def get_project(project_id: int, session: SessionDep) -> Project:
    return await get_or_404(session, Project, project_id)


@router.patch("/{project_id}", response_model=ProjectRead)
async def update_project(project_id: int, data: ProjectUpdate, session: SessionDep) -> Project:
    project = await get_or_404(session, Project, project_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(project, field, value)
    await session.commit()
    await session.refresh(project)
    return project


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(project_id: int, session: SessionDep) -> None:
    project = await get_or_404(session, Project, project_id)
    await session.delete(project)
    await session.commit()


@router.get("/{project_id}/outline", response_model=ProjectOutline)
async def get_outline(project_id: int, session: SessionDep) -> Project:
    await get_or_404(session, Project, project_id)
    project = await session.scalar(
        select(Project)
        .where(Project.id == project_id)
        .options(
            selectinload(Project.chapters).selectinload(Chapter.scenes).selectinload(Scene.panels)
        )
        .execution_options(populate_existing=True)
    )
    assert project is not None
    return project


async def _get_bible(session: SessionDep, project_id: int) -> StoryBible:
    await get_or_404(session, Project, project_id)
    bible = await session.scalar(select(StoryBible).where(StoryBible.project_id == project_id))
    if bible is None:  # Projects always get one on create; repair if missing.
        bible = StoryBible(project_id=project_id)
        session.add(bible)
        await session.flush()
    return bible


@router.get("/{project_id}/story-bible", response_model=StoryBibleRead)
async def get_story_bible(project_id: int, session: SessionDep) -> StoryBible:
    bible = await _get_bible(session, project_id)
    await session.commit()
    await session.refresh(bible)
    return bible


@router.put("/{project_id}/story-bible", response_model=StoryBibleRead)
async def replace_story_bible(
    project_id: int, data: StoryBibleWrite, session: SessionDep
) -> StoryBible:
    bible = await _get_bible(session, project_id)
    for field, value in data.model_dump().items():
        setattr(bible, field, value)
    await session.commit()
    await session.refresh(bible)
    return bible


@router.get(
    "/{project_id}/export",
    response_class=FileResponse,
    responses={200: {"content": {"application/zip": {}}}},
)
async def export_project(
    project_id: int,
    session: SessionDep,
    settings: SettingsDep,
    language: Literal["es", "en", "both"] = "both",
) -> FileResponse:
    """Download the artist package: script, story bible and approved images (ZIP)."""
    await get_or_404(session, Project, project_id)
    path, filename = await build_export(session, project_id, language, Path(settings.media_dir))
    return FileResponse(
        path,
        media_type="application/zip",
        filename=filename,
        background=BackgroundTask(path.unlink, missing_ok=True),
    )
