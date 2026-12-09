"""Long tasks for the deep_reasoning model: review a chapter, import the author's existing
writing, translate a chapter's dialogue to English.

Each task is a session: the request is the user message, the result arrives (from the
worker) as the assistant message with proposals the author accepts or rejects.
"""

import logging
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Chapter, ContextDocument, SessionLog, SessionMessage
from app.schemas.proposals import BrainstormReply
from app.services.brainstorm import (
    REPLY_FORMAT,
    add_reply,
    build_story_context,
    parse_reply,
    response_format,
)
from app.services.openrouter import OpenRouterClient, OpenRouterError

logger = logging.getLogger(__name__)

TaskKind = Literal["review", "import", "translate", "obsidian"]
IMPORT_CHAR_BUDGET = 400_000  # The author's writing sent for an import (~100k tokens).

COMMON = """\
You work on a graphic novel with its author. The story is set in Mexico: names of \
characters and places are Spanish and are never translated. Characters' dialogue is in \
Mexican Spanish. Write your reply in English (the author's working language) unless the \
request is in Spanish. Changes to the story are proposals the author accepts or rejects; \
refer to existing items by the ids in the outline."""

REVIEW = """\
Act as a senior graphic novel editor reviewing one chapter. Look at: structure and \
pacing; each scene's purpose; character consistency with the story bible; continuity \
with earlier chapters; panel flow and visual storytelling (one drawable moment per \
panel, clear staging); dialogue (natural Mexican Spanish, short enough for speech \
balloons). In "reply", give a concise review (under 400 words): what works, the main \
problems, and suggestions. Put up to five concrete fixes in "proposals", most important \
first."""

IMPORT = """\
The author is bringing existing writing (drafts, notes, outlines, scripts) into the \
project. Turn it into the project's structure without losing their work:
1. One proposal for the story bible: upsert_character and upsert_location for everyone \
and everywhere that matters (with visual descriptions where the text gives them), \
add_world_rule, and set_style_notes if the art style is described.
2. One proposal per chapter: add_chapter with its scenes and, where the text is detailed \
enough, panels: description (art direction, in English) and dialogue (the author's \
Spanish dialogue, copied verbatim).
Do not invent plot the writing does not contain; where something is missing, say so in \
a summary as "[TODO: ...]". Skip what is already in the outline or the story bible. In \
"reply", summarise what you found and list open questions."""

OBSIDIAN = """\
The author wrote these notes in their Obsidian vault: research, ideas, and instructions \
to you. Bring them into the project:
- Do what the notes ask (for example "integrate these into the novel", "tie X to Y"), as \
proposals, as far as the story so far allows. Creative liberties the author allows are \
yours to take, but say what you chose.
- Research and lore become story bible changes: upsert_character, upsert_location, \
add_world_rule. Keep the author's facts; summarise rather than copy long passages.
- Where a note says something is undecided or "to be expanded", record only what is \
decided and ask about the rest in "reply". Do not invent plot.
- Skip what is already in the outline or the story bible.
In "reply", summarise what you took from each note, what you proposed, and your \
questions."""

TRANSLATE = """\
Translate the dialogue of every panel in the chapter into English for the English \
edition. Write natural, idiomatic English that keeps each character's voice, register \
and Mexican flavour; keep names of people and places in Spanish; keep a Mexican word \
when an English reader can follow it from context (for example mija, güey) and translate \
it otherwise; keep each line about as short as the original so it fits the same \
balloon; keep speaker labels and line breaks. Make one proposal per scene with \
update_panel operations that set only dialogue_en. Skip panels without dialogue. In \
"reply", note any difficult choices (slang, wordplay, double meanings)."""


async def start(session: AsyncSession, project_id: int, kind: TaskKind, request: str) -> SessionLog:
    """Create the task's session with the request as its first message. The caller commits."""
    log = SessionLog(project_id=project_id, channel=kind, title=request[:200])
    session.add(log)
    await session.flush()
    session.add(SessionMessage(session_log_id=log.id, role="user", content=request))
    await session.flush()
    return log


async def _task_messages(
    session: AsyncSession,
    log: SessionLog,
    kind: TaskKind,
    target_id: int | None,
    document_ids: list[int] | None,
) -> tuple[str, str]:
    """System prompt and user message for the task."""
    if kind == "obsidian":
        # The notes are the session's first message, so the author sees what was sent.
        request = await session.scalar(
            select(SessionMessage.content)
            .where(SessionMessage.session_log_id == log.id, SessionMessage.role == "user")
            .order_by(SessionMessage.id)
        )
        story = await build_story_context(session, log.project_id, notes_budget=0)
        return f"{COMMON}\n\n{OBSIDIAN}\n\n{REPLY_FORMAT}\n{story}", request or ""

    if kind == "import":
        story = await build_story_context(session, log.project_id, notes_budget=0)
        query = select(ContextDocument).where(ContextDocument.project_id == log.project_id)
        if document_ids:
            query = query.where(ContextDocument.id.in_(document_ids))
        documents = list(await session.scalars(query.order_by(ContextDocument.id)))
        if not documents:
            raise ValueError("There are no uploaded documents to import")
        per_doc = IMPORT_CHAR_BUDGET // len(documents)
        writing = "\n\n".join(
            f"## {doc.filename}\n{doc.text[:per_doc]}"
            + ("\n[…truncated]" if len(doc.text) > per_doc else "")
            for doc in documents
        )
        return (
            f"{COMMON}\n\n{IMPORT}\n\n{REPLY_FORMAT}\n{story}",
            f"Import this writing:\n\n{writing}",
        )

    chapter = await session.get(Chapter, target_id)
    if chapter is None or chapter.project_id != log.project_id:
        raise ValueError("The chapter no longer exists")
    instructions = REVIEW if kind == "review" else TRANSLATE
    # The review benefits from the notes; translation only needs the outline and bible.
    story = await build_story_context(
        session, log.project_id, notes_budget=60_000 if kind == "review" else 0
    )
    verb = "Review" if kind == "review" else "Translate the dialogue of"
    return (
        f"{COMMON}\n\n{instructions}\n\n{REPLY_FORMAT}\n{story}",
        f"{verb} chapter_id={chapter.id} ({chapter.title}).",
    )


async def run(
    session: AsyncSession,
    openrouter: OpenRouterClient,
    log_id: int,
    kind: TaskKind,
    target_id: int | None = None,
    document_ids: list[int] | None = None,
) -> SessionMessage:
    """Run the task and save its result (or the failure) as the assistant message."""
    log = await session.get(SessionLog, log_id)
    if log is None:
        raise ValueError(f"Session {log_id} not found")
    try:
        system, user = await _task_messages(session, log, kind, target_id, document_ids)
        result = await openrouter.chat(
            session,
            mode="deep_reasoning",
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            task={
                "review": "chapter_review",
                "import": "import_notes",
                "obsidian": "obsidian_import",
            }.get(kind, "translation"),
            project_id=log.project_id,
            session_log_id=log.id,
            response_format=response_format(),
        )
        reply = parse_reply(result.content)
    except (OpenRouterError, ValueError) as exc:
        logger.warning("Task %s for session %s failed: %s", kind, log_id, exc)
        await session.commit()  # Keep the UsageRecord of a failed call.
        reply = BrainstormReply(reply=f"Sorry, this task failed: {exc}")
    message, _ = await add_reply(session, log, reply)
    await session.commit()
    return message
