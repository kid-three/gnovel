from pydantic import BaseModel, Field

from app.services.model_choice import Mode


class ModeModels(BaseModel):
    mode: Mode
    active: str  # "" when no model is configured for this mode
    default: str
    options: list[str]


class ModelChoiceWrite(BaseModel):
    model: str = Field(min_length=1, max_length=200)
