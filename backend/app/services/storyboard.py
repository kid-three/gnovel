"""Storyboard: write image prompts, render panel image versions, approve one.

Frames are drawn by the OpenRouter image mode's model (picked on the Models page).

Rendering runs in the ARQ worker (app.jobs). The API only queues versions.
"""

import logging
import re
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Chapter, ImageVersion, Panel, Project, Scene, StoryBible
from app.services.openrouter import OpenRouterClient, OpenRouterError

logger = logging.getLogger(__name__)

PROMPT_INSTRUCTIONS = """\
You write prompts for an image model that draws rough storyboard frames for a graphic \
novel, one panel at a time. A human artist draws the final art from these frames, so what \
matters is staging, not finish: the framing and camera angle, who is where, poses and \
gestures, facial expressions, and the main shapes of the setting. Keep detail low. \
Write in English even when the story notes are in Spanish. The image model does not know \
the characters: never rely on a name alone, give each character's age, build, hair and \
clothing in a few words from the story bible, so the same person reads the same in every \
frame. The story takes place in Mexico: make streets, buildings and people recognisably \
Mexican unless the notes say otherwise. The image must contain no readable text, but the \
model ignores negative wording, so never write "no text": describe any signs as blank, \
and keep the top third of the frame plain empty sky or wall so a letterer can add balloons \
later (never mention balloons: the model would draw empty ones). Do not describe an art \
style or colours: the sketch style is added separately. One paragraph, under 100 words. \
Answer with the prompt only."""

# Added to every new frame by code, so frames always look like quick storyboard sketches
# (the final art is a human artist's job; the bible's style notes go to them, not here).
STORYBOARD_STYLE = (
    " Rough storyboard frame: loose grey pencil sketch on white paper, quick gestural "
    "figures, simple flat tones, unfinished thumbnail drawing, clear silhouettes, "
    "unsigned."
)

EDIT_INSTRUCTIONS = """\
You turn an author's request into an edit instruction for an image model that changes \
an existing rough storyboard frame for a graphic novel. Write in English even if the request is in \
Spanish. Say exactly what to change and add that everything else (characters' faces, \
clothing, sketch style, composition) stays the same. One or two sentences. Answer with the \
instruction only."""

EDIT_PREFIX = "Edit this storyboard frame, keeping its rough pencil sketch style: "

CONTINUE_PREFIX = (
    "Use the reference image only for the characters' appearance and the sketch style; "
    "draw a new scene: "
)


_NEGATIVE_TEXT = re.compile(
    r"[^.!?]*\bno\s+(?:readable\s+)?(?:text|words|lettering|letters|speech\s+bubbles?|"
    r"captions?|logos?|watermarks?|signatures?)\b[^.!?]*[.!?]?",
    re.IGNORECASE,
)


def clean_prompt(prompt: str) -> str:
    """Drop "no text"-style sentences: image models read them as a request for text."""
    cleaned = _NEGATIVE_TEXT.sub("", prompt)
    return re.sub(r"\s{2,}", " ", cleaned).strip().strip('"')


class StoryboardError(Exception):
    pass


@dataclass
class PanelContext:
    panel: Panel
    scene: Scene
    chapter: Chapter
    project: Project
    bible: StoryBible | None


async def panel_context(session: AsyncSession, panel_id: int) -> PanelContext:
    panel = await session.get(Panel, panel_id)
    if panel is None:
        raise StoryboardError(f"Panel {panel_id} not found")
    scene = await session.get(Scene, panel.scene_id)
    assert scene is not None
    chapter = await session.get(Chapter, scene.chapter_id)
    assert chapter is not None
    project = await session.get(Project, chapter.project_id)
    assert project is not None
    bible = await session.scalar(select(StoryBible).where(StoryBible.project_id == project.id))
    return PanelContext(panel, scene, chapter, project, bible)


def _mentions(name: str, text: str) -> bool:
    return bool(name) and re.search(rf"\b{re.escape(name)}\b", text, re.IGNORECASE) is not None


def describe_panel(ctx: PanelContext) -> str:
    """What the prompt writer reads: the panel, its scene, and the bible entries it needs."""
    text = " ".join([ctx.panel.description, ctx.panel.dialogue, ctx.scene.summary])
    lines = [
        f"Graphic novel: {ctx.project.title}",
        f"Scene: {ctx.scene.title}. {ctx.scene.summary}".strip(),
        f"Panel description: {ctx.panel.description or '(none)'}",
    ]
    if ctx.panel.dialogue:
        lines.append(f"Dialogue (for emotion only; do not draw text): {ctx.panel.dialogue}")
    if ctx.bible is not None:
        characters = [c for c in ctx.bible.characters if _mentions(str(c.get("name")), text)]
        locations = [loc for loc in ctx.bible.locations if _mentions(str(loc.get("name")), text)]
        if characters:
            lines.append("Characters in this panel:")
            lines += [f"- {c.get('name')}: {c.get('description', '')}" for c in characters]
        if locations:
            lines.append("Locations:")
            lines += [f"- {loc.get('name')}: {loc.get('description', '')}" for loc in locations]
    return "\n".join(lines)


async def write_image_prompt(
    session: AsyncSession, openrouter: OpenRouterClient, panel_id: int
) -> str:
    ctx = await panel_context(session, panel_id)
    result = await openrouter.chat(
        session,
        mode="utility",
        messages=[
            {"role": "system", "content": PROMPT_INSTRUCTIONS},
            {"role": "user", "content": describe_panel(ctx)},
        ],
        task="image_prompt",
        project_id=ctx.project.id,
    )
    return clean_prompt(result.content)


async def write_edit_prompt(
    session: AsyncSession, openrouter: OpenRouterClient, project_id: int, instruction: str
) -> str:
    result = await openrouter.chat(
        session,
        mode="utility",
        messages=[
            {"role": "system", "content": EDIT_INSTRUCTIONS},
            {"role": "user", "content": instruction},
        ],
        task="image_edit_prompt",
        project_id=project_id,
    )
    return result.content.strip().strip('"')


async def previous_approved(session: AsyncSession, panel: Panel) -> ImageVersion | None:
    """The approved image of the nearest earlier panel in reading order, if any."""
    ctx = await panel_context(session, panel.id)
    project = await session.scalar(
        select(Project)
        .where(Project.id == ctx.project.id)
        .options(
            selectinload(Project.chapters).selectinload(Chapter.scenes).selectinload(Scene.panels)
        )
    )
    assert project is not None
    order = [p.id for c in project.chapters for s in c.scenes for p in s.panels]
    if panel.id not in order:  # An Unsorted scene has no place in the story yet.
        return None
    earlier = order[: order.index(panel.id)]
    if not earlier:
        return None
    approved = {
        v.panel_id: v
        for v in await session.scalars(
            select(ImageVersion).where(ImageVersion.panel_id.in_(earlier), ImageVersion.is_approved)
        )
    }
    for panel_id in reversed(earlier):
        if panel_id in approved:
            return approved[panel_id]
    return None


async def create_version(
    session: AsyncSession,
    panel_id: int,
    *,
    kind: str,
    prompt: str = "",
    instruction: str = "",
    aspect_ratio: str = "4:3",
    source_version_id: int | None = None,
) -> ImageVersion:
    """Add a queued version (numbered after the panel's last one). The caller commits."""
    # Lock the panel row so two requests cannot take the same version number.
    await session.scalar(select(Panel.id).where(Panel.id == panel_id).with_for_update())
    last = await session.scalar(
        select(func.max(ImageVersion.version)).where(ImageVersion.panel_id == panel_id)
    )
    version = ImageVersion(
        panel_id=panel_id,
        version=(last or 0) + 1,
        kind=kind,
        prompt=prompt,
        instruction=instruction,
        aspect_ratio=aspect_ratio,
        source_version_id=source_version_id,
        image_path="",
        status="queued",
    )
    session.add(version)
    await session.flush()
    return version


async def render_version(
    session: AsyncSession,
    openrouter: OpenRouterClient,
    version_id: int,
    media_dir: Path,
) -> ImageVersion:
    """Write the prompt if needed, draw the image, save the file. Marks failures on the row."""
    version = await session.get(ImageVersion, version_id)
    if version is None or version.status not in ("queued", "running"):
        raise StoryboardError(f"Image version {version_id} is not waiting to render")
    ctx = await panel_context(session, version.panel_id)
    version.status = "running"
    await session.commit()

    try:
        input_image: bytes | None = None
        if version.kind == "edit":
            source = (
                await session.get(ImageVersion, version.source_version_id)
                if version.source_version_id
                else None
            )
            if source is None or not source.image_path:
                raise StoryboardError("The image to edit is gone")
            input_image = (media_dir / source.image_path).read_bytes()
            if not version.prompt:
                version.prompt = await write_edit_prompt(
                    session, openrouter, ctx.project.id, version.instruction
                )
        else:
            if not version.prompt:
                version.prompt = await write_image_prompt(session, openrouter, ctx.panel.id)
            if version.kind == "continue":
                source = (
                    await session.get(ImageVersion, version.source_version_id)
                    if version.source_version_id
                    else None
                )
                if source is None or not source.image_path:
                    raise StoryboardError("The reference panel image is gone")
                input_image = (media_dir / source.image_path).read_bytes()
        await session.commit()  # Keep the prompt (and its UsageRecord) even if drawing fails.

        if version.kind == "edit":
            image_prompt = EDIT_PREFIX + version.prompt
        elif version.kind == "continue":
            image_prompt = CONTINUE_PREFIX + version.prompt + STORYBOARD_STYLE
        else:
            image_prompt = version.prompt + STORYBOARD_STYLE
        image = await openrouter.generate_image(
            session,
            prompt=image_prompt,
            aspect_ratio=version.aspect_ratio,
            input_image=input_image,
            project_id=ctx.project.id,
        )
        relative = Path(
            f"projects/{ctx.project.id}/panels/{ctx.panel.id}/v{version.version}-{version.id}.{image.extension}"
        )
        path = media_dir / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(image.data)

        version.image_path = relative.as_posix()
        version.seed = None  # Image models on OpenRouter do not report a seed.
        version.model = image.usage.model or ""
        version.cost_usd = image.usage.cost_usd
        version.status = "ready"
        version.error = ""
    except (StoryboardError, OpenRouterError, OSError) as exc:
        logger.warning("Rendering image version %s failed: %s", version_id, exc)
        version.status = "failed"
        version.error = str(exc)
    await session.commit()
    return version


async def approve(session: AsyncSession, version: ImageVersion) -> Decimal:
    """Make this the panel's approved image. Returns what the panel's images cost so far."""
    if version.status != "ready":
        raise StoryboardError("Only a finished image can be approved")
    await session.execute(
        update(ImageVersion)
        .where(ImageVersion.panel_id == version.panel_id, ImageVersion.is_approved)
        .values(is_approved=False)
    )
    await session.flush()
    version.is_approved = True
    await session.flush()
    total = await session.scalar(
        select(func.coalesce(func.sum(ImageVersion.cost_usd), 0)).where(
            ImageVersion.panel_id == version.panel_id
        )
    )
    return Decimal(str(total))
