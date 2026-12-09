"""Repair assistant messages saved before parse_reply could find JSON after prose.

Such a message holds the model's raw answer (prose, then the JSON) and lost its proposals.
Repairing sets the content to the reply, fills in the language, and adds the proposals as
pending, so the author can still accept or reject them.

    docker compose exec backend python -m app.services.repair           # preview
    docker compose exec backend python -m app.services.repair --apply   # write
"""

import asyncio
import sys
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_sessionmaker
from app.models import Proposal, SessionLog, SessionMessage
from app.services.brainstorm import parse_reply


@dataclass
class Repair:
    message_id: int
    session_log_id: int
    old_length: int
    new_length: int
    proposals_added: int


async def repair_messages(session: AsyncSession, *, apply: bool) -> list[Repair]:
    """Find (and with apply, fix) assistant messages whose content is the raw JSON answer.
    The caller commits."""
    repairs: list[Repair] = []
    messages = await session.scalars(
        select(SessionMessage).where(SessionMessage.role == "assistant").order_by(SessionMessage.id)
    )
    for message in messages:
        parsed = parse_reply(message.content)
        if not parsed.reply or parsed.reply == message.content.strip():
            continue  # Plain text: nothing embedded.
        has_proposals = await session.scalar(
            select(func.count()).select_from(Proposal).where(Proposal.message_id == message.id)
        )
        add = [] if has_proposals else parsed.proposals
        repairs.append(
            Repair(
                message.id,
                message.session_log_id,
                len(message.content),
                len(parsed.reply),
                len(add),
            )
        )
        if not apply:
            continue
        message.content = parsed.reply
        if parsed.language and not message.language:
            message.language = parsed.language
        log = await session.get(SessionLog, message.session_log_id)
        assert log is not None
        session.add_all(
            Proposal(
                project_id=log.project_id,
                session_log_id=log.id,
                message_id=message.id,
                summary=draft.summary,
                operations=[op.model_dump(exclude_none=True) for op in draft.operations],
            )
            for draft in add
        )
    await session.flush()
    return repairs


async def main(apply: bool) -> None:
    async with get_sessionmaker()() as session:
        repairs = await repair_messages(session, apply=apply)
        for r in repairs:
            print(
                f"message {r.message_id} (session {r.session_log_id}): "
                f"{r.old_length} -> {r.new_length} chars, {r.proposals_added} proposals added"
            )
        if apply:
            await session.commit()
        print(f"{len(repairs)} messages {'repaired' if apply else 'to repair (preview)'}")


if __name__ == "__main__":
    asyncio.run(main(apply="--apply" in sys.argv))
