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
    flux_api_key: SecretStr | None = None

    deepgram_stt_model: str = "nova-3"
    deepgram_tts_model: str = "aura-2-thalia-en"

    flux_base_url: str = "https://api.bfl.ai/v1"
    flux_model: str = "flux-kontext-pro"

    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    openrouter_timeout_seconds: float = 120.0

    # OpenRouter model per mode. Business logic reads these, never hard-coded IDs.
    openrouter_model_live_chat: str = ""
    openrouter_model_deep_reasoning: str = ""
    openrouter_model_utility: str = ""

    # Comma-separated in the environment, e.g. CORS_ORIGINS=http://a,http://b
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_cors_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
