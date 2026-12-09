"""Structured story changes the LLM can propose. The author accepts or rejects each proposal.

Operations refer to existing items by the ids shown to the model in the outline.
There are no delete operations on purpose: removing work stays a manual action.
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Title = Annotated[str, Field(min_length=1, max_length=200)]


class _Op(BaseModel):
    # Models sometimes add stray keys (e.g. "op" inside a nested panel): ignore them
    # rather than lose the proposal. Unknown "op" values are still rejected.
    model_config = ConfigDict(extra="ignore")


class NewPanel(_Op):
    description: str = ""
    dialogue: str = ""
    dialogue_en: str = ""


class NewScene(_Op):
    title: Title
    summary: str = ""
    panels: list[NewPanel] = []


class UpdateProject(_Op):
    op: Literal["update_project"]
    title: Title | None = None
    logline: str | None = None


class AddChapter(_Op):
    op: Literal["add_chapter"]
    title: Title
    summary: str = ""
    scenes: list[NewScene] = []


class UpdateChapter(_Op):
    op: Literal["update_chapter"]
    chapter_id: int
    title: Title | None = None
    summary: str | None = None


class AddScene(_Op):
    op: Literal["add_scene"]
    chapter_id: int | None = None  # None: the Unsorted bin.
    title: Title
    summary: str = ""
    panels: list[NewPanel] = []


class UpdateScene(_Op):
    op: Literal["update_scene"]
    scene_id: int
    title: Title | None = None
    summary: str | None = None


class MoveScene(_Op):
    """Move a scene within its chapter, to another chapter, or to the Unsorted bin."""

    op: Literal["move_scene"]
    scene_id: int
    chapter_id: int | None = None  # None: the Unsorted bin.
    after_scene_id: int | None = None  # Place it right after this scene of that chapter.
    at_start: bool = False  # With no after_scene_id: first instead of last.


class AddPanel(_Op):
    op: Literal["add_panel"]
    scene_id: int
    description: str = ""
    dialogue: str = ""
    dialogue_en: str = ""


class UpdatePanel(_Op):
    op: Literal["update_panel"]
    panel_id: int
    description: str | None = None
    dialogue: str | None = None
    dialogue_en: str | None = None


class UpsertCharacter(_Op):
    """Add a character, or replace the description of the one with this name."""

    op: Literal["upsert_character"]
    name: Title
    description: str = ""


class UpsertLocation(_Op):
    op: Literal["upsert_location"]
    name: Title
    description: str = ""


class AddWorldRule(_Op):
    op: Literal["add_world_rule"]
    rule: str = Field(min_length=1)


class SetStyleNotes(_Op):
    op: Literal["set_style_notes"]
    style_notes: str


Operation = Annotated[
    UpdateProject
    | AddChapter
    | UpdateChapter
    | AddScene
    | UpdateScene
    | MoveScene
    | AddPanel
    | UpdatePanel
    | UpsertCharacter
    | UpsertLocation
    | AddWorldRule
    | SetStyleNotes,
    Field(discriminator="op"),
]


class ProposalDraft(BaseModel):
    summary: str = Field(min_length=1, description="One line the author reads first")
    operations: list[Operation] = Field(min_length=1)


class BrainstormReply(BaseModel):
    """What the model returns each turn."""

    reply: str
    language: Literal["en", "es"] | None = Field(
        default=None, description='Language of "reply": "en" or "es"'
    )
    proposals: list[ProposalDraft] = []


class ProposalRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    session_log_id: int
    message_id: int
    summary: str
    operations: list[Operation]
    status: Literal["pending", "accepted", "rejected"]
    created_at: datetime
    resolved_at: datetime | None
