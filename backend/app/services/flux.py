"""Flux Kontext (Black Forest Labs): generate a panel image from text, or edit one.

The API is asynchronous: submit a request, poll its polling_url until it is Ready, then
download the sample (a short-lived signed URL). Every finished image records a UsageRecord.
"""

import asyncio
import base64
import logging
import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.models import UsageRecord
from app.services.usage import record_usage

logger = logging.getLogger(__name__)

ASPECT_RATIOS = ("1:1", "4:3", "3:4", "16:9", "9:16", "3:2", "2:3", "21:9", "9:21")
FAILED_STATUSES = {"Error", "Failed", "Request Moderated", "Content Moderated", "Task not found"}
# A host that does not answer fails in 15 s, not the full read timeout.
TIMEOUT = httpx.Timeout(60.0, connect=15.0)


class FluxError(Exception):
    """The request failed. The message is safe to show the user (it never holds the key)."""


class FluxNotConfigured(FluxError):
    pass


@dataclass
class FluxImage:
    data: bytes
    content_type: str
    seed: int | None
    usage: UsageRecord


class FluxClient:
    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Any = asyncio.sleep,
    ):
        self._settings = settings
        self._transport = transport  # Tests pass an httpx.MockTransport.
        self._sleep = sleep

    @property
    def configured(self) -> bool:
        key = self._settings.flux_api_key
        return key is not None and bool(key.get_secret_value())

    def _key(self) -> str:
        key = self._settings.flux_api_key
        if key is None or not key.get_secret_value():
            raise FluxNotConfigured("Flux API key is not set (FLUX_API_KEY)")
        return key.get_secret_value()

    async def generate(
        self,
        session: AsyncSession,
        *,
        prompt: str,
        aspect_ratio: str,
        input_image: bytes | None = None,
        seed: int | None = None,
        project_id: int | None = None,
        task: str = "panel_image",
    ) -> FluxImage:
        """Generate (or, with input_image, edit) one image. The caller commits."""
        key = self._key()
        body: dict[str, Any] = {
            "prompt": prompt,
            "aspect_ratio": aspect_ratio,
            "output_format": "png",
            "safety_tolerance": 2,
        }
        if input_image is not None:
            body["input_image"] = base64.b64encode(input_image).decode()
        if seed is not None:
            body["seed"] = seed
        headers = {"x-key": key, "accept": "application/json"}
        model = self._settings.flux_model

        step = "sending the request"
        try:
            async with httpx.AsyncClient(
                base_url=self._settings.flux_base_url, timeout=TIMEOUT, transport=self._transport
            ) as http:
                submitted = _json(await http.post(f"/{model}", json=body, headers=headers))
                polling_url = submitted.get("polling_url")
                if not polling_url:
                    raise FluxError("Flux did not return a polling URL")
                step = "waiting for the image"
                result = await self._wait(
                    http, str(polling_url), str(submitted.get("id") or ""), headers
                )
                sample = (result.get("result") or {}).get("sample")
                if not sample:
                    raise FluxError("Flux returned no image")
                step = "downloading the image"
                download = await http.get(str(sample))
                if download.is_error:
                    raise FluxError(f"Could not download the image ({download.status_code})")
        except httpx.TimeoutException as exc:
            logger.warning("Flux timed out while %s: %r", step, exc)
            raise FluxError(f"Flux timed out while {step}") from exc
        except httpx.HTTPError as exc:
            logger.warning("Flux failed while %s: %r", step, exc)
            raise FluxError(f"Could not reach Flux while {step}: {type(exc).__name__}") from exc

        # BFL reports cost in credits (1 credit = $0.01) on newer accounts.
        credits = submitted.get("cost")
        cost = (
            Decimal(str(credits)) / 100
            if isinstance(credits, int | float)
            else Decimal(str(self._settings.flux_cost_per_image_usd))
        )
        usage = await record_usage(
            session,
            service="flux",
            mode="image",
            model=model,
            task=task,
            project_id=project_id,
            images=1,
            cost_usd=cost,
        )
        seed_used = (result.get("result") or {}).get("seed")
        return FluxImage(
            data=download.content,
            content_type=download.headers.get("content-type", "image/png"),
            seed=seed_used if isinstance(seed_used, int) else seed,
            usage=usage,
        )

    async def _wait(
        self, http: httpx.AsyncClient, polling_url: str, request_id: str, headers: dict[str, str]
    ) -> dict[str, Any]:
        """Poll until Ready. BFL says to use the polling_url it returns; if that host cannot be
        reached, fall back to get_result on the main API host (seen live: polling timed out)."""
        logger.info("Flux polling %s", httpx.URL(polling_url).host)
        fallback = f"{self._settings.flux_base_url}/get_result?id={request_id}"
        deadline = time.monotonic() + self._settings.flux_timeout_seconds
        while True:
            try:
                response = await http.get(polling_url, headers=headers)
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                if not request_id or polling_url == fallback:
                    raise
                logger.warning(
                    "Flux polling host %s unreachable (%r); using %s",
                    httpx.URL(polling_url).host,
                    exc,
                    fallback,
                )
                polling_url = fallback
                continue
            data = _json(response)
            status = data.get("status")
            if status == "Ready":
                return data
            if status in FAILED_STATUSES:
                if "Moderated" in str(status):
                    raise FluxError(
                        "Flux refused this image (content moderation). Try rewording the prompt."
                    )
                raise FluxError(f"Flux failed: {status}")
            if time.monotonic() > deadline:
                raise FluxError("Flux took too long")
            await self._sleep(self._settings.flux_poll_seconds)


def _json(response: httpx.Response) -> dict[str, Any]:
    try:
        data = response.json()
    except ValueError:
        data = {}
    if response.is_error:
        detail = data.get("detail") if isinstance(data, dict) else None
        if isinstance(detail, list):  # FastAPI-style validation errors
            detail = "; ".join(str(d.get("msg", d)) for d in detail if isinstance(d, dict))
        raise FluxError(f"Flux error ({response.status_code}): {detail or response.reason_phrase}")
    return data if isinstance(data, dict) else {}


def get_flux() -> FluxClient:
    return FluxClient(get_settings())
