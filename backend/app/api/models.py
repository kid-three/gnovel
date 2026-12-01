"""See and switch the OpenRouter model used for each mode."""

from fastapi import APIRouter, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import SessionDep, SettingsDep
from app.core.config import Settings
from app.schemas.models import ModelChoiceWrite, ModeModels
from app.services.model_choice import (
    MODES,
    Mode,
    ModelNotOffered,
    active_model,
    choose_model,
    default_model,
    model_options,
)

router = APIRouter(prefix="/api/models", tags=["models"])


async def _mode_models(session: AsyncSession, settings: Settings, mode: Mode) -> ModeModels:
    return ModeModels(
        mode=mode,
        active=await active_model(session, settings, mode),
        default=default_model(settings, mode),
        options=model_options(settings, mode),
    )


@router.get("", response_model=list[ModeModels])
async def list_models(session: SessionDep, settings: SettingsDep) -> list[ModeModels]:
    return [await _mode_models(session, settings, mode) for mode in MODES]


@router.put("/{mode}", response_model=ModeModels)
async def set_model(
    mode: Mode, data: ModelChoiceWrite, session: SessionDep, settings: SettingsDep
) -> ModeModels:
    try:
        await choose_model(session, settings, mode, data.model)
    except ModelNotOffered as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return await _mode_models(session, settings, mode)
