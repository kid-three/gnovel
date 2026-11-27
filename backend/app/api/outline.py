"""Chapters, scenes and panels. New items are appended at the end of their parent."""

from fastapi import APIRouter, status
from sqlalchemy import func, select
from sqlalchemy.orm import InstrumentedAttribute

from app.api.deps import SessionDep, get_or_404
from app.models import Chapter, Panel, Project, Scene
from app.schemas.story import (
    ChapterCreate,
    ChapterRead,
    ChapterUpdate,
    PanelCreate,
    PanelRead,
    PanelUpdate,
    SceneCreate,
    SceneRead,
    SceneUpdate,
)

router = APIRouter(prefix="/api", tags=["outline"])


async def _next_position(
    session: SessionDep,
    position: InstrumentedAttribute[int],
    parent: InstrumentedAttribute[int],
    parent_id: int,
) -> int:
    current = await session.scalar(select(func.max(position)).where(parent == parent_id))
    return 0 if current is None else current + 1


# --- Chapters ---
@router.post(
    "/projects/{project_id}/chapters",
    response_model=ChapterRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_chapter(project_id: int, data: ChapterCreate, session: SessionDep) -> Chapter:
    await get_or_404(session, Project, project_id)
    position = await _next_position(session, Chapter.position, Chapter.project_id, project_id)
    chapter = Chapter(project_id=project_id, position=position, **data.model_dump())
    session.add(chapter)
    await session.commit()
    return chapter


@router.patch("/chapters/{chapter_id}", response_model=ChapterRead)
async def update_chapter(chapter_id: int, data: ChapterUpdate, session: SessionDep) -> Chapter:
    chapter = await get_or_404(session, Chapter, chapter_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(chapter, field, value)
    await session.commit()
    return chapter


@router.delete("/chapters/{chapter_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_chapter(chapter_id: int, session: SessionDep) -> None:
    await session.delete(await get_or_404(session, Chapter, chapter_id))
    await session.commit()


# --- Scenes ---
@router.post(
    "/chapters/{chapter_id}/scenes", response_model=SceneRead, status_code=status.HTTP_201_CREATED
)
async def create_scene(chapter_id: int, data: SceneCreate, session: SessionDep) -> Scene:
    await get_or_404(session, Chapter, chapter_id)
    position = await _next_position(session, Scene.position, Scene.chapter_id, chapter_id)
    scene = Scene(chapter_id=chapter_id, position=position, **data.model_dump())
    session.add(scene)
    await session.commit()
    return scene


@router.patch("/scenes/{scene_id}", response_model=SceneRead)
async def update_scene(scene_id: int, data: SceneUpdate, session: SessionDep) -> Scene:
    scene = await get_or_404(session, Scene, scene_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(scene, field, value)
    await session.commit()
    return scene


@router.delete("/scenes/{scene_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_scene(scene_id: int, session: SessionDep) -> None:
    await session.delete(await get_or_404(session, Scene, scene_id))
    await session.commit()


# --- Panels ---
@router.post(
    "/scenes/{scene_id}/panels", response_model=PanelRead, status_code=status.HTTP_201_CREATED
)
async def create_panel(scene_id: int, data: PanelCreate, session: SessionDep) -> Panel:
    await get_or_404(session, Scene, scene_id)
    position = await _next_position(session, Panel.position, Panel.scene_id, scene_id)
    panel = Panel(scene_id=scene_id, position=position, **data.model_dump())
    session.add(panel)
    await session.commit()
    return panel


@router.patch("/panels/{panel_id}", response_model=PanelRead)
async def update_panel(panel_id: int, data: PanelUpdate, session: SessionDep) -> Panel:
    panel = await get_or_404(session, Panel, panel_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(panel, field, value)
    await session.commit()
    return panel


@router.delete("/panels/{panel_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_panel(panel_id: int, session: SessionDep) -> None:
    await session.delete(await get_or_404(session, Panel, panel_id))
    await session.commit()
