"""Apply an accepted proposal to the story. All operations apply, or none do."""

from typing import Any

from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Chapter, Panel, Project, Scene, StoryBible
from app.schemas.proposals import (
    AddChapter,
    AddPanel,
    AddScene,
    AddWorldRule,
    MoveScene,
    NewPanel,
    NewScene,
    Operation,
    SetStyleNotes,
    UpdateChapter,
    UpdatePanel,
    UpdateProject,
    UpdateScene,
    UpsertCharacter,
    UpsertLocation,
)
from app.services.outline import move_scene, next_position, unsorted_chapter

operations_adapter: TypeAdapter[list[Operation]] = TypeAdapter(list[Operation])


class ProposalConflict(Exception):
    """The proposal no longer fits the story (e.g. it names a scene that was deleted)."""


async def apply_operations(
    session: AsyncSession, project_id: int, operations: list[dict[str, Any]]
) -> None:
    """Apply operations in order. Raises ProposalConflict; the caller rolls back."""
    applier = _Applier(session, project_id)
    for op in operations_adapter.validate_python(operations):
        await applier.apply(op)
    await session.flush()


class _Applier:
    def __init__(self, session: AsyncSession, project_id: int):
        self.session = session
        self.project_id = project_id

    async def apply(self, op: Operation) -> None:
        match op:
            case UpdateProject():
                project = await self.session.get(Project, self.project_id)
                assert project is not None
                _set_fields(project, op, ("title", "logline"))
            case AddChapter():
                position = await next_position(
                    self.session, Chapter.position, Chapter.project_id, self.project_id
                )
                chapter = Chapter(
                    project_id=self.project_id,
                    position=position,
                    title=op.title,
                    summary=op.summary,
                )
                self.session.add(chapter)
                await self.session.flush()
                for new_scene in op.scenes:
                    await self._add_scene(chapter.id, new_scene)
            case UpdateChapter():
                _set_fields(await self._chapter(op.chapter_id), op, ("title", "summary"))
            case AddScene():
                chapter = await self._target_chapter(op.chapter_id)
                await self._add_scene(chapter.id, op)
            case MoveScene():
                scene = await self._scene(op.scene_id)
                chapter = await self._target_chapter(op.chapter_id)
                index: int | None = 0 if op.at_start else None
                if op.after_scene_id is not None:
                    after = await self._scene(op.after_scene_id)
                    if after.chapter_id != chapter.id:
                        raise ProposalConflict(
                            f"Scene {op.after_scene_id} is not in the chapter to move to"
                        )
                    siblings = list(
                        await self.session.scalars(
                            select(Scene.id)
                            .where(Scene.chapter_id == chapter.id, Scene.id != scene.id)
                            .order_by(Scene.position, Scene.id)
                        )
                    )
                    index = siblings.index(after.id) + 1
                await move_scene(self.session, scene, chapter, index)
            case UpdateScene():
                _set_fields(await self._scene(op.scene_id), op, ("title", "summary"))
            case AddPanel():
                await self._scene(op.scene_id)
                await self._add_panel(op.scene_id, op)
            case UpdatePanel():
                _set_fields(
                    await self._panel(op.panel_id), op, ("description", "dialogue", "dialogue_en")
                )
            case UpsertCharacter():
                bible = await self._bible()
                bible.characters = _upsert_named(bible.characters, op.name, op.description)
            case UpsertLocation():
                bible = await self._bible()
                bible.locations = _upsert_named(bible.locations, op.name, op.description)
            case AddWorldRule():
                bible = await self._bible()
                if op.rule not in bible.world_rules:
                    bible.world_rules = [*bible.world_rules, op.rule]
            case SetStyleNotes():
                (await self._bible()).style_notes = op.style_notes

    async def _add_scene(self, chapter_id: int, data: NewScene | AddScene) -> None:
        position = await next_position(self.session, Scene.position, Scene.chapter_id, chapter_id)
        scene = Scene(
            chapter_id=chapter_id, position=position, title=data.title, summary=data.summary
        )
        self.session.add(scene)
        await self.session.flush()
        for panel in data.panels:
            await self._add_panel(scene.id, panel)

    async def _add_panel(self, scene_id: int, data: NewPanel | AddPanel) -> None:
        position = await next_position(self.session, Panel.position, Panel.scene_id, scene_id)
        self.session.add(
            Panel(
                scene_id=scene_id,
                position=position,
                description=data.description,
                dialogue=data.dialogue,
                dialogue_en=data.dialogue_en,
            )
        )
        await self.session.flush()

    async def _chapter(self, chapter_id: int) -> Chapter:
        chapter = await self.session.get(Chapter, chapter_id)
        if chapter is None or chapter.project_id != self.project_id or chapter.is_unsorted:
            raise ProposalConflict(f"Chapter {chapter_id} no longer exists in this project")
        return chapter

    async def _target_chapter(self, chapter_id: int | None) -> Chapter:
        """The named chapter, or the Unsorted bin when there is none."""
        if chapter_id is None:
            return await unsorted_chapter(self.session, self.project_id)
        return await self._chapter(chapter_id)

    async def _scene(self, scene_id: int) -> Scene:
        scene = await self.session.scalar(
            select(Scene)
            .join(Chapter)
            .where(Scene.id == scene_id, Chapter.project_id == self.project_id)
        )
        if scene is None:
            raise ProposalConflict(f"Scene {scene_id} no longer exists in this project")
        return scene

    async def _panel(self, panel_id: int) -> Panel:
        panel = await self.session.scalar(
            select(Panel)
            .join(Scene)
            .join(Chapter)
            .where(Panel.id == panel_id, Chapter.project_id == self.project_id)
        )
        if panel is None:
            raise ProposalConflict(f"Panel {panel_id} no longer exists in this project")
        return panel

    async def _bible(self) -> StoryBible:
        bible = await self.session.scalar(
            select(StoryBible).where(StoryBible.project_id == self.project_id)
        )
        if bible is None:
            bible = StoryBible(project_id=self.project_id)
            self.session.add(bible)
            await self.session.flush()
        return bible


def _set_fields(target: object, op: object, fields: tuple[str, ...]) -> None:
    for field in fields:
        value = getattr(op, field)
        if value is not None:
            setattr(target, field, value)


def _upsert_named(items: list[dict[str, Any]], name: str, description: str) -> list[dict[str, Any]]:
    """Return a new list (so SQLAlchemy sees the JSONB change). Names match case-insensitively."""
    result = [dict(item) for item in items]
    for item in result:
        if str(item.get("name", "")).casefold() == name.casefold():
            item["description"] = description
            return result
    return [*result, {"name": name, "description": description}]
