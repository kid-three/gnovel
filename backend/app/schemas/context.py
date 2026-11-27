from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ContextDocumentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    project_id: int
    filename: str
    content_type: str
    size_bytes: int
    created_at: datetime


class ContextDocumentRead(ContextDocumentSummary):
    text: str
