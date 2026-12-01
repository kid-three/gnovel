from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Projects ---
class ProjectCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    logline: str = ""


class ProjectUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    logline: str | None = None


class ProjectRead(ORMModel):
    id: int
    title: str
    logline: str
    created_at: datetime
    updated_at: datetime


# --- Chapters ---
class ChapterCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    summary: str = ""


class ChapterUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    summary: str | None = None


class ChapterRead(ORMModel):
    id: int
    project_id: int
    position: int
    title: str
    summary: str


# --- Scenes ---
class SceneCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    summary: str = ""


class SceneUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    summary: str | None = None


class SceneRead(ORMModel):
    id: int
    chapter_id: int
    position: int
    title: str
    summary: str


# --- Panels ---
class PanelCreate(BaseModel):
    description: str = ""
    dialogue: str = ""
    dialogue_en: str = ""


class PanelUpdate(BaseModel):
    description: str | None = None
    dialogue: str | None = None
    dialogue_en: str | None = None


class PanelRead(ORMModel):
    id: int
    scene_id: int
    position: int
    description: str
    dialogue: str
    dialogue_en: str


# --- Outline (nested tree) ---
class SceneOutline(SceneRead):
    panels: list[PanelRead]


class ChapterOutline(ChapterRead):
    scenes: list[SceneOutline]


class ProjectOutline(ProjectRead):
    chapters: list[ChapterOutline]


# --- Story bible ---
class Character(BaseModel):
    name: str = Field(min_length=1)
    description: str = ""


class Location(BaseModel):
    name: str = Field(min_length=1)
    description: str = ""


class StoryBibleWrite(BaseModel):
    characters: list[Character] = []
    locations: list[Location] = []
    world_rules: list[str] = []
    style_notes: str = ""


class StoryBibleRead(ORMModel, StoryBibleWrite):
    project_id: int
    updated_at: datetime
