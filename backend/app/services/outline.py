from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute


async def next_position(
    session: AsyncSession,
    position: InstrumentedAttribute[int],
    parent: InstrumentedAttribute[int],
    parent_id: int,
) -> int:
    """Position for a new item appended at the end of its parent."""
    current = await session.scalar(select(func.max(position)).where(parent == parent_id))
    return 0 if current is None else current + 1
