"""Artist export: a ZIP with the script (Markdown and printable HTML), the story bible and
the approved panel images, with dialogue in Spanish, English or both."""

import html
import re
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Chapter, ImageVersion, Project, Scene, StoryBible

Language = Literal["es", "en", "both"]
UNTRANSLATED = "[not translated yet]"


@dataclass
class PanelOut:
    code: str  # c01-s02-p03
    description: str
    dialogue: str
    dialogue_en: str
    image: str | None  # path inside the ZIP


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "project"


def _dialogue_lines(panel: PanelOut, language: Language) -> list[tuple[str, str]]:
    """(label, text) pairs for the chosen language(s)."""
    if not panel.dialogue and not panel.dialogue_en:
        return []
    english = panel.dialogue_en or (UNTRANSLATED if panel.dialogue else "")
    if language == "es":
        return [("Diálogo", panel.dialogue)]
    if language == "en":
        return [("Dialogue", english)]
    return [("Diálogo (ES)", panel.dialogue), ("Dialogue (EN)", english)]


async def build_export(
    session: AsyncSession, project_id: int, language: Language, media_dir: Path
) -> tuple[Path, str]:
    """Write the ZIP to a temporary file. Returns its path and a download file name."""
    project = await session.scalar(
        select(Project)
        .where(Project.id == project_id)
        .options(
            selectinload(Project.chapters).selectinload(Chapter.scenes).selectinload(Scene.panels)
        )
    )
    assert project is not None
    bible = await session.scalar(select(StoryBible).where(StoryBible.project_id == project_id))
    panel_ids = [p.id for c in project.chapters for s in c.scenes for p in s.panels]
    approved = {
        v.panel_id: v
        for v in await session.scalars(
            select(ImageVersion).where(
                ImageVersion.panel_id.in_(panel_ids), ImageVersion.is_approved
            )
        )
    }

    tmp = tempfile.NamedTemporaryFile(suffix=".zip", delete=False)  # noqa: SIM115
    tmp.close()
    path = Path(tmp.name)
    chapters: list[tuple[Chapter, list[tuple[Scene, list[PanelOut]]]]] = []
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for ci, chapter in enumerate(project.chapters, 1):
            scenes = []
            for si, scene in enumerate(chapter.scenes, 1):
                panels = []
                for pi, panel in enumerate(scene.panels, 1):
                    code = f"c{ci:02d}-s{si:02d}-p{pi:02d}"
                    image = None
                    version = approved.get(panel.id)
                    if version is not None and version.image_path:
                        source = media_dir / version.image_path
                        if source.is_file():
                            image = f"images/{code}{source.suffix}"
                            # PNGs are already compressed.
                            archive.write(source, image, compress_type=zipfile.ZIP_STORED)
                    panels.append(
                        PanelOut(code, panel.description, panel.dialogue, panel.dialogue_en, image)
                    )
                scenes.append((scene, panels))
            chapters.append((chapter, scenes))

        archive.writestr("script.md", _markdown(project, chapters, language))
        archive.writestr("script.html", _html(project, chapters, language, bible))
        archive.writestr("story-bible.md", _bible_markdown(project, bible))
        archive.writestr("README.txt", _readme(project, language))

    suffix = {"es": "es", "en": "en", "both": "es-en"}[language]
    return path, f"{slugify(project.title)}-{suffix}.zip"


def _markdown(
    project: Project,
    chapters: list[tuple[Chapter, list[tuple[Scene, list[PanelOut]]]]],
    language: Language,
) -> str:
    out = [f"# {project.title}", ""]
    if project.logline:
        out += [f"_{project.logline}_", ""]
    for ci, (chapter, scenes) in enumerate(chapters, 1):
        out += [f"## Chapter {ci}: {chapter.title}", ""]
        if chapter.summary:
            out += [chapter.summary, ""]
        for si, (scene, panels) in enumerate(scenes, 1):
            out += [f"### Scene {ci}.{si}: {scene.title}", ""]
            if scene.summary:
                out += [scene.summary, ""]
            for pi, panel in enumerate(panels, 1):
                out.append(f"#### Panel {ci}.{si}.{pi} ({panel.code})")
                out.append("")
                if panel.image:
                    out += [f"![Panel {panel.code}]({panel.image})", ""]
                out += [f"**Art:** {panel.description or '(no description)'}", ""]
                for label, text in _dialogue_lines(panel, language):
                    out += [f"**{label}:**", "", *(f"> {line}" for line in text.splitlines()), ""]
    return "\n".join(out)


def _html(
    project: Project,
    chapters: list[tuple[Chapter, list[tuple[Scene, list[PanelOut]]]]],
    language: Language,
    bible: StoryBible | None,
) -> str:
    e = html.escape
    body = [f"<h1>{e(project.title)}</h1>"]
    if project.logline:
        body.append(f"<p class=logline>{e(project.logline)}</p>")
    if bible and bible.characters:
        body.append("<h2>Characters</h2><dl>")
        for c in bible.characters:
            body.append(f"<dt>{e(str(c.get('name', '')))}</dt>")
            body.append(f"<dd>{e(str(c.get('description', '')))}</dd>")
        body.append("</dl>")
    for ci, (chapter, scenes) in enumerate(chapters, 1):
        body.append(f"<h2 class=chapter>Chapter {ci}: {e(chapter.title)}</h2>")
        if chapter.summary:
            body.append(f"<p>{e(chapter.summary)}</p>")
        for si, (scene, panels) in enumerate(scenes, 1):
            body.append(f"<h3>Scene {ci}.{si}: {e(scene.title)}</h3>")
            if scene.summary:
                body.append(f"<p class=summary>{e(scene.summary)}</p>")
            for pi, panel in enumerate(panels, 1):
                body.append("<section class=panel>")
                body.append(f"<h4>Panel {ci}.{si}.{pi} <small>{panel.code}</small></h4>")
                if panel.image:
                    body.append(f'<img src="{e(panel.image)}" alt="Panel {panel.code}">')
                body.append(f"<p><b>Art:</b> {e(panel.description or '(no description)')}</p>")
                for label, text in _dialogue_lines(panel, language):
                    lines = "<br>".join(e(line) for line in text.splitlines())
                    body.append(f"<p class=dialogue><b>{e(label)}:</b><br>{lines}</p>")
                body.append("</section>")
    style = (
        "body{font-family:Georgia,serif;max-width:52rem;margin:2rem auto;padding:0 1rem;"
        "line-height:1.45}h2.chapter{page-break-before:always;border-bottom:2px solid #333}"
        ".panel{border:1px solid #ccc;border-radius:6px;padding:.75rem;margin:1rem 0;"
        "page-break-inside:avoid}.panel img{max-width:100%;display:block;margin:.5rem 0}"
        ".dialogue{background:#f5f5f0;padding:.5rem;border-left:3px solid #c48}"
        "small{color:#888;font-weight:normal}.logline{font-style:italic}"
    )
    return (
        f'<!DOCTYPE html><html lang="{"en" if language == "en" else "es"}"><head>'
        f'<meta charset="utf-8"><title>{e(project.title)}</title><style>{style}</style>'
        f"</head><body>{''.join(body)}</body></html>"
    )


def _bible_markdown(project: Project, bible: StoryBible | None) -> str:
    out = [f"# Story bible: {project.title}", ""]
    if bible is None:
        return "\n".join([*out, "(empty)"])
    for heading, items in (("Characters", bible.characters), ("Locations", bible.locations)):
        out += [f"## {heading}", ""]
        out += [f"- **{i.get('name', '')}**: {i.get('description', '')}" for i in items] or [
            "(none)"
        ]
        out.append("")
    out += ["## World rules", ""]
    out += [f"- {rule}" for rule in bible.world_rules] or ["(none)"]
    out += ["", "## Style notes", "", bible.style_notes or "(none)", ""]
    return "\n".join(out)


def _readme(project: Project, language: Language) -> str:
    languages = {"es": "Spanish", "en": "English", "both": "Spanish and English"}[language]
    return (
        f"{project.title}: storyboard export for the artist\n\n"
        f"script.html     the full script with panel images; open in a browser, print to PDF\n"
        f"script.md       the same script as Markdown\n"
        f"story-bible.md  characters, locations, world rules and style notes\n"
        f"images/         the approved image of each panel, named cCC-sSS-pPP\n\n"
        f"Dialogue: {languages}. Panels marked {UNTRANSLATED} still need an English line.\n"
    )
