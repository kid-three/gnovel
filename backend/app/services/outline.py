"""Outline helpers: positions, the Unsorted bin, and moving scenes."""

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute, selectinload

from app.models import Chapter, Project, Scene
from app.schemas.story import (
    ChapterOutline,
    ProjectOutline,
    ProjectRead,
    SceneOutline,
)

UNSORTED_TITLE = "Unsorted"


class MoveError(ValueError):
    """The move does not fit the outline (e.g. a chapter from another project)."""


async def next_position(
    session: AsyncSession,
    position: InstrumentedAttribute[int],
    parent: InstrumentedAttribute[int],
    parent_id: int,
) -> int:
    """Position for a new item appended at the end of its parent."""
    current = await session.scalar(select(func.max(position)).where(parent == parent_id))
    return 0 if current is None else current + 1


async def unsorted_chapter(session: AsyncSession, project_id: int) -> Chapter:
    """The project's Unsorted bin, created on first use."""
    await session.execute(
        insert(Chapter)
        .values(project_id=project_id, position=-1, title=UNSORTED_TITLE, is_unsorted=True)
        .on_conflict_do_nothing(
            index_elements=[Chapter.project_id], index_where=text("is_unsorted")
        )
    )
    chapter = await session.scalar(
        select(Chapter).where(Chapter.project_id == project_id, Chapter.is_unsorted)
    )
    assert chapter is not None
    return chapter


async def unsorted_scenes(session: AsyncSession, project_id: int) -> list[Scene]:
    """Scenes in the Unsorted bin with their panels, in order (without creating the bin)."""
    return list(
        await session.scalars(
            select(Scene)
            .join(Chapter)
            .where(Chapter.project_id == project_id, Chapter.is_unsorted)
            .order_by(Scene.position, Scene.id)
            .options(selectinload(Scene.panels))
            .execution_options(populate_existing=True)
        )
    )


async def load_outline(session: AsyncSession, project_id: int) -> ProjectOutline:
    project = await session.scalar(
        select(Project)
        .where(Project.id == project_id)
        .options(
            selectinload(Project.chapters).selectinload(Chapter.scenes).selectinload(Scene.panels)
        )
        .execution_options(populate_existing=True)
    )
    assert project is not None
    return ProjectOutline(
        **ProjectRead.model_validate(project).model_dump(),
        chapters=[ChapterOutline.model_validate(c) for c in project.chapters],
        unsorted=[
            SceneOutline.model_validate(s) for s in await unsorted_scenes(session, project_id)
        ],
    )


async def move_scene(
    session: AsyncSession, scene: Scene, chapter: Chapter, index: int | None = None
) -> None:
    """Put the scene at `index` (0 = first; None or past the end = last) in `chapter`,
    renumbering both chapters. The caller commits."""
    source_id = scene.chapter_id
    if chapter.id != source_id:
        source = await session.get(Chapter, source_id)
        if source is None or source.project_id != chapter.project_id:
            raise MoveError("Scenes can only move within their project")
    # Lock the chapters involved so two moves cannot interleave their renumbering.
    await session.scalars(
        select(Chapter.id).where(Chapter.id.in_({source_id, chapter.id})).with_for_update()
    )

    async def ordered(chapter_id: int) -> list[Scene]:
        rows = await session.scalars(
            select(Scene)
            .where(Scene.chapter_id == chapter_id, Scene.id != scene.id)
            .order_by(Scene.position, Scene.id)
        )
        return list(rows)

    target = await ordered(chapter.id)
    if index is None or index > len(target):
        index = len(target)
    target.insert(max(index, 0), scene)
    scene.chapter_id = chapter.id
    for position, item in enumerate(target):
        item.position = position
    if source_id != chapter.id:
        for position, item in enumerate(await ordered(source_id)):
            item.position = position
    await session.flush()
