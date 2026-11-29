"""Accept or reject a proposal. Accepting applies its operations to the story."""

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.api.deps import SessionDep
from app.models import Proposal, SessionLog
from app.schemas.proposals import ProposalRead
from app.services.proposals import ProposalConflict, apply_operations

router = APIRouter(prefix="/api/proposals", tags=["proposals"])


async def _pending(session: SessionDep, proposal_id: int) -> Proposal:
    # Lock the row so a double tap cannot apply the same proposal twice.
    proposal = await session.scalar(
        select(Proposal).where(Proposal.id == proposal_id).with_for_update()
    )
    if proposal is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Proposal {proposal_id} not found")
    if proposal.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, f"Proposal is already {proposal.status}")
    return proposal


@router.post("/{proposal_id}/accept", response_model=ProposalRead)
async def accept_proposal(proposal_id: int, session: SessionDep) -> Proposal:
    proposal = await _pending(session, proposal_id)
    try:
        await apply_operations(session, proposal.project_id, proposal.operations)
    except ProposalConflict as exc:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc

    now = datetime.now(UTC)
    proposal.status = "accepted"
    proposal.resolved_at = now
    log = await session.get(SessionLog, proposal.session_log_id)
    assert log is not None
    log.changes = [
        *log.changes,
        {
            "proposal_id": proposal.id,
            "summary": proposal.summary,
            "operations": proposal.operations,
            "accepted_at": now.isoformat(),
        },
    ]
    await session.commit()
    await session.refresh(proposal)
    return proposal


@router.post("/{proposal_id}/reject", response_model=ProposalRead)
async def reject_proposal(proposal_id: int, session: SessionDep) -> Proposal:
    proposal = await _pending(session, proposal_id)
    proposal.status = "rejected"
    proposal.resolved_at = datetime.now(UTC)
    await session.commit()
    await session.refresh(proposal)
    return proposal
