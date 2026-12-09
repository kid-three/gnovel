from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.proposals import ProposalRead


class SessionCreate(BaseModel):
    title: str = Field(default="", max_length=200)


class SessionSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    channel: Literal["text", "voice", "review", "import", "translate", "obsidian"]
    title: str
    started_at: datetime
    ended_at: datetime | None


class MessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    role: Literal["user", "assistant"]
    content: str
    language: str  # "en", "es" or ""
    channel: Literal["text", "voice"]
    created_at: datetime


class SessionDetail(SessionSummary):
    messages: list[MessageRead]
    proposals: list[ProposalRead]


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=10_000)
    # Some of it was dictated (mic in the message box): names may be misheard.
    dictated: bool = False


class TurnResult(BaseModel):
    """One brainstorming turn: what the author said, the reply, and any proposals."""

    user_message: MessageRead
    assistant_message: MessageRead
    proposals: list[ProposalRead]
    model: str
    cost_usd: Decimal
