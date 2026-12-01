"""Usage and costs: every external call is a UsageRecord; these routes add them up."""

from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Query
from sqlalchemy import cast, func, select
from sqlalchemy.types import Date

from app.api.deps import SessionDep, get_or_404
from app.api.voice import DeepgramDep
from app.models import SessionLog, UsageRecord
from app.schemas.usage import (
    CostGroup,
    DayCost,
    DeepgramCheck,
    DeepgramRecorded,
    DeepgramReported,
    SessionCost,
    SessionCostRead,
    UsageRecordRead,
    UsageSummary,
)
from app.services.deepgram import DeepgramError

router = APIRouter(prefix="/api", tags=["usage"])

TOTAL = func.coalesce(func.sum(UsageRecord.cost_usd), 0)


def _filtered[Q](query: Q, since: datetime | None, project_id: int | None) -> Q:
    """Limit a select on usage_records to the period and project."""
    q: Any = query
    if since is not None:
        q = q.where(UsageRecord.created_at >= since)
    if project_id is not None:
        q = q.where(UsageRecord.project_id == project_id)
    return q  # type: ignore[no-any-return]


@router.get("/usage", response_model=UsageSummary)
async def usage_summary(
    session: SessionDep,
    days: Annotated[int, Query(ge=0, le=3650)] = 30,
    project_id: int | None = None,
) -> UsageSummary:
    """Totals for the last `days` days (0: all time), optionally for one project."""
    since = datetime.now(UTC) - timedelta(days=days) if days else None

    async def grouped(column: Any) -> list[CostGroup]:
        query = _filtered(
            select(column, TOTAL, func.count()).group_by(column).order_by(TOTAL.desc()),
            since,
            project_id,
        )
        return [
            CostGroup(key=str(key or "—"), cost_usd=Decimal(cost), calls=calls)
            for key, cost, calls in await session.execute(query)
        ]

    total, calls = (
        await session.execute(_filtered(select(TOTAL, func.count()), since, project_id))
    ).one()
    day = cast(func.timezone("UTC", UsageRecord.created_at), Date)
    by_day = [
        DayCost(day=d, cost_usd=Decimal(cost))
        for d, cost in await session.execute(
            _filtered(select(day, TOTAL).group_by(day).order_by(day), since, project_id)
        )
    ]
    session_rows = await session.execute(
        _filtered(
            select(
                SessionLog.id,
                SessionLog.project_id,
                SessionLog.title,
                SessionLog.channel,
                TOTAL,
                func.count(),
            )
            .join(SessionLog, SessionLog.id == UsageRecord.session_log_id)
            .group_by(SessionLog.id)
            .order_by(TOTAL.desc())
            .limit(10),
            since,
            project_id,
        )
    )
    recent = await session.scalars(
        _filtered(select(UsageRecord), since, project_id)
        .order_by(UsageRecord.created_at.desc(), UsageRecord.id.desc())
        .limit(25)
    )
    return UsageSummary(
        days=days or None,
        project_id=project_id,
        total_usd=Decimal(total),
        calls=calls,
        by_service=await grouped(UsageRecord.service),
        by_mode=await grouped(UsageRecord.mode),
        by_model=await grouped(UsageRecord.model),
        by_task=await grouped(UsageRecord.task),
        by_day=by_day,
        top_sessions=[
            SessionCost(
                session_id=sid,
                project_id=pid,
                title=title or "Untitled session",
                channel=channel,
                cost_usd=Decimal(cost),
                calls=n,
            )
            for sid, pid, title, channel, cost, n in session_rows
        ],
        recent=[UsageRecordRead.model_validate(r) for r in recent],
    )


@router.get("/sessions/{session_id}/cost", response_model=SessionCostRead)
async def session_cost(session_id: int, session: SessionDep) -> SessionCostRead:
    await get_or_404(session, SessionLog, session_id)
    cost, calls = (
        await session.execute(
            select(TOTAL, func.count()).where(UsageRecord.session_log_id == session_id)
        )
    ).one()
    return SessionCostRead(session_id=session_id, cost_usd=Decimal(cost), calls=calls)


MICRO = Decimal("0.000001")


@router.get("/usage/deepgram", response_model=DeepgramCheck)
async def deepgram_check(
    session: SessionDep,
    deepgram: DeepgramDep,
    days: Annotated[int, Query(ge=1, le=366)] = 30,
) -> DeepgramCheck:
    """Compare what the app recorded for Deepgram with Deepgram's own report.

    Covers whole UTC days: today and the `days - 1` days before it.
    """
    end = datetime.now(UTC).date()
    start = end - timedelta(days=days - 1)
    since = datetime.combine(start, time(), tzinfo=UTC)
    seconds, characters, cost, calls = (
        await session.execute(
            select(
                func.coalesce(func.sum(UsageRecord.audio_seconds), 0),
                func.coalesce(func.sum(UsageRecord.characters), 0),
                TOTAL,
                func.count(),
            ).where(UsageRecord.service == "deepgram", UsageRecord.created_at >= since)
        )
    ).one()
    settings = deepgram.settings
    per_minute = Decimal(str(settings.deepgram_stt_cost_per_minute))
    per_1k = Decimal(str(settings.deepgram_tts_cost_per_1k_chars))

    reported = reported_error = estimated = billed = billed_error = None
    try:
        report = await deepgram.usage_report(start, end)
        minutes = Decimal(str(report.stt_seconds)) / 60
        reported = DeepgramReported(
            stt_minutes=minutes.quantize(Decimal("0.01")),
            tts_characters=report.tts_characters,
            requests=report.requests,
        )
        estimated = (minutes * per_minute + per_1k * report.tts_characters / 1000).quantize(MICRO)
    except DeepgramError as exc:
        reported_error = str(exc)
    if reported is not None:
        try:
            billed = (await deepgram.billing_report(start, end)).quantize(MICRO)
        except DeepgramError as exc:
            billed_error = str(exc)
            if "billing:read" in billed_error or "(403)" in billed_error:
                billed_error = (
                    "Billed dollars need a Deepgram key with the billing:read scope "
                    "(an Admin or Owner key)."
                )

    return DeepgramCheck(
        start=start,
        end=end,
        recorded=DeepgramRecorded(
            stt_minutes=(Decimal(str(seconds)) / 60).quantize(Decimal("0.01")),
            tts_characters=int(Decimal(str(characters))),
            calls=calls,
            cost_usd=Decimal(cost),
        ),
        reported=reported,
        reported_error=reported_error,
        estimated_usd=estimated,
        billed_usd=billed,
        billed_error=billed_error,
        stt_cost_per_minute=per_minute,
        tts_cost_per_1k_chars=per_1k,
    )
