"""OpenRouter chat completions. Every call records a UsageRecord.

Callers name a mode (live_chat, deep_reasoning, utility, image), never a model: the model
is the one the author picked in the app for that mode, from the options in config.
Image models (mode "image") draw storyboard frames: one synchronous call, no polling.
"""

import asyncio
import base64
import binascii
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.models import UsageRecord
from app.services.model_choice import Mode, active_model
from app.services.usage import record_usage

logger = logging.getLogger(__name__)

ChatMessage = dict[str, str]
TRANSIENT_STATUS = frozenset({408, 429, 500, 502, 503, 504})
RETRY_DELAY_SECONDS = 3.0


class OpenRouterError(Exception):
    """The call failed. The message is safe to show the user (it never holds the key)."""


class OpenRouterNotConfigured(OpenRouterError):
    pass


@dataclass
class ChatResult:
    content: str
    model: str
    usage: UsageRecord


@dataclass
class ImageResult:
    data: bytes
    content_type: str  # e.g. image/jpeg
    usage: UsageRecord

    @property
    def extension(self) -> str:
        return {"image/jpeg": "jpg", "image/webp": "webp"}.get(self.content_type, "png")


def _decode_data_url(url: str) -> tuple[bytes, str]:
    """Split a data:image/...;base64,... URL into bytes and content type."""
    head, sep, payload = url.partition(",")
    if not sep or not head.startswith("data:") or ";base64" not in head:
        raise OpenRouterError("OpenRouter returned an image in an unexpected format")
    try:
        data = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise OpenRouterError("OpenRouter returned an unreadable image") from exc
    return data, head[5:].split(";", 1)[0] or "image/png"


class OpenRouterClient:
    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ):
        self._settings = settings
        self._transport = transport  # Tests pass an httpx.MockTransport.
        self._sleep = sleep

    @property
    def settings(self) -> Settings:
        return self._settings

    async def chat(
        self,
        session: AsyncSession,
        *,
        mode: Mode,
        messages: list[ChatMessage],
        task: str,
        project_id: int | None = None,
        session_log_id: int | None = None,
        response_format: dict[str, Any] | None = None,
    ) -> ChatResult:
        key, model = await self._key_and_model(session, mode)
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "usage": {"include": True},  # Ask OpenRouter to report the cost in USD.
        }
        if response_format is not None:
            body["response_format"] = response_format

        data = await self._post("/chat/completions", key, body)

        usage = data.get("usage") or {}
        cost = usage.get("cost")
        if cost is None:
            logger.warning("OpenRouter response had no cost; recording 0 for %s", model)
        record = await record_usage(
            session,
            service="openrouter",
            mode=mode,
            model=str(data.get("model") or model),
            task=task,
            project_id=project_id,
            session_log_id=session_log_id,
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
            cost_usd=Decimal(str(cost or 0)),
        )

        try:
            content = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise OpenRouterError("OpenRouter returned no message") from exc
        return ChatResult(content=content, model=record.model or model, usage=record)

    async def generate_image(
        self,
        session: AsyncSession,
        *,
        prompt: str,
        aspect_ratio: str = "4:3",
        input_image: bytes | None = None,
        project_id: int | None = None,
        task: str = "panel_image",
    ) -> ImageResult:
        """Draw one image with the image mode's model, optionally from a reference image."""
        key, model = await self._key_and_model(session, "image")
        content: str | list[dict[str, Any]] = prompt
        if input_image is not None:
            mime = "image/png" if input_image.startswith(b"\x89PNG") else "image/jpeg"
            encoded = base64.b64encode(input_image).decode()
            content = [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}},
            ]
        body: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": content}],
            "modalities": ["image", "text"],
            "image_config": {"aspect_ratio": aspect_ratio},
            "usage": {"include": True},
        }
        data = await self._post("/chat/completions", key, body)

        usage = data.get("usage") or {}
        cost = usage.get("cost")
        if cost is None:
            logger.warning("OpenRouter response had no cost; recording 0 for %s", model)
        try:
            message = data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise OpenRouterError("OpenRouter returned no message") from exc
        images = message.get("images") or []
        # Record the call before checking for an image: a reply without one is still billed.
        record = await record_usage(
            session,
            service="openrouter",
            mode="image",
            model=str(data.get("model") or model),
            task=task,
            project_id=project_id,
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
            images=1 if images else 0,
            cost_usd=Decimal(str(cost or 0)),
        )
        if not images:
            said = (message.get("content") or "").strip()
            hint = f": {said[:200]}" if said else ""
            raise OpenRouterError(f"The image model drew nothing{hint}")
        try:
            url = images[0]["image_url"]["url"]
        except (KeyError, TypeError) as exc:
            raise OpenRouterError("OpenRouter returned an image without data") from exc
        image_bytes, content_type = _decode_data_url(str(url))
        return ImageResult(data=image_bytes, content_type=content_type, usage=record)

    async def configured_for(self, session: AsyncSession, mode: Mode) -> bool:
        key = self._settings.openrouter_api_key
        has_key = key is not None and bool(key.get_secret_value())
        return has_key and bool(await active_model(session, self._settings, mode))

    async def _key_and_model(self, session: AsyncSession, mode: Mode) -> tuple[str, str]:
        key = self._settings.openrouter_api_key
        model = await active_model(session, self._settings, mode)
        if key is None or not key.get_secret_value():
            raise OpenRouterNotConfigured("OpenRouter API key is not set (OPENROUTER_API_KEY)")
        if not model:
            raise OpenRouterNotConfigured(
                f"No OpenRouter model set for mode {mode} (OPENROUTER_MODEL_{mode.upper()})"
            )
        return key.get_secret_value(), model

    async def _post(self, path: str, key: str, body: dict[str, Any]) -> dict[str, Any]:
        """POST with one retry for transient failures (rate limits, upstream errors)."""
        try:
            return await self._post_once(path, key, body)
        except _TransientError as exc:
            logger.warning("OpenRouter call failed (%s); retrying once", exc)
            await self._sleep(RETRY_DELAY_SECONDS)
            try:
                return await self._post_once(path, key, body)
            except _TransientError as again:
                raise OpenRouterError(str(again)) from again

    async def _post_once(self, path: str, key: str, body: dict[str, Any]) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {key}",
            "X-Title": "Graphic Novel Studio",
        }
        try:
            async with httpx.AsyncClient(
                base_url=self._settings.openrouter_base_url,
                timeout=self._settings.openrouter_timeout_seconds,
                transport=self._transport,
            ) as http:
                response = await http.post(path, json=body, headers=headers)
        except httpx.TimeoutException as exc:
            raise OpenRouterError("OpenRouter timed out") from exc
        except httpx.HTTPError as exc:
            raise _TransientError(f"Could not reach OpenRouter: {type(exc).__name__}") from exc

        try:
            data: dict[str, Any] = response.json()
        except ValueError:
            data = {}
        error = data.get("error")
        if response.is_error or error:
            message = error.get("message") if isinstance(error, dict) else None
            raw = (error.get("metadata") or {}).get("raw") if isinstance(error, dict) else None
            code = error.get("code") if isinstance(error, dict) else None
            status_code = code if isinstance(code, int) else response.status_code
            detail = message or response.reason_phrase
            if raw:  # The provider's own message says what was wrong.
                detail = f"{detail}: {_provider_message(raw)}"
            text = f"OpenRouter error ({status_code}): {detail}"
            transient = status_code in TRANSIENT_STATUS or (
                message == "Provider returned error" and not raw
            )
            raise _TransientError(text) if transient else OpenRouterError(text)
        return data


class _TransientError(OpenRouterError):
    """Worth one retry: rate limit, upstream outage, a provider error with no detail."""


def _provider_message(raw: object) -> str:
    """The message inside a provider's raw error (often JSON), shortened."""
    text = str(raw)
    try:
        data = json.loads(text)
        inner = data.get("error", data) if isinstance(data, dict) else data
        if isinstance(inner, dict) and inner.get("message"):
            text = str(inner["message"])
    except ValueError:
        pass
    return text[:300]


def get_openrouter() -> OpenRouterClient:
    """FastAPI dependency; tests override it with a mocked transport."""
    return OpenRouterClient(get_settings())
