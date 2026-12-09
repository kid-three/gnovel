"""Text brainstorming: build the prompt, call the live_chat model, parse proposals."""

import json
import logging
import re
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import (
    Chapter,
    ContextDocument,
    Project,
    Proposal,
    Scene,
    SessionLog,
    SessionMessage,
    StoryBible,
)
from app.schemas.proposals import BrainstormReply, ProposalDraft, ProposalRead
from app.schemas.sessions import MessageRead, TurnResult
from app.services.openrouter import ChatMessage, ChatResult, OpenRouterClient
from app.services.outline import unsorted_scenes

logger = logging.getLogger(__name__)

HISTORY_MESSAGES = 30  # Earlier turns sent back to the model.
CONTEXT_CHAR_BUDGET = 60_000  # Uploaded notes included in the prompt, across all documents.

INSTRUCTIONS = """\
You are a story collaborator helping an author brainstorm and structure a graphic novel.
Talk with the author like a sharp, encouraging editor: ask questions, offer options, \
point out gaps. Keep replies short enough to read on a phone.

Languages: the author talks in English most of the time and sometimes in Spanish, \
often mixing both. Reply in the language of the author's latest message (if mixed, \
the one they used most) and set "language" to "en" or "es". The story is set in \
Mexico: names of characters and places are Spanish and are never translated or \
anglicised. Characters' dialogue in panels is written in natural Mexican Spanish \
unless the author asks otherwise. Write titles, summaries and panel descriptions \
(art direction) in the language the author uses for them, English by default.

When the author asks for, or agrees to, a concrete change to the story, put it in \
"proposals". The author accepts or rejects each proposal; nothing changes until they \
accept, so never say a change has been made. Group operations that belong together \
into one proposal with a one-line summary. Do not repeat proposals that are already \
pending or were rejected unless asked. Refer to existing items by the ids in the \
outline below. Only propose what the author wants; most turns need no proposal.

"""

REPLY_FORMAT = """\
Answer with a single JSON object and nothing else: no text before or after it, even though \
your earlier replies appear below as plain text:
{"reply": "<what you say to the author>", "language": "en", \
"proposals": [{"summary": "...", "operations": [...]}]}

Operation types ("op" field):
- update_project: title?, logline?
- add_chapter: title, summary, scenes? [{title, summary, panels? [{description, dialogue}]}]
- update_chapter: chapter_id, title?, summary?
- add_scene: chapter_id, title, summary, panels? [{description, dialogue}] (chapter_id null: \
put it in Unsorted, for a scene whose place in the story is not decided yet)
- update_scene: scene_id, title?, summary?
- move_scene: scene_id, chapter_id, after_scene_id? (place it right after that scene of the \
target chapter), at_start? (true: first in the chapter; neither: last). chapter_id null moves \
it to Unsorted. To reorder within a chapter, give the same chapter_id.
- add_panel: scene_id, description, dialogue, dialogue_en?
- update_panel: panel_id, description?, dialogue?, dialogue_en? (dialogue_en: English \
translation of the dialogue for the English edition)
- upsert_character: name, description (replaces the description of a character with that name)
- upsert_location: name, description
- add_world_rule: rule
- set_style_notes: style_notes (replaces all style notes)
"""


def response_format() -> dict[str, Any]:
    """Plain JSON mode. A JSON schema would be stricter, but providers differ too much in
    what they accept (Anthropic refuses oneOf and large schemas), so the format lives in
    the prompt and parse_reply validates every proposal with Pydantic."""
    return {"type": "json_object"}


async def build_story_context(
    session: AsyncSession, project_id: int, *, notes_budget: int = CONTEXT_CHAR_BUDGET
) -> str:
    """The project as the model sees it: outline with ids, story bible, uploaded notes
    (up to notes_budget characters in all; 0 leaves the notes out)."""
    project = await session.scalar(
        select(Project)
        .where(Project.id == project_id)
        .options(
            selectinload(Project.chapters).selectinload(Chapter.scenes).selectinload(Scene.panels)
        )
        .execution_options(populate_existing=True)
    )
    assert project is not None
    bible = await session.scalar(select(StoryBible).where(StoryBible.project_id == project_id))
    documents = list(
        await session.scalars(
            select(ContextDocument)
            .where(ContextDocument.project_id == project_id)
            .order_by(ContextDocument.created_at, ContextDocument.id)
        )
    )

    lines = [f"# Project: {project.title}"]
    if project.logline:
        lines.append(f"Logline: {project.logline}")

    lines.append("\n# Outline")
    if not project.chapters:
        lines.append("(no chapters yet)")
    for ci, chapter in enumerate(project.chapters, 1):
        lines.append(f"Chapter {ci} [chapter_id={chapter.id}]: {chapter.title}")
        if chapter.summary:
            lines.append(f"  Summary: {chapter.summary}")
        for si, scene in enumerate(chapter.scenes, 1):
            lines.append(f"  Scene {si} [scene_id={scene.id}]: {scene.title}")
            if scene.summary:
                lines.append(f"    Summary: {scene.summary}")
            for pi, panel in enumerate(scene.panels, 1):
                text = panel.description or "(no description)"
                if panel.dialogue:
                    text += f" | Dialogue: {panel.dialogue}"
                if panel.dialogue_en:
                    text += f" | English: {panel.dialogue_en}"
                lines.append(f"    Panel {pi} [panel_id={panel.id}]: {text}")
    unsorted = await unsorted_scenes(session, project_id)
    if unsorted:
        lines.append("Unsorted (scenes not placed in the story yet) [chapter_id=null]")
        for scene in unsorted:
            lines.append(f"  [scene_id={scene.id}]: {scene.title}")
            if scene.summary:
                lines.append(f"    Summary: {scene.summary}")
            for pi, panel in enumerate(scene.panels, 1):
                lines.append(
                    f"    Panel {pi} [panel_id={panel.id}]: "
                    f"{panel.description or '(no description)'}"
                )

    lines.append("\n# Story bible")
    if bible is None or not (
        bible.characters or bible.locations or bible.world_rules or bible.style_notes
    ):
        lines.append("(empty)")
    else:
        for heading, items in (("Characters", bible.characters), ("Locations", bible.locations)):
            if items:
                lines.append(f"{heading}:")
                lines.extend(f"- {i.get('name')}: {i.get('description', '')}" for i in items)
        if bible.world_rules:
            lines.append("World rules:")
            lines.extend(f"- {rule}" for rule in bible.world_rules)
        if bible.style_notes:
            lines.append(f"Style notes: {bible.style_notes}")

    if documents and notes_budget > 0:
        lines.append("\n# Author's notes (uploaded context)")
        per_doc = notes_budget // len(documents)
        for doc in documents:
            text = doc.text if len(doc.text) <= per_doc else doc.text[:per_doc] + "\n[…truncated]"
            lines.append(f"## {doc.filename}\n{text}")

    return "\n".join(lines)


async def build_messages(
    session: AsyncSession, project_id: int, session_log_id: int, user_text: str
) -> list[ChatMessage]:
    history = list(
        await session.scalars(
            select(SessionMessage)
            .where(SessionMessage.session_log_id == session_log_id)
            .order_by(SessionMessage.id.desc())
            .limit(HISTORY_MESSAGES)
        )
    )
    proposals: dict[int, list[Proposal]] = {}
    for proposal in await session.scalars(
        select(Proposal).where(Proposal.session_log_id == session_log_id).order_by(Proposal.id)
    ):
        proposals.setdefault(proposal.message_id, []).append(proposal)

    story = await build_story_context(session, project_id)
    messages: list[ChatMessage] = [
        {"role": "system", "content": f"{INSTRUCTIONS}\n{REPLY_FORMAT}\n{story}"}
    ]
    for message in reversed(history):
        content = message.content
        # Remind the model what it proposed and what the author decided.
        for proposal in proposals.get(message.id, []):
            content += f"\n[Proposal {proposal.status}: {proposal.summary}]"
        messages.append({"role": message.role, "content": content})
    messages.append({"role": "user", "content": user_text})
    return messages


_FENCED = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)


def _find_reply_json(text: str) -> tuple[dict[str, Any], str] | None:
    """The model's JSON object and any prose written before it, wherever the JSON sits:
    the whole answer, a ```json block, or an object after some text (models sometimes
    answer in prose first and then repeat it as JSON)."""
    try:
        data = json.loads(text)
        return (data, "") if isinstance(data, dict) else None
    except json.JSONDecodeError:
        pass
    for match in _FENCED.finditer(text):
        try:
            data = json.loads(match.group(1))
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict):
            return data, text[: match.start()].strip()
    decoder = json.JSONDecoder()
    for match in re.finditer(r"\{", text):
        try:
            data, _ = decoder.raw_decode(text, match.start())
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and ("reply" in data or "proposals" in data):
            return data, text[: match.start()].strip()
    return None


def parse_reply(content: str) -> BrainstormReply:
    """Read the model's JSON. Bad proposals are dropped; non-JSON becomes a plain reply."""
    text = content.strip()
    found = _find_reply_json(text)
    if found is None:
        return BrainstormReply(reply=text)
    data, prose = found

    proposals: list[ProposalDraft] = []
    for raw in data.get("proposals") or []:
        try:
            proposals.append(ProposalDraft.model_validate(raw))
        except ValidationError as exc:
            logger.warning("Dropped an invalid proposal: %s", exc.errors(include_input=False))
    reply = data.get("reply")
    language = data.get("language")
    return BrainstormReply(
        reply=reply if isinstance(reply, str) and reply.strip() else prose,
        language=language if language in ("en", "es") else None,
        proposals=proposals,
    )


SPOKEN_NOTE = (
    "\n\n[The author said this aloud; it was transcribed automatically, so names may be "
    "misheard: match them to the story bible. Your reply will be read aloud: keep it to a "
    "few short sentences, no lists or markdown.]"
)

DICTATED_NOTE = (
    "\n\n[Some of this was dictated and transcribed automatically, so names may be "
    "misheard: match them to the story bible.]"
)


async def run_turn(
    session: AsyncSession,
    client: OpenRouterClient,
    *,
    project_id: int,
    session_log_id: int,
    user_text: str,
    channel: str = "text",
    dictated: bool = False,
) -> tuple[BrainstormReply, ChatResult]:
    if channel == "voice":
        prompt_text = user_text + SPOKEN_NOTE
    else:
        prompt_text = user_text + DICTATED_NOTE if dictated else user_text
    messages = await build_messages(session, project_id, session_log_id, prompt_text)
    result = await client.chat(
        session,
        mode="live_chat",
        messages=messages,
        task="voice_brainstorm" if channel == "voice" else "brainstorm",
        project_id=project_id,
        session_log_id=session_log_id,
        response_format=response_format(),
    )
    reply = parse_reply(result.content)
    if reply.language is None:
        reply.language = guess_language(reply.reply)
    return reply, result


_SPANISH = (
    "que el la los las de del y es por para con una un no se lo su pero como más muy "
    "está estoy tiene hay sí también porque cuando donde qué cómo"
)
_ENGLISH = (
    "the and is are you to of that it in for with this was but not have what how "
    "when where do does can could would should"
)
_SPANISH_WORDS = frozenset(_SPANISH.split())
_ENGLISH_WORDS = frozenset(_ENGLISH.split())


def guess_language(text: str) -> Literal["en", "es"] | None:
    """Rough guess between English and Spanish from common words and Spanish marks."""
    words = re.findall(r"[\wáéíóúñü]+", text.lower())
    spanish = sum(w in _SPANISH_WORDS for w in words) + 2 * sum(c in "ñ¿¡" for c in text)
    english = sum(w in _ENGLISH_WORDS for w in words)
    if spanish == english:
        return None
    return "es" if spanish > english else "en"


TITLE_LENGTH = 60


async def add_reply(
    session: AsyncSession, log: SessionLog, reply: BrainstormReply, *, channel: str = "text"
) -> tuple[SessionMessage, list[Proposal]]:
    """Add the assistant's message and its proposals to the session. The caller commits."""
    message = SessionMessage(
        session_log_id=log.id,
        role="assistant",
        content=reply.reply or ("Here is a proposal." if reply.proposals else "…"),
        channel=channel,
        language=reply.language or "",
    )
    session.add(message)
    await session.flush()
    proposals = [
        Proposal(
            project_id=log.project_id,
            session_log_id=log.id,
            message_id=message.id,
            summary=draft.summary,
            operations=[op.model_dump(exclude_none=True) for op in draft.operations],
        )
        for draft in reply.proposals
    ]
    session.add_all(proposals)
    await session.flush()
    return message, proposals


async def take_turn(
    session: AsyncSession,
    client: OpenRouterClient,
    log: SessionLog,
    text: str,
    *,
    channel: str = "text",
    language: str = "",
    dictated: bool = False,
) -> TurnResult:
    """Run one turn and save it: both messages, any proposals, the session title.

    Raises OpenRouterError (nothing saved but the UsageRecord the caller may commit).
    `language` is what the author spoke, when known (voice).
    """
    reply, result = await run_turn(
        session,
        client,
        project_id=log.project_id,
        session_log_id=log.id,
        user_text=text,
        channel=channel,
        dictated=dictated,
    )

    user_message = SessionMessage(
        session_log_id=log.id,
        role="user",
        content=text,
        channel=channel,
        language=language or guess_language(text) or "",
    )
    session.add(user_message)
    assistant_message, proposals = await add_reply(session, log, reply, channel=channel)
    if not log.title:
        log.title = text if len(text) <= TITLE_LENGTH else text[: TITLE_LENGTH - 1] + "…"
    if channel == "voice":
        log.channel = "voice"
        log.transcript = f"{log.transcript}\n{text}".strip()
    log.updated_at = datetime.now(UTC)
    await session.commit()
    for obj in (user_message, assistant_message, *proposals):
        await session.refresh(obj)

    return TurnResult(
        user_message=MessageRead.model_validate(user_message),
        assistant_message=MessageRead.model_validate(assistant_message),
        proposals=[ProposalRead.model_validate(p) for p in proposals],
        model=result.model,
        cost_usd=result.usage.cost_usd,
    )
