"""Text brainstorming: build the prompt, call the live_chat model, parse proposals."""

import json
import logging
import re
from typing import Any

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
    SessionMessage,
    StoryBible,
)
from app.schemas.proposals import BrainstormReply, ProposalDraft
from app.services.openrouter import ChatMessage, ChatResult, OpenRouterClient

logger = logging.getLogger(__name__)

HISTORY_MESSAGES = 30  # Earlier turns sent back to the model.
CONTEXT_CHAR_BUDGET = 60_000  # Uploaded notes included in the prompt, across all documents.

INSTRUCTIONS = """\
You are a story collaborator helping an author brainstorm and structure a graphic novel.
Talk with the author like a sharp, encouraging editor: ask questions, offer options, \
point out gaps. Keep replies short enough to read on a phone.

When the author asks for, or agrees to, a concrete change to the story, put it in \
"proposals". The author accepts or rejects each proposal; nothing changes until they \
accept, so never say a change has been made. Group operations that belong together \
into one proposal with a one-line summary. Do not repeat proposals that are already \
pending or were rejected unless asked. Refer to existing items by the ids in the \
outline below. Only propose what the author wants; most turns need no proposal.

Answer with a single JSON object and nothing else:
{"reply": "<what you say to the author>", "proposals": [{"summary": "...", "operations": [...]}]}

Operation types ("op" field):
- update_project: title?, logline?
- add_chapter: title, summary, scenes? [{title, summary, panels? [{description, dialogue}]}]
- update_chapter: chapter_id, title?, summary?
- add_scene: chapter_id, title, summary, panels? [{description, dialogue}]
- update_scene: scene_id, title?, summary?
- add_panel: scene_id, description, dialogue
- update_panel: panel_id, description?, dialogue?
- upsert_character: name, description (replaces the description of a character with that name)
- upsert_location: name, description
- add_world_rule: rule
- set_style_notes: style_notes (replaces all style notes)
"""


def response_format() -> dict[str, Any]:
    return {
        "type": "json_schema",
        "json_schema": {
            "name": "brainstorm_reply",
            "strict": False,
            "schema": BrainstormReply.model_json_schema(),
        },
    }


async def build_story_context(session: AsyncSession, project_id: int) -> str:
    """The project as the model sees it: outline with ids, story bible, uploaded notes."""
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
                lines.append(f"    Panel {pi} [panel_id={panel.id}]: {text}")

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

    if documents:
        lines.append("\n# Author's notes (uploaded context)")
        per_doc = CONTEXT_CHAR_BUDGET // len(documents)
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
    messages: list[ChatMessage] = [{"role": "system", "content": f"{INSTRUCTIONS}\n{story}"}]
    for message in reversed(history):
        content = message.content
        # Remind the model what it proposed and what the author decided.
        for proposal in proposals.get(message.id, []):
            content += f"\n[Proposal {proposal.status}: {proposal.summary}]"
        messages.append({"role": message.role, "content": content})
    messages.append({"role": "user", "content": user_text})
    return messages


_FENCE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)


def parse_reply(content: str) -> BrainstormReply:
    """Read the model's JSON. Bad proposals are dropped; non-JSON becomes a plain reply."""
    text = content.strip()
    if match := _FENCE.match(text):
        text = match.group(1)
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return BrainstormReply(reply=content.strip())
    if not isinstance(data, dict):
        return BrainstormReply(reply=content.strip())

    proposals: list[ProposalDraft] = []
    for raw in data.get("proposals") or []:
        try:
            proposals.append(ProposalDraft.model_validate(raw))
        except ValidationError as exc:
            logger.warning("Dropped an invalid proposal: %s", exc.errors(include_input=False))
    reply = data.get("reply")
    return BrainstormReply(reply=reply if isinstance(reply, str) else "", proposals=proposals)


async def run_turn(
    session: AsyncSession,
    client: OpenRouterClient,
    *,
    project_id: int,
    session_log_id: int,
    user_text: str,
) -> tuple[BrainstormReply, ChatResult]:
    messages = await build_messages(session, project_id, session_log_id, user_text)
    result = await client.chat(
        session,
        mode="live_chat",
        messages=messages,
        task="brainstorm",
        project_id=project_id,
        response_format=response_format(),
    )
    return parse_reply(result.content), result
