from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


class Project(TimestampMixin, Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    logline: Mapped[str] = mapped_column(Text, default="", server_default="")
    # Folder in the Obsidian vault the story is written to (services.obsidian); None: off.
    obsidian_folder: Mapped[str | None] = mapped_column(String(120))
    obsidian_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # The story's chapters in reading order. The Unsorted bin (a hidden chapter holding
    # scenes not placed yet) is left out, so exports, reviews and "previous panel" skip it.
    chapters: Mapped[list["Chapter"]] = relationship(
        primaryjoin="and_(Project.id == Chapter.project_id, Chapter.is_unsorted.is_(False))",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Chapter.position",
    )
    story_bible: Mapped["StoryBible"] = relationship(
        back_populates="project", cascade="all, delete-orphan", passive_deletes=True
    )


class Chapter(TimestampMixin, Base):
    __tablename__ = "chapters"
    __table_args__ = (
        Index(
            "uq_chapters_one_unsorted_per_project",
            "project_id",
            unique=True,
            postgresql_where=text("is_unsorted"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str] = mapped_column(Text, default="", server_default="")
    # One per project at most, created when first needed (services.outline.unsorted_chapter).
    is_unsorted: Mapped[bool] = mapped_column(Boolean, default=False, server_default=text("false"))

    scenes: Mapped[list["Scene"]] = relationship(
        back_populates="chapter",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Scene.position",
    )


class Scene(TimestampMixin, Base):
    __tablename__ = "scenes"

    id: Mapped[int] = mapped_column(primary_key=True)
    chapter_id: Mapped[int] = mapped_column(
        ForeignKey("chapters.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(200))
    summary: Mapped[str] = mapped_column(Text, default="", server_default="")

    chapter: Mapped[Chapter] = relationship(back_populates="scenes")
    panels: Mapped[list["Panel"]] = relationship(
        back_populates="scene",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="Panel.position",
    )


class Panel(TimestampMixin, Base):
    __tablename__ = "panels"

    id: Mapped[int] = mapped_column(primary_key=True)
    scene_id: Mapped[int] = mapped_column(ForeignKey("scenes.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    dialogue: Mapped[str] = mapped_column(Text, default="", server_default="")
    # English translation of the dialogue, for the English edition. Names stay Spanish.
    dialogue_en: Mapped[str] = mapped_column(Text, default="", server_default="")

    scene: Mapped[Scene] = relationship(back_populates="panels")
    image_versions: Mapped[list["ImageVersion"]] = relationship(
        back_populates="panel",
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="ImageVersion.version",
    )


class ImageVersion(TimestampMixin, Base):
    __tablename__ = "image_versions"
    __table_args__ = (
        UniqueConstraint("panel_id", "version", name="uq_image_versions_panel_id_version"),
        # At most one approved version per panel.
        Index(
            "uq_image_versions_one_approved_per_panel",
            "panel_id",
            unique=True,
            postgresql_where=text("is_approved"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    panel_id: Mapped[int] = mapped_column(ForeignKey("panels.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    prompt: Mapped[str] = mapped_column(Text)  # English prompt sent to the image model
    image_path: Mapped[str] = mapped_column(String(500))  # relative to media_dir; "" until ready
    is_approved: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    status: Mapped[str] = mapped_column(
        String(20), default="queued", server_default="ready"
    )  # queued | running | ready | failed
    error: Mapped[str] = mapped_column(Text, default="", server_default="")
    # new: from text | edit: change source_version by `instruction` | continue: the
    # previous panel's approved image as reference, for consistent characters and style
    kind: Mapped[str] = mapped_column(String(20), default="new", server_default="new")
    instruction: Mapped[str] = mapped_column(Text, default="", server_default="")
    source_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("image_versions.id", ondelete="SET NULL")
    )
    aspect_ratio: Mapped[str] = mapped_column(String(10), default="4:3", server_default="4:3")
    model: Mapped[str] = mapped_column(String(100), default="", server_default="")
    seed: Mapped[int | None] = mapped_column(Integer)
    cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(12, 6), default=Decimal(0), server_default="0"
    )

    panel: Mapped[Panel] = relationship(back_populates="image_versions")


class StoryBible(TimestampMixin, Base):
    __tablename__ = "story_bibles"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), unique=True
    )
    # Lists of {"name": ..., "description": ...}
    characters: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    locations: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    world_rules: Mapped[list[str]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
    style_notes: Mapped[str] = mapped_column(Text, default="", server_default="")

    project: Mapped[Project] = relationship(back_populates="story_bible")
