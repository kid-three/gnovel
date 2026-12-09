"""Chapters, scenes and panels. New items are appended at the end of their parent."""

from fastapi import APIRouter, HTTPException, status

from app.api.deps import OpenRouterDep, SessionDep, get_or_404
from app.models import Chapter, Panel, Project, Scene
from app.schemas.story import (
    ChapterCreate,
    ChapterRead,
    ChapterUpdate,
    PanelCreate,
    PanelEditRequest,
    PanelRead,
    PanelSuggestion,
    PanelUpdate,
    ProjectOutline,
    SceneCreate,
    SceneMove,
    SceneRead,
    SceneUpdate,
)
from app.services import panel_edit
from app.services.openrouter import OpenRouterError, OpenRouterNotConfigured
from app.services.outline import (
    MoveError,
    load_outline,
    move_scene,
    next_position,
    unsorted_chapter,
)

router = APIRouter(prefix="/api", tags=["outline"])


# --- Chapters ---
@router.post(
    "/projects/{project_id}/chapters",
    response_model=ChapterRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_chapter(project_id: int, data: ChapterCreate, session: SessionDep) -> Chapter:
    await get_or_404(session, Project, project_id)
    position = await next_position(session, Chapter.position, Chapter.project_id, project_id)
    chapter = Chapter(project_id=project_id, position=position, **data.model_dump())
    session.add(chapter)
    await session.commit()
    return chapter


def _not_unsorted(chapter: Chapter) -> None:
    if chapter.is_unsorted:
        raise HTTPException(status.HTTP_409_CONFLICT, "The Unsorted bin cannot be changed")


@router.patch("/chapters/{chapter_id}", response_model=ChapterRead)
async def update_chapter(chapter_id: int, data: ChapterUpdate, session: SessionDep) -> Chapter:
    chapter = await get_or_404(session, Chapter, chapter_id)
    _not_unsorted(chapter)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(chapter, field, value)
    await session.commit()
    return chapter


@router.delete("/chapters/{chapter_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_chapter(chapter_id: int, session: SessionDep) -> None:
    chapter = await get_or_404(session, Chapter, chapter_id)
    _not_unsorted(chapter)
    await session.delete(chapter)
    await session.commit()


# --- Scenes ---
@router.post(
    "/chapters/{chapter_id}/scenes", response_model=SceneRead, status_code=status.HTTP_201_CREATED
)
async def create_scene(chapter_id: int, data: SceneCreate, session: SessionDep) -> Scene:
    await get_or_404(session, Chapter, chapter_id)
    position = await next_position(session, Scene.position, Scene.chapter_id, chapter_id)
    scene = Scene(chapter_id=chapter_id, position=position, **data.model_dump())
    session.add(scene)
    await session.commit()
    return scene


@router.post(
    "/projects/{project_id}/unsorted/scenes",
    response_model=SceneRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_unsorted_scene(project_id: int, data: SceneCreate, session: SessionDep) -> Scene:
    """Park a scene in the Unsorted bin until it has a place in the story."""
    await get_or_404(session, Project, project_id)
    chapter = await unsorted_chapter(session, project_id)
    position = await next_position(session, Scene.position, Scene.chapter_id, chapter.id)
    scene = Scene(chapter_id=chapter.id, position=position, **data.model_dump())
    session.add(scene)
    await session.commit()
    return scene


@router.post("/scenes/{scene_id}/move", response_model=ProjectOutline)
async def move_scene_to(scene_id: int, data: SceneMove, session: SessionDep) -> ProjectOutline:
    """Move a scene within its chapter, to another chapter, or to the Unsorted bin.
    Returns the whole outline in its new order."""
    scene = await get_or_404(session, Scene, scene_id)
    source = await get_or_404(session, Chapter, scene.chapter_id)
    if data.chapter_id is None:
        target = await unsorted_chapter(session, source.project_id)
    else:
        target = await get_or_404(session, Chapter, data.chapter_id)
    try:
        await move_scene(session, scene, target, data.position)
    except MoveError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    await session.commit()
    return await load_outline(session, source.project_id)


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
    position = await next_position(session, Panel.position, Panel.scene_id, scene_id)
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


@router.post("/panels/{panel_id}/suggest", response_model=PanelSuggestion)
async def suggest_panel_edit(
    panel_id: int, data: PanelEditRequest, session: SessionDep, openrouter: OpenRouterDep
) -> PanelSuggestion:
    """The panel rewritten as the author asks (live chat model). Nothing is saved: the author
    saves the result, possibly tweaked, with PATCH /panels/{id}."""
    await get_or_404(session, Panel, panel_id)
    draft = panel_edit.Draft(**data.draft.model_dump()) if data.draft else None
    try:
        result = await panel_edit.suggest(
            session, openrouter, panel_id, data.instruction, dictated=data.dictated, draft=draft
        )
    except OpenRouterNotConfigured as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except (OpenRouterError, panel_edit.PanelEditError) as exc:
        await session.commit()  # Keep the UsageRecord of a call that cost money.
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    await session.commit()
    return PanelSuggestion(
        description=result.description,
        dialogue=result.dialogue,
        dialogue_en=result.dialogue_en,
        note=result.note,
        cost_usd=result.cost_usd,
    )


@router.delete("/panels/{panel_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_panel(panel_id: int, session: SessionDep) -> None:
    await session.delete(await get_or_404(session, Panel, panel_id))
    await session.commit()
