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


class ServiceAmounts(BaseModel):
    stt_minutes: Decimal
    tts_characters: int


class DeepgramReported(ServiceAmounts):
    requests: int


class DeepgramRecorded(ServiceAmounts):
    calls: int
    cost_usd: Decimal


class DeepgramCheck(BaseModel):
    """The app's Deepgram records next to Deepgram's own report for the same days."""

    start: date
    end: date
    recorded: DeepgramRecorded
    reported: DeepgramReported | None  # None when the report could not be read
    reported_error: str | None
    estimated_usd: Decimal | None  # Deepgram's amounts at the prices in .env
    billed_usd: Decimal | None  # Needs a key with the billing:read scope
    billed_error: str | None
    stt_cost_per_minute: Decimal
    tts_cost_per_1k_chars: Decimal
