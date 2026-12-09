"""Write a project's story into an Obsidian vault folder, as linked Markdown notes.

One-way, app → Obsidian. A livesync-bridge (deploy/obsidian/) syncs that folder with the
author's vault. Each note has two parts:

- above MARKER: written by the app, rewritten whenever the story changes;
- below MARKER: the author's own notes ("## My notes"), never touched by the app.

Files are only written when their content changes, so an idle story causes no sync traffic.
Notes the story no longer has (a renamed character) are left alone: they may hold notes.

Layout, inside <vault dir>/<project folder>/:
    <project folder>.md   the hub: links to everything below
    Outline.md            parts, scenes (who and where), panels; then Unsorted
    World.md              world rules and style notes
    Characters/<name>.md  one shared note per character
    Places/<name>.md      one shared note per place
"""

import asyncio
import hashlib
import logging
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import Settings
from app.models import Chapter, ObsidianImport, Project, Scene, StoryBible
from app.services.outline import unsorted_scenes

logger = logging.getLogger(__name__)

MARKER = "%% gnovel: the app rewrites everything above this line. Write your notes below it. %%"
MY_NOTES = "## My notes\n"
FOLDER_SETTLE_SECONDS = 5.0  # The bridge's file watcher needs a moment to see a new folder.

# Obsidian refuses these in file names; [ ] # ^ | also break [[links]].
_BAD_NAME = re.compile(r'[\\/:*?"<>|#^\[\]]')
_BAD_HEADING = re.compile(r"[#^|\[\]]")


class ObsidianError(Exception):
    """The export cannot run (not set up, or the folder name is unusable)."""


def safe_name(name: str) -> str:
    """A file or folder name Obsidian accepts and links can point to."""
    cleaned = _BAD_NAME.sub(" ", name)
    cleaned = re.sub(r"\s+", " ", cleaned).strip().strip(".").strip()
    return cleaned[:120]


def _heading(text: str) -> str:
    return re.sub(r"\s+", " ", _BAD_HEADING.sub(" ", text)).strip()


def _fold(text: str) -> str:
    """Lower case without accents, so "Teotihuacán" matches "Teotihuacan"."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _search_terms(name: str) -> list[str]:
    """The full name, plus any quoted nickname: Bonifacio 'El Chulo' Echeverría → El Chulo."""
    nicknames = re.findall(r"['\"“‘]([^'\"”’]{3,})['\"”’]", name)
    return [_fold(term) for term in [name, *nicknames] if term.strip()]


def _mentions(name: str, text: str) -> bool:
    folded = _fold(text)
    return any(
        re.search(rf"\b{re.escape(term)}\b", folded) is not None for term in _search_terms(name)
    )


def _yaml(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


@dataclass
class _Links:
    """Builds [[links]] with full vault paths, so they never point at a same-named note
    elsewhere in the vault."""

    base: str  # Vault path of the project folder, e.g. "Graphic Novel/Huitzil - Battlefield".

    def note(self, relative: str, label: str | None = None) -> str:
        target = f"{self.base}/{relative}" if self.base else relative
        return f"[[{target}|{label}]]" if label else f"[[{target}]]"


@dataclass
class _Scene:
    anchor: str  # Heading text in Outline.md, e.g. "1.3 La caravana".
    scene: Scene
    characters: list[str] = field(default_factory=list)
    places: list[str] = field(default_factory=list)


def render_notes(
    project: Project, bible: StoryBible | None, unsorted: list[Scene], vault_base: str
) -> dict[str, str]:
    """Every note's app-written part, keyed by path relative to the project folder."""
    links = _Links(vault_base)
    characters = [c for c in (bible.characters if bible else []) if safe_name(str(c.get("name")))]
    places = [p for p in (bible.locations if bible else []) if safe_name(str(p.get("name")))]
    char_files = {str(c["name"]): f"Characters/{safe_name(str(c['name']))}" for c in characters}
    place_files = {str(p["name"]): f"Places/{safe_name(str(p['name']))}" for p in places}

    def tag_scene(anchor: str, scene: Scene) -> _Scene:
        text = " ".join(
            [scene.title, scene.summary]
            + [f"{p.description} {p.dialogue} {p.dialogue_en}" for p in scene.panels]
        )
        return _Scene(
            anchor=_heading(anchor),
            scene=scene,
            characters=[name for name in char_files if _mentions(name, text)],
            places=[name for name in place_files if _mentions(name, text)],
        )

    parts = [
        (
            ci,
            chapter,
            [tag_scene(f"{ci}.{si} {s.title}", s) for si, s in enumerate(chapter.scenes, 1)],
        )
        for ci, chapter in enumerate(project.chapters, 1)
    ]
    loose = [tag_scene(f"U.{si} {s.title}", s) for si, s in enumerate(unsorted, 1)]
    all_scenes = [s for _, _, scenes in parts for s in scenes] + loose

    def scene_block(item: _Scene) -> list[str]:
        lines = [f"### {item.anchor}"]
        if item.scene.summary:
            lines.append(item.scene.summary)
        who = ", ".join(links.note(char_files[n], n) for n in item.characters)
        where = ", ".join(links.note(place_files[n], n) for n in item.places)
        if who or where:
            lines.append("")
            if who:
                lines.append(f"**Who:** {who}")
            if where:
                lines.append(f"**Where:** {where}")
        if item.scene.panels:
            lines.append("")
            for pi, panel in enumerate(item.scene.panels, 1):
                text = panel.description or "(no description)"
                if panel.dialogue:
                    text += f" — “{panel.dialogue}”"
                if panel.dialogue_en:
                    text += f" (EN: “{panel.dialogue_en}”)"
                lines.append(f"{pi}. {text}")
        return [*lines, ""]

    def frontmatter(kind: str, **extra: str) -> list[str]:
        lines = ["---", f"gnovel: {kind}", f"project: {_yaml(project.title)}"]
        lines += [f"{key}: {_yaml(value)}" for key, value in extra.items()]
        return [*lines, "---", ""]

    notes: dict[str, str] = {}

    outline = [*frontmatter("outline"), "# Outline", ""]
    if project.logline:
        outline += [f"> {project.logline}", ""]
    for ci, chapter, scenes in parts:
        # Titles like "Part 1 …" already carry their number.
        title = chapter.title if re.search(r"\d", chapter.title) else f"Part {ci}: {chapter.title}"
        outline += [f"## {_heading(title)}", ""]
        if chapter.summary:
            outline += [chapter.summary, ""]
        for item in scenes:
            outline += scene_block(item)
    if loose:
        outline += ["## Unsorted", "", "Scenes not placed in the story yet.", ""]
        for item in loose:
            outline += scene_block(item)
    notes["Outline.md"] = "\n".join(outline)

    def appears_in(name: str, attr: str) -> list[str]:
        found = [s for s in all_scenes if name in getattr(s, attr)]
        if not found:
            return ["_Not mentioned in any scene yet._"]
        return [f"- {links.note('Outline#' + s.anchor, s.anchor)}" for s in found]

    for entries, files, kind, attr in (
        (characters, char_files, "character", "characters"),
        (places, place_files, "place", "places"),
    ):
        for entry in entries:
            name = str(entry["name"])
            body = [*frontmatter(kind), f"# {name}", ""]
            if entry.get("description"):
                body += [str(entry["description"]), ""]
            body += ["## Appears in", *appears_in(name, attr), ""]
            notes[f"{files[name]}.md"] = "\n".join(body)

    world = [*frontmatter("world"), "# World", "", "## World rules", ""]
    rules = bible.world_rules if bible else []
    world += [f"- {rule}" for rule in rules] if rules else ["_None yet._"]
    world += ["", "## Style notes (for the artist)", ""]
    world += [bible.style_notes if bible and bible.style_notes else "_None yet._", ""]
    notes["World.md"] = "\n".join(world)

    hub = [*frontmatter("project"), f"# {project.title}", ""]
    if project.logline:
        hub += [f"> {project.logline}", ""]
    hub += [f"- {links.note('Outline', 'Outline')}", f"- {links.note('World', 'World')}", ""]
    for title, files in (("Characters", char_files), ("Places", place_files)):
        hub += [f"## {title}", ""]
        hub += [f"- {links.note(path, name)}" for name, path in files.items()] or ["_None yet._"]
        hub.append("")
    notes[f"{safe_name(project.title) or 'Project'}.md"] = "\n".join(hub)
    return notes


def author_part(content: str) -> str:
    """What the author wrote: below the marker (without the "My notes" heading), or the
    whole note when it has no marker (a note the author made)."""
    if MARKER in content:
        mine = content.split(MARKER, 1)[1].strip()
        if mine.startswith(MY_NOTES.strip()):
            mine = mine[len(MY_NOTES.strip()) :]
        return mine.strip()
    return content.strip()


def content_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def import_line(imported_at: datetime, changed: bool) -> str:
    line = f"_Your notes below were imported into the app on {imported_at:%-d %b %Y}._"
    if changed:
        line += " _You have changed them since: import them again in the app to bring that in._"
    return line


def merge(generated: str, existing: str | None) -> str:
    """The app's part, the marker, then whatever the author wrote below it."""
    if existing is None:
        mine = MY_NOTES
    elif MARKER in existing:
        mine = existing.split(MARKER, 1)[1].lstrip("\n")
    else:  # A note the author made before the app did: keep all of it.
        mine = existing
    return f"{generated.rstrip()}\n\n{MARKER}\n{mine}"


@dataclass
class SyncResult:
    folder: str
    written: list[str]
    unchanged: int


async def sync_project(session: AsyncSession, settings: Settings, project_id: int) -> SyncResult:
    """Write the project's notes into its vault folder. Only changed files are written."""
    if not settings.obsidian_vault_dir:
        raise ObsidianError("Obsidian export is not set up on the server (OBSIDIAN_VAULT_DIR)")
    project = await session.scalar(
        select(Project)
        .where(Project.id == project_id)
        .options(
            selectinload(Project.chapters).selectinload(Chapter.scenes).selectinload(Scene.panels)
        )
        .execution_options(populate_existing=True)
    )
    if project is None:
        raise ObsidianError(f"Project {project_id} not found")
    folder = safe_name(project.obsidian_folder or "")
    if not folder:
        raise ObsidianError("Choose an Obsidian folder for this project first")
    bible = await session.scalar(select(StoryBible).where(StoryBible.project_id == project_id))
    unsorted = await unsorted_scenes(session, project_id)

    prefix = settings.obsidian_vault_prefix.strip("/")
    vault_base = f"{prefix}/{folder}" if prefix else folder
    root = Path(settings.obsidian_vault_dir) / folder
    notes = render_notes(project, bible, unsorted, vault_base)

    # Create folders before any file, then give the bridge time to start watching new ones:
    # a file written straight into a brand-new folder is missed (seen: all of Characters/).
    new_folders = False
    for directory in sorted({(root / rel).parent for rel in notes}):
        if not directory.exists():
            directory.mkdir(parents=True)
            new_folders = True
    if new_folders:
        await asyncio.sleep(FOLDER_SETTLE_SECONDS)
    imports = {
        i.path: i
        for i in await session.scalars(
            select(ObsidianImport).where(ObsidianImport.project_id == project_id)
        )
    }
    written: list[str] = []
    for rel, generated in sorted(notes.items()):
        path = root / rel
        existing = path.read_text(encoding="utf-8") if path.exists() else None
        imported = imports.get(f"{folder}/{rel}")
        if imported is not None and existing is not None:
            changed = content_hash(author_part(existing)) != imported.content_hash
            generated = f"{generated.rstrip()}\n\n{import_line(imported.imported_at, changed)}\n"
        content = merge(generated, existing)
        if content != existing:
            path.write_text(content, encoding="utf-8")
            written.append(rel)
    if written:
        project.obsidian_synced_at = datetime.now(UTC)
        await session.commit()
        logger.info("Obsidian: wrote %d notes for project %s", len(written), project_id)
    return SyncResult(folder=folder, written=written, unchanged=len(notes) - len(written))


async def sync_all(session: AsyncSession, settings: Settings) -> None:
    """Sync every project that has a folder (the worker runs this every minute)."""
    if not settings.obsidian_vault_dir:
        return
    ids = list(
        await session.scalars(select(Project.id).where(Project.obsidian_folder.is_not(None)))
    )
    for project_id in ids:
        try:
            await sync_project(session, settings, project_id)
        except (ObsidianError, OSError) as exc:
            await session.rollback()
            logger.warning("Obsidian sync of project %s failed: %s", project_id, exc)


@dataclass
class VaultNote:
    path: str  # Relative to the vault folder, e.g. "Huitzil - Battlefield/World.md".
    kind: str  # "my_notes" (below the marker of an app note) or "note" (the author's own).
    text: str
    hash: str
    status: str  # "new", "imported" or "changed" (since it was imported)
    imported_at: datetime | None


def _read_vault(vault: Path) -> list[tuple[PurePosixPath, str]]:
    """Every Markdown note in the vault folder (hidden folders skipped), with its text."""
    found = []
    for path in sorted(vault.rglob("*.md")):
        rel = PurePosixPath(path.relative_to(vault).as_posix())
        if not any(part.startswith(".") for part in rel.parts):
            found.append((rel, path.read_text(encoding="utf-8", errors="replace")))
    return found


async def list_notes(session: AsyncSession, settings: Settings, project_id: int) -> list[VaultNote]:
    """Notes the author can import: the My notes part of this project's notes, and their own
    notes anywhere in the vault folder outside the folders of the app's projects."""
    if not settings.obsidian_vault_dir:
        raise ObsidianError("Obsidian export is not set up on the server (OBSIDIAN_VAULT_DIR)")
    project = await session.get(Project, project_id)
    if project is None:
        raise ObsidianError(f"Project {project_id} not found")
    if not project.obsidian_folder:
        raise ObsidianError("Choose a vault folder for this project first")
    own = safe_name(project.obsidian_folder)
    others = {
        safe_name(f)
        for f in await session.scalars(
            select(Project.obsidian_folder).where(
                Project.obsidian_folder.is_not(None), Project.id != project_id
            )
        )
        if f
    }
    imports = {
        i.path: i
        for i in await session.scalars(
            select(ObsidianImport).where(ObsidianImport.project_id == project_id)
        )
    }
    notes: list[VaultNote] = []
    for rel, content in await asyncio.to_thread(_read_vault, Path(settings.obsidian_vault_dir)):
        top = rel.parts[0] if len(rel.parts) > 1 else ""
        if top in others:
            continue
        in_project = bool(own) and top == own
        text = author_part(content) if in_project else content.strip()
        if not text:
            continue
        digest = content_hash(text)
        imported = imports.get(rel.as_posix())
        status = (
            "new"
            if imported is None
            else ("imported" if imported.content_hash == digest else "changed")
        )
        notes.append(
            VaultNote(
                path=rel.as_posix(),
                kind="my_notes" if in_project and MARKER in content else "note",
                text=text,
                hash=digest,
                status=status,
                imported_at=imported.imported_at if imported else None,
            )
        )
    return notes


async def record_imports(
    session: AsyncSession, project_id: int, notes: list[VaultNote], session_log_id: int
) -> None:
    """Remember what was imported (the caller commits)."""
    now = datetime.now(UTC)
    for note in notes:
        await session.execute(
            pg_insert(ObsidianImport)
            .values(
                project_id=project_id,
                path=note.path,
                content_hash=note.hash,
                imported_at=now,
                session_log_id=session_log_id,
            )
            .on_conflict_do_update(
                index_elements=[ObsidianImport.project_id, ObsidianImport.path],
                set_={
                    "content_hash": note.hash,
                    "imported_at": now,
                    "session_log_id": session_log_id,
                },
            )
        )
