from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import UsageRecord


async def record_usage(
    session: AsyncSession,
    *,
    service: str,
    cost_usd: Decimal,
    project_id: int | None = None,
    mode: str | None = None,
    model: str | None = None,
    task: str | None = None,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    audio_seconds: Decimal | None = None,
    images: int | None = None,
    characters: int | None = None,
    session_log_id: int | None = None,
) -> UsageRecord:
    """Add a UsageRecord to the session and flush it. The caller commits."""
    record = UsageRecord(
        service=service,
        cost_usd=cost_usd,
        project_id=project_id,
        mode=mode,
        model=model,
        task=task,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        audio_seconds=audio_seconds,
        images=images,
        characters=characters,
        session_log_id=session_log_id,
    )
    session.add(record)
    await session.flush()
    return record
