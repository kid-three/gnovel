"""Deepgram: streaming speech-to-text (Nova) and text-to-speech (Aura). Every call records a
UsageRecord.

Deepgram does not report a price per call, so cost comes from the per-minute and
per-character prices in config.
"""

import json
import logging
import re
from collections import Counter
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Protocol
from urllib.parse import urlencode

import httpx
from sqlalchemy.ext.asyncio import AsyncSession
from websockets.asyncio.client import connect as ws_connect
from websockets.exceptions import InvalidStatus, WebSocketException

from app.core.config import Settings, get_settings
from app.models import UsageRecord
from app.services.usage import record_usage

logger = logging.getLogger(__name__)

SAMPLE_RATE = 16_000  # The browser sends 16 kHz mono 16-bit PCM.
MAX_KEYTERMS = 50
TTS_CHUNK_CHARS = 1_900  # Deepgram's speak endpoint takes up to 2,000 characters.
TTS_FIRST_PART_CHARS = 300  # Short, so reading aloud starts in a second or two.


class DeepgramError(Exception):
    """The call failed. The message is safe to show the user (it never holds the key)."""


class DeepgramNotConfigured(DeepgramError):
    pass


class LiveConnection(Protocol):
    """The part of a websockets client connection we use (tests pass a fake)."""

    async def send(self, message: str | bytes) -> None: ...

    def __aiter__(self) -> AsyncIterator[str | bytes]: ...


Connector = Callable[[str, dict[str, str]], AbstractAsyncContextManager[LiveConnection]]


def _default_connector(url: str, headers: dict[str, str]) -> AbstractAsyncContextManager[Any]:
    return ws_connect(url, additional_headers=headers, max_size=2**22, open_timeout=10)


@dataclass
class Transcript:
    text: str
    language: str  # "en", "es" or "" when unknown
    audio_seconds: float


@dataclass
class ReportedUsage:
    """Totals from Deepgram's usage report."""

    stt_seconds: float
    tts_characters: int
    requests: int


@dataclass
class TranscriptBuilder:
    """Collects Deepgram live messages for one utterance."""

    finals: list[str] = field(default_factory=list)
    interim: str = ""
    languages: Counter[str] = field(default_factory=Counter)
    audio_seconds: float = 0.0

    def add(self, message: dict[str, Any]) -> str | None:
        """Take one message. Returns its kind: "results", "utterance_end" or None."""
        kind = message.get("type")
        if kind == "Results":
            alternative = (message.get("channel", {}).get("alternatives") or [{}])[0]
            text = (alternative.get("transcript") or "").strip()
            end = float(message.get("start") or 0) + float(message.get("duration") or 0)
            self.audio_seconds = max(self.audio_seconds, end)
            if message.get("is_final"):
                if text:
                    self.finals.append(text)
                    for word in alternative.get("words") or []:
                        if lang := word.get("language"):
                            self.languages[str(lang)[:2]] += 1
                self.interim = ""
            else:
                self.interim = text
            return "results"
        if kind == "UtteranceEnd":
            return "utterance_end"
        if kind == "Metadata":
            self.audio_seconds = max(self.audio_seconds, float(message.get("duration") or 0))
        return None

    @property
    def text(self) -> str:
        """Final words only."""
        return " ".join(self.finals)

    @property
    def live_text(self) -> str:
        """Final words plus the current guess, for showing while the author talks."""
        return " ".join([*self.finals, self.interim]).strip()

    def result(self) -> Transcript:
        language = self.languages.most_common(1)[0][0] if self.languages else ""
        return Transcript(
            text=self.text,
            language=language if language in ("en", "es") else "",
            audio_seconds=self.audio_seconds,
        )


def _cut(text: str, limit: int) -> int:
    """Where to end a piece of at most `limit` characters: a sentence end, else a space."""
    cut = max(text.rfind(mark, 0, limit) for mark in (". ", "? ", "! ", "… "))
    if cut <= 0:
        cut = text.rfind(" ", 0, limit)
    return cut + 1 if cut > 0 else limit


def split_for_speech(
    text: str, limit: int = TTS_CHUNK_CHARS, first_limit: int | None = None
) -> list[str]:
    """Split text at sentence ends (or spaces) into pieces Deepgram can speak.
    `first_limit` keeps the first piece short, so playback can start sooner."""
    text = re.sub(r"\s+", " ", text).strip()
    chunks: list[str] = []
    while text:
        size = first_limit if first_limit and not chunks else limit
        if len(text) <= size:
            chunks.append(text)
            break
        cut = _cut(text, size)
        chunks.append(text[:cut].strip())
        text = text[cut:].strip()
    return chunks


def speech_parts(text: str) -> list[str]:
    """A message as the parts the app reads aloud one after another: a short first part
    (it starts playing while the next is made), then pieces up to Deepgram's limit."""
    return split_for_speech(strip_markdown(text), first_limit=TTS_FIRST_PART_CHARS)


def strip_markdown(text: str) -> str:
    """Drop markdown marks so the voice does not read asterisks aloud."""
    text = re.sub(r"[*_`#>]+", "", text)
    return re.sub(r"^\s*[-•]\s+", "", text, flags=re.MULTILINE)


class DeepgramClient:
    def __init__(
        self,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
        connector: Connector | None = None,
    ):
        self._settings = settings
        self._transport = transport  # Tests pass an httpx.MockTransport.
        self._connector = connector or _default_connector

    @property
    def settings(self) -> Settings:
        return self._settings

    def _key(self) -> str:
        key = self._settings.deepgram_api_key
        if key is None or not key.get_secret_value():
            raise DeepgramNotConfigured("Deepgram API key is not set (DEEPGRAM_API_KEY)")
        return key.get_secret_value()

    # --- Speech to text -------------------------------------------------------------

    def listen_url(self, *, keyterms: list[str], hands_free: bool) -> str:
        s = self._settings
        params: list[tuple[str, str]] = [
            ("model", s.deepgram_stt_model),
            ("language", s.deepgram_stt_language),
            ("encoding", "linear16"),
            ("sample_rate", str(SAMPLE_RATE)),
            ("channels", "1"),
            ("smart_format", "true"),
            ("punctuate", "true"),
            ("interim_results", "true"),
            # Deepgram recommends short endpointing for multilingual (code-switching) audio.
            ("endpointing", "100" if s.deepgram_stt_language == "multi" else "300"),
        ]
        if hands_free:
            # UtteranceEnd after 1.5 s of silence ends the turn without a button.
            params += [("utterance_end_ms", "1500"), ("vad_events", "true")]
        params += [("keyterm", term) for term in keyterms[:MAX_KEYTERMS]]
        return f"{s.deepgram_ws_url}/listen?{urlencode(params)}"

    @asynccontextmanager
    async def live(self, *, keyterms: list[str], hands_free: bool) -> AsyncIterator[LiveConnection]:
        """Open a live transcription stream. Send PCM audio; iterate for JSON messages."""
        headers = {"Authorization": f"Token {self._key()}"}
        terms = keyterms if self._settings.deepgram_keyterms else []
        async with AsyncExitStack() as stack:
            try:
                try:
                    url = self.listen_url(keyterms=terms, hands_free=hands_free)
                    conn = await stack.enter_async_context(self._connector(url, headers))
                except InvalidStatus as exc:
                    if not terms or exc.response.status_code != 400:
                        raise
                    # Some model/language pairs do not take keyterms: try once without.
                    logger.warning("Deepgram refused keyterms; retrying without them")
                    url = self.listen_url(keyterms=[], hands_free=hands_free)
                    conn = await stack.enter_async_context(self._connector(url, headers))
            except InvalidStatus as exc:
                raise DeepgramError(
                    f"Deepgram refused the connection ({exc.response.status_code})"
                ) from exc
            except (OSError, TimeoutError, WebSocketException) as exc:
                raise DeepgramError(f"Could not reach Deepgram: {type(exc).__name__}") from exc
            yield conn

    async def record_listen(
        self,
        session: AsyncSession,
        transcript: Transcript,
        *,
        project_id: int | None,
        session_log_id: int | None,
    ) -> UsageRecord:
        seconds = Decimal(str(round(transcript.audio_seconds, 2)))
        cost = seconds / 60 * Decimal(str(self._settings.deepgram_stt_cost_per_minute))
        return await record_usage(
            session,
            service="deepgram",
            mode="stt",
            model=self._settings.deepgram_stt_model,
            task="voice_transcription",
            project_id=project_id,
            session_log_id=session_log_id,
            audio_seconds=seconds,
            cost_usd=cost.quantize(Decimal("0.000001")),
        )

    # --- Text to speech -------------------------------------------------------------

    def voice_for(self, language: str) -> str:
        if language == "es":
            return self._settings.deepgram_tts_model_es
        return self._settings.deepgram_tts_model

    async def speak(
        self,
        session: AsyncSession,
        text: str,
        *,
        language: str,
        project_id: int | None = None,
        session_log_id: int | None = None,
    ) -> bytes:
        """Return MP3 audio of the text, read by the voice for its language."""
        key = self._key()
        voice = self.voice_for(language)
        chunks = split_for_speech(strip_markdown(text))
        audio = bytearray()
        characters = 0
        try:
            async with httpx.AsyncClient(
                base_url=self._settings.deepgram_base_url,
                timeout=60.0,
                transport=self._transport,
            ) as http:
                for chunk in chunks:
                    response = await http.post(
                        "/speak",
                        params={"model": voice, "encoding": "mp3"},
                        json={"text": chunk},
                        headers={"Authorization": f"Token {key}"},
                    )
                    if response.is_error:
                        raise DeepgramError(_error_message(response))
                    characters += len(chunk)
                    audio += response.content
        except httpx.TimeoutException as exc:
            raise DeepgramError("Deepgram timed out") from exc
        except httpx.HTTPError as exc:
            raise DeepgramError(f"Could not reach Deepgram: {type(exc).__name__}") from exc
        finally:
            if characters:
                per_1k = Decimal(str(self._settings.deepgram_tts_cost_per_1k_chars))
                await record_usage(
                    session,
                    service="deepgram",
                    mode="tts",
                    model=voice,
                    task="voice_reply",
                    project_id=project_id,
                    session_log_id=session_log_id,
                    characters=characters,
                    cost_usd=(per_1k * characters / 1000).quantize(Decimal("0.000001")),
                )
        return bytes(audio)

    # --- Deepgram's own usage report (free management calls, no UsageRecord) ------------

    def _project_path(self, report: str) -> str:
        project = self._settings.deepgram_project_id
        if not project:
            raise DeepgramNotConfigured("Deepgram project id is not set (DEEPGRAM_PROJECT_ID)")
        return f"/projects/{project}/{report}"

    async def _report(self, path: str, start: date, end: date) -> dict[str, Any]:
        headers = {"Authorization": f"Token {self._key()}"}
        params = {"start": start.isoformat(), "end": end.isoformat()}
        try:
            async with httpx.AsyncClient(
                base_url=self._settings.deepgram_base_url, timeout=30.0, transport=self._transport
            ) as http:
                response = await http.get(path, params=params, headers=headers)
        except httpx.HTTPError as exc:
            raise DeepgramError(f"Could not reach Deepgram: {type(exc).__name__}") from exc
        if response.is_error:
            raise DeepgramError(_error_message(response))
        data = response.json()
        return data if isinstance(data, dict) else {}

    async def usage_report(self, start: date, end: date) -> ReportedUsage:
        """What Deepgram counted for the project between two dates (UTC, inclusive)."""
        data = await self._report(self._project_path("usage/breakdown"), start, end)
        results = data.get("results") or []
        return ReportedUsage(
            stt_seconds=sum(float(r.get("hours") or 0) for r in results) * 3600,
            tts_characters=int(sum(float(r.get("tts_characters") or 0) for r in results)),
            requests=int(sum(float(r.get("requests") or 0) for r in results)),
        )

    async def billing_report(self, start: date, end: date) -> Decimal:
        """What Deepgram billed, in USD. Needs a key with the billing:read scope."""
        data = await self._report(self._project_path("billing/breakdown"), start, end)
        return sum(
            (Decimal(str(r.get("dollars") or 0)) for r in data.get("results") or []), Decimal(0)
        )


def _error_message(response: httpx.Response) -> str:
    try:
        data = response.json()
    except ValueError:
        data = {}
    detail = (data.get("err_msg") or data.get("message")) if isinstance(data, dict) else None
    return f"Deepgram error ({response.status_code}): {detail or response.reason_phrase}"


def parse_message(raw: str | bytes) -> dict[str, Any]:
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return {}
    return data if isinstance(data, dict) else {}


def get_deepgram() -> DeepgramClient:
    """FastAPI dependency; tests override it with fakes."""
    return DeepgramClient(get_settings())
