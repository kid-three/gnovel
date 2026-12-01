from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class CostGroup(BaseModel):
    key: str
    cost_usd: Decimal
    calls: int


class DayCost(BaseModel):
    day: date
    cost_usd: Decimal


class SessionCost(BaseModel):
    session_id: int
    project_id: int
    title: str
    channel: str
    cost_usd: Decimal
    calls: int


class UsageRecordRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    project_id: int | None
    session_log_id: int | None
    service: str
    mode: str | None
    model: str | None
    task: str | None
    input_tokens: int | None
    output_tokens: int | None
    audio_seconds: Decimal | None
    characters: int | None
    images: int | None
    cost_usd: Decimal


class UsageSummary(BaseModel):
    days: int | None
    project_id: int | None
    total_usd: Decimal
    calls: int
    by_service: list[CostGroup]
    by_mode: list[CostGroup]
    by_model: list[CostGroup]
    by_task: list[CostGroup]
    by_day: list[DayCost]
    top_sessions: list[SessionCost]
    recent: list[UsageRecordRead]


class SessionCostRead(BaseModel):
    session_id: int
    cost_usd: Decimal
    calls: int
