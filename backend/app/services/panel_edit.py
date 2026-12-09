"""Edit one panel from the author's instruction (typed or dictated), with the live chat model.

The model only suggests: the author sees the new text, can tweak it, and saves it with the
ordinary panel update. Nothing here writes to the story.
"""

import json
import logging
import re
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Panel
from app.services.brainstorm import DICTATED_NOTE
from app.services.openrouter import OpenRouterClient
from app.services.storyboard import panel_context

logger = logging.getLogger(__name__)

INSTRUCTIONS = """\
You edit one panel of a graphic novel script for its author. A panel has a description \
(what is drawn), dialogue (what is said or captioned, in the story's language, usually \
Mexican Spanish) and dialogue_en (an English translation, often empty). Change only what \
the author asks for and keep everything else exactly as it is, word for word. Write \
dialogue in each character's voice as the story bible and the rest of the scene show it, \
keeping the slang and register of the original unless asked otherwise. Keep the script's \
format for dialogue, such as "NAME: line" per speaker, if the panel uses one. If the panel \
has English dialogue and you change the dialogue, update dialogue_en to match; if \
dialogue_en is empty, leave it empty unless the author asks for English. Answer with JSON \
only: {"description": "...", "dialogue": "...", "dialogue_en": "...", "note": "..."}, \
where note is one short sentence to the author about what you changed, or a question if \
the request was unclear (then change nothing)."""

_FENCED = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


class PanelEditError(Exception):
    pass


@dataclass
class Draft:
    description: str
    dialogue: str
    dialogue_en: str


@dataclass
class Suggestion(Draft):
    note: str
    cost_usd: Decimal


def _bible_lines(characters: list[dict[str, object]], text: str) -> list[str]:
    folded = text.casefold()
    lines = []
    for c in characters:
        name = str(c.get("name") or "").strip()
        # Any word of the name counts, so "Ximena" finds "Ximena Ruiz".
        words = [w for w in re.findall(r"\w+", name.casefold()) if len(w) > 2]
        if words and any(re.search(rf"\b{re.escape(w)}\b", folded) for w in words):
            lines.append(f"- {name}: {c.get('description', '')}")
    return lines


async def _prompt(session: AsyncSession, panel_id: int, draft: Draft | None) -> tuple[int, str]:
    ctx = await panel_context(session, panel_id)
    panels = list(
        await session.scalars(
            select(Panel).where(Panel.scene_id == ctx.scene.id).order_by(Panel.position)
        )
    )
    current = draft or Draft(ctx.panel.description, ctx.panel.dialogue, ctx.panel.dialogue_en)
    lines = [f"Graphic novel: {ctx.project.title}"]
    if ctx.project.logline:
        lines.append(f"Logline: {ctx.project.logline}")
    lines.append(f"Scene: {ctx.scene.title}. {ctx.scene.summary}".strip())
    lines.append("The scene's panels, for context:")
    for i, p in enumerate(panels, 1):
        if p.id == ctx.panel.id:
            lines.append(f"{i}. (the panel to edit, below)")
        else:
            said = f' — "{p.dialogue}"' if p.dialogue else ""
            lines.append(f"{i}. {p.description}{said}")
    scene_text = " ".join(
        [ctx.scene.summary, current.description, current.dialogue]
        + [p.description + " " + p.dialogue for p in panels]
    )
    if ctx.bible is not None:
        characters = _bible_lines(ctx.bible.characters, scene_text)
        if characters:
            lines.append("Characters in this scene:")
            lines += characters
    lines.append("")
    lines.append("The panel to edit, as JSON:")
    lines.append(
        json.dumps(
            {
                "description": current.description,
                "dialogue": current.dialogue,
                "dialogue_en": current.dialogue_en,
            },
            ensure_ascii=False,
        )
    )
    return ctx.project.id, "\n".join(lines)


def parse_suggestion(content: str, fallback: Draft) -> tuple[Draft, str]:
    """The model's JSON; a field it left out keeps its old text."""
    text = content.strip()
    data: object = None
    candidates = [text] + [m.group(1) for m in _FENCED.finditer(text)]
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        candidates.append(text[start : end + 1])
    for candidate in candidates:
        try:
            data = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            break
    if not isinstance(data, dict):
        raise PanelEditError("The model did not answer with a panel; try again")

    def field(name: str, old: str) -> str:
        value = data.get(name)
        return value.strip() if isinstance(value, str) else old

    draft = Draft(
        field("description", fallback.description),
        field("dialogue", fallback.dialogue),
        field("dialogue_en", fallback.dialogue_en),
    )
    note = data.get("note")
    return draft, note.strip() if isinstance(note, str) else ""


async def suggest(
    session: AsyncSession,
    openrouter: OpenRouterClient,
    panel_id: int,
    instruction: str,
    *,
    dictated: bool = False,
    draft: Draft | None = None,
) -> Suggestion:
    """What the panel would say after the author's instruction. `draft` is an earlier
    suggestion being refined; without it the saved panel is edited."""
    project_id, context = await _prompt(session, panel_id, draft)
    request = instruction.strip() + (DICTATED_NOTE if dictated else "")
    result = await openrouter.chat(
        session,
        mode="live_chat",
        messages=[
            {"role": "system", "content": INSTRUCTIONS},
            {"role": "user", "content": f"{context}\n\nThe author's request:\n{request}"},
        ],
        task="panel_edit",
        project_id=project_id,
        response_format={"type": "json_object"},
    )
    panel = await session.get(Panel, panel_id)
    assert panel is not None
    fallback = draft or Draft(panel.description, panel.dialogue, panel.dialogue_en)
    try:
        new, note = parse_suggestion(result.content, fallback)
    except PanelEditError:
        logger.warning("Panel edit answer was not JSON: %.200s", result.content)
        raise
    return Suggestion(new.description, new.dialogue, new.dialogue_en, note, result.usage.cost_usd)
