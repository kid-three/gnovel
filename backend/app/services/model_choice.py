"""Which OpenRouter model each mode uses.

Each mode has a default (OPENROUTER_MODEL_<MODE>) and optional alternatives
(OPENROUTER_ALTERNATIVES_<MODE>), all from config. The author picks one in the app;
the pick is stored in model_choices. A stored pick that is no longer offered by
config is ignored, so the mode falls back to its default.
"""

from typing import Literal, get_args

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models import ModelChoice

Mode = Literal["live_chat", "deep_reasoning", "utility", "image"]
MODES: tuple[Mode, ...] = get_args(Mode)


class ModelNotOffered(ValueError):
    pass


def default_model(settings: Settings, mode: Mode) -> str:
    model: str = getattr(settings, f"openrouter_model_{mode}")
    return model


def model_options(settings: Settings, mode: Mode) -> list[str]:
    """The default first, then the alternatives, without blanks or repeats."""
    alternatives: list[str] = getattr(settings, f"openrouter_alternatives_{mode}")
    options: list[str] = []
    for model in [default_model(settings, mode), *alternatives]:
        if model and model not in options:
            options.append(model)
    return options


async def active_model(session: AsyncSession, settings: Settings, mode: Mode) -> str:
    """The model to call for this mode; "" when none is configured."""
    choice = await session.get(ModelChoice, mode)
    if choice is not None and choice.model in model_options(settings, mode):
        return choice.model
    return default_model(settings, mode)


async def choose_model(session: AsyncSession, settings: Settings, mode: Mode, model: str) -> None:
    if model not in model_options(settings, mode):
        raise ModelNotOffered(f"{model} is not offered for {mode}")
    stmt = (
        insert(ModelChoice)
        .values(mode=mode, model=model)
        .on_conflict_do_update(
            index_elements=[ModelChoice.mode], set_={"model": model, "updated_at": func.now()}
        )
    )
    await session.execute(stmt)
    await session.commit()
