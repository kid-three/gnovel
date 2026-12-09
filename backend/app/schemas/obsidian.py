from datetime import datetime

from pydantic import BaseModel, Field


class ObsidianStatus(BaseModel):
    available: bool  # False when the server has no vault folder (OBSIDIAN_VAULT_DIR).
    folder: str | None  # Folder name in the vault; None: export off for this project.
    vault_path: str | None  # Where the notes appear in Obsidian, e.g. "Graphic Novel/Huitzil".
    synced_at: datetime | None  # When notes were last written.


class ObsidianSettings(BaseModel):
    folder: str | None = Field(default=None, max_length=120)


class VaultNoteRead(BaseModel):
    path: str
    kind: str  # "my_notes" | "note"
    status: str  # "new" | "imported" | "changed"
    imported_at: datetime | None
    characters: int
    preview: str  # The first words.


class ObsidianImportRequest(BaseModel):
    paths: list[str] = Field(min_length=1)


class ObsidianSyncResult(BaseModel):
    written: list[str]
    unchanged: int
    status: ObsidianStatus
