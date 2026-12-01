from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field

AspectRatio = Literal["1:1", "4:3", "3:4", "16:9", "9:16", "3:2", "2:3", "21:9", "9:21"]


class ImageVersionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    panel_id: int
    version: int
    status: Literal["queued", "running", "ready", "failed"]
    error: str
    kind: Literal["new", "edit", "continue"]
    prompt: str
    instruction: str
    source_version_id: int | None
    aspect_ratio: str
    model: str
    seed: int | None
    cost_usd: Decimal
    is_approved: bool
    created_at: datetime
    image_path: str = Field(exclude=True)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def image_url(self) -> str | None:
        return f"/media/{self.image_path}" if self.image_path else None


class GenerateImage(BaseModel):
    # Leave empty to have the utility model write the prompt from the panel.
    prompt: str = Field(default="", max_length=4000)
    aspect_ratio: AspectRatio = "4:3"
    # previous_panel: use the nearest earlier approved panel image as a reference.
    reference: Literal["none", "previous_panel"] = "none"


class EditImage(BaseModel):
    instruction: str = Field(min_length=1, max_length=2000)


class ImagePrompt(BaseModel):
    prompt: str


class ApproveResult(BaseModel):
    version: ImageVersionRead
    panel_cost_usd: Decimal


class ApprovedImage(BaseModel):
    panel_id: int
    version_id: int
    image_url: str
