from functools import lru_cache
from typing import Annotated

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """App settings, read from environment variables and the backend .env file.

    API keys are SecretStr so they never show up in logs or reprs.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    log_level: str = "info"

    database_url: str = "postgresql+asyncpg://gnovel:gnovel@localhost:5432/gnovel"
    redis_url: str = "redis://localhost:6379/0"

    deepgram_api_key: SecretStr | None = None
    openrouter_api_key: SecretStr | None = None

    deepgram_base_url: str = "https://api.deepgram.com/v1"
    # Project id (console URL or Settings): lets the Usage page read Deepgram's own usage report.
    deepgram_project_id: str | None = None
    deepgram_ws_url: str = "wss://api.deepgram.com/v1"
    deepgram_stt_model: str = "nova-3"
    # "multi" lets the author switch between English and Spanish mid-sentence.
    deepgram_stt_language: str = "multi"
    # Send character and location names as keyterms so Spanish names are heard right.
    deepgram_keyterms: bool = True
    deepgram_tts_model: str = "aura-2-thalia-en"  # Voice for English replies.
    deepgram_tts_model_es: str = "aura-2-celeste-es"  # Voice for Spanish replies.
    # Prices for the UsageRecord (Deepgram does not report cost per call). Check your plan.
    deepgram_stt_cost_per_minute: float = 0.0092
    deepgram_tts_cost_per_1k_chars: float = 0.030

    # Generated images live here; served at /media.
    media_dir: str = "/app/media"

    # Obsidian export: the folder a livesync-bridge syncs with the vault. Empty: export off.
    obsidian_vault_dir: str = ""
    # Where that folder sits in the vault, for [[links]] with full paths.
    obsidian_vault_prefix: str = "Graphic Novel"

    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_timeout_seconds: float = 120.0

    # OpenRouter model per mode. Business logic reads these, never hard-coded IDs.
    openrouter_model_live_chat: str = ""
    openrouter_model_deep_reasoning: str = ""
    openrouter_model_utility: str = ""
    # Storyboard frames. Image models answer in one call (no polling) and report their cost.
    openrouter_model_image: str = "google/gemini-nano-banana-3"

    # Other models the author may switch to in the app, per mode (comma-separated).
    # The model above stays the default; the app stores which one is active.
    openrouter_alternatives_live_chat: Annotated[list[str], NoDecode] = []
    openrouter_alternatives_deep_reasoning: Annotated[list[str], NoDecode] = []
    openrouter_alternatives_utility: Annotated[list[str], NoDecode] = []
    openrouter_alternatives_image: Annotated[list[str], NoDecode] = [
        "google/gemini-3.1-flash-lite-image",
        "google/gemini-2.5-flash-image",
    ]

    # Comma-separated in the environment, e.g. CORS_ORIGINS=http://a,http://b
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]

    @field_validator(
        "cors_origins",
        "openrouter_alternatives_live_chat",
        "openrouter_alternatives_deep_reasoning",
        "openrouter_alternatives_utility",
        "openrouter_alternatives_image",
        mode="before",
    )
    @classmethod
    def _split_comma_separated(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
