from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ModelChoice(Base):
    """The OpenRouter model the author picked in the app for one mode.

    No row means the mode uses its default from config (OPENROUTER_MODEL_<MODE>).
    """

    __tablename__ = "model_choices"

    mode: Mapped[str] = mapped_column(String(50), primary_key=True)
    model: Mapped[str] = mapped_column(String(200))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
