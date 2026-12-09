import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from decimal import Decimal
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.testclient import TestClient

from app.core.config import Settings
from app.main import app
from app.models import SessionMessage, UsageRecord
from app.services.brainstorm import guess_language
from app.services.deepgram import (
    DeepgramClient,
    TranscriptBuilder,
    get_deepgram,
    speech_parts,
    split_for_speech,
    strip_markdown,
)
from tests.conftest import FakeOpenRouter


def results(text: str, *, final: bool, start: float = 0.0, lang: str = "en") -> dict[str, Any]:
    words = [{"word": w, "language": lang} for w in text.split()]
    return {
        "type": "Results",
        "is_final": final,
        "start": start,
        "duration": 1.5,
        "channel": {"alternatives": [{"transcript": text, "words": words}]},
    }


class FakeLive:
    """Stands in for Deepgram's live socket: the first audio frame triggers `on_audio`
    messages; CloseStream triggers `on_close` messages and ends the stream."""

    def __init__(self, on_audio: list[dict[str, Any]], on_close: list[dict[str, Any]]):
        self.on_audio = on_audio
        self.on_close = on_close
        self.urls: list[str] = []
        self.headers: dict[str, str] = {}
        self.audio: list[bytes] = []

    def connector(self, url: str, headers: dict[str, str]) -> Any:
        self.urls.append(url)
        self.headers = headers
        return self._open()

    @asynccontextmanager
    async def _open(self) -> AsyncIterator["_Conn"]:
        yield _Conn(self)


class _Conn:
    def __init__(self, fake: FakeLive):
        self.fake = fake
        self.queue: asyncio.Queue[str | None] = asyncio.Queue()
        self.heard = False

    async def send(self, message: str | bytes) -> None:
        if isinstance(message, bytes):
            self.fake.audio.append(message)
            if not self.heard:
                self.heard = True
                for m in self.fake.on_audio:
                    self.queue.put_nowait(json.dumps(m))
        elif json.loads(message).get("type") == "CloseStream":
            for m in self.fake.on_close:
                self.queue.put_nowait(json.dumps(m))
            self.queue.put_nowait(None)

    def __aiter__(self) -> "_Conn":
        return self

    async def __anext__(self) -> str:
        item = await self.queue.get()
        if item is None:
            raise StopAsyncIteration
        return item


def deepgram_client(
    live: FakeLive | None = None, transport: httpx.AsyncBaseTransport | None = None, **values: Any
) -> DeepgramClient:
    settings = Settings(_env_file=None, deepgram_api_key=SecretStr("dg-test-key"), **values)
    return DeepgramClient(settings, transport=transport, connector=live.connector if live else None)


async def make_session(client: AsyncClient) -> tuple[int, int]:
    project = (await client.post("/api/projects", json={"title": "Calaveras"})).json()
    await client.put(
        f"/api/projects/{project['id']}/story-bible",
        json={
            "characters": [{"name": "Ximena", "description": "a luchadora"}],
            "locations": [{"name": "Tepito", "description": "market barrio"}],
            "world_rules": [],
            "style_notes": "",
        },
    )
    log = (await client.post(f"/api/projects/{project['id']}/sessions", json={})).json()
    return project["id"], log["id"]


# --- Pure helpers -------------------------------------------------------------------


def test_transcript_builder_keeps_finals_and_counts_languages() -> None:
    builder = TranscriptBuilder()
    assert builder.add(results("Hola", final=False, lang="es")) == "results"
    assert builder.live_text == "Hola"
    builder.add(results("Hola Ximena", final=True, lang="es"))
    builder.add(results("let's add a scene", final=True, start=1.5, lang="en"))
    builder.add(results("in", final=False, start=3.0))
    assert builder.text == "Hola Ximena let's add a scene"
    assert builder.live_text == "Hola Ximena let's add a scene in"
    assert builder.add({"type": "UtteranceEnd"}) == "utterance_end"
    result = builder.result()
    assert result.language == "en"  # 4 English words beat 2 Spanish ones.
    assert result.audio_seconds == 4.5


def test_split_for_speech_cuts_at_sentences() -> None:
    text = "Una frase corta. " * 200
    chunks = split_for_speech(text, limit=100)
    assert all(len(c) <= 100 for c in chunks)
    assert all(c.endswith(".") for c in chunks)
    assert " ".join(chunks) == text.strip()


def test_speech_parts_start_short() -> None:
    text = "**Una** frase corta, con algo más de texto. " * 100
    parts = speech_parts(text)
    assert len(parts[0]) <= 300
    assert all(len(p) <= 1900 for p in parts[1:])
    assert all(p.endswith(".") for p in parts)
    assert " ".join(parts) == strip_markdown(" ".join(text.split()))
    assert speech_parts("Hola.") == ["Hola."]


def test_strip_markdown_and_guess_language() -> None:
    assert strip_markdown("**Hola** _tú_\n- uno") == "Hola tú\nuno"
    assert guess_language("¿Qué tal si la escena es de noche?") == "es"
    assert guess_language("What if the scene is at night?") == "en"
    assert guess_language("Ximena") is None


def test_listen_url_is_multilingual_with_keyterms() -> None:
    url = deepgram_client().listen_url(keyterms=["Ximena", "Tepito"], hands_free=True)
    query = parse_qs(urlparse(url).query)
    assert query["model"] == ["nova-3"]
    assert query["language"] == ["multi"]
    assert query["encoding"] == ["linear16"]
    assert query["keyterm"] == ["Ximena", "Tepito"]
    assert query["utterance_end_ms"] == ["1500"]
    push_to_talk = parse_qs(
        urlparse(deepgram_client().listen_url(keyterms=[], hands_free=False)).query
    )
    assert "utterance_end_ms" not in push_to_talk
    assert "keyterm" not in push_to_talk


# --- Text to speech -----------------------------------------------------------------


async def test_speech_uses_spanish_voice_and_records_usage(
    client: AsyncClient,
    fake_openrouter: FakeOpenRouter,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    _, sid = await make_session(client)
    fake_openrouter.reply(json.dumps({"reply": "¡Claro! Me encanta.", "language": "es"}))
    turn = (await client.post(f"/api/sessions/{sid}/messages", json={"content": "Hola"})).json()
    assert turn["assistant_message"]["language"] == "es"

    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=b"ID3-mp3-bytes")

    app.dependency_overrides[get_deepgram] = lambda: deepgram_client(
        transport=httpx.MockTransport(handler)
    )
    response = await client.post(f"/api/messages/{turn['assistant_message']['id']}/speech")
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/mpeg"
    assert response.content == b"ID3-mp3-bytes"
    assert seen[0].url.params["model"] == "aura-2-celeste-es"
    assert seen[0].headers["Authorization"] == "Token dg-test-key"
    assert json.loads(seen[0].content) == {"text": "¡Claro! Me encanta."}

    async with session_factory() as session:
        record = (
            await session.scalars(select(UsageRecord).where(UsageRecord.service == "deepgram"))
        ).one()
    assert (record.mode, record.characters, record.session_log_id) == ("tts", 19, sid)
    assert record.cost_usd == Decimal("0.000570")


async def test_speech_by_parts(client: AsyncClient, fake_openrouter: FakeOpenRouter) -> None:
    _, sid = await make_session(client)
    reply = "First sentence here. " * 30  # ~630 characters: a short part, then the rest.
    fake_openrouter.reply(json.dumps({"reply": reply, "language": "en"}))
    turn = (await client.post(f"/api/sessions/{sid}/messages", json={"content": "Hi"})).json()
    mid = turn["assistant_message"]["id"]
    expected = speech_parts(turn["assistant_message"]["content"])

    spoken: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        spoken.append(json.loads(request.content)["text"])
        return httpx.Response(200, content=b"mp3")

    app.dependency_overrides[get_deepgram] = lambda: deepgram_client(
        transport=httpx.MockTransport(handler)
    )
    info = (await client.get(f"/api/messages/{mid}/speech/parts")).json()
    count = info["parts"]
    assert count == len(expected) == 2
    assert info["characters"] == [len(p) for p in expected]
    for part in range(count):
        response = await client.post(f"/api/messages/{mid}/speech", params={"part": part})
        assert response.status_code == 200
    assert spoken == expected
    missing = await client.post(f"/api/messages/{mid}/speech", params={"part": 2})
    assert missing.status_code == 404


async def test_speech_without_key_is_503(
    client: AsyncClient, fake_openrouter: FakeOpenRouter
) -> None:
    _, sid = await make_session(client)
    fake_openrouter.reply(json.dumps({"reply": "Sure"}))
    turn = (await client.post(f"/api/sessions/{sid}/messages", json={"content": "Hi"})).json()
    app.dependency_overrides[get_deepgram] = lambda: DeepgramClient(Settings(_env_file=None))
    response = await client.post(f"/api/messages/{turn['assistant_message']['id']}/speech")
    assert response.status_code == 503
    assert "DEEPGRAM_API_KEY" in response.json()["detail"]


# --- WebSocket ----------------------------------------------------------------------


def _talk(
    session_id: int, script: list[str | bytes], path: str | None = None
) -> list[dict[str, Any]]:
    """Run a voice socket in a thread: send each item; collect server messages until a
    final turn/empty/error message arrives after the script is sent."""
    received: list[dict[str, Any]] = []
    url = path or f"/ws/sessions/{session_id}/voice"
    with TestClient(app) as tc, tc.websocket_connect(url) as ws:
        for item in script:
            if isinstance(item, bytes):
                ws.send_bytes(item)
            else:
                ws.send_text(item)
                if json.loads(item)["type"] == "start":
                    received.append(ws.receive_json())  # listening / error
                    if received[-1]["type"] == "error":
                        return received
        while True:
            message = ws.receive_json()
            received.append(message)
            if message["type"] in ("turn", "empty", "error", "dictation"):
                return received


async def test_push_to_talk_turn(
    client: AsyncClient,
    fake_openrouter: FakeOpenRouter,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    _, sid = await make_session(client)
    live = FakeLive(
        on_audio=[
            results("Quiero que Ximena", final=False, lang="es"),
            results("Quiero que Ximena pelee", final=True, lang="es"),
        ],
        on_close=[{"type": "Metadata", "duration": 3.0}],
    )
    app.dependency_overrides[get_deepgram] = lambda: deepgram_client(live)
    fake_openrouter.reply(json.dumps({"reply": "¿Contra quién?", "language": "es"}))

    messages = await asyncio.to_thread(
        _talk,
        sid,
        [json.dumps({"type": "start", "hands_free": False}), b"\x00\x01" * 160, '{"type":"stop"}'],
    )

    kinds = [m["type"] for m in messages]
    assert kinds[0] == "listening"
    assert "transcript" in kinds
    assert kinds[-2:] == ["processing", "turn"]
    turn = messages[-1]["turn"]
    assert turn["user_message"] | {"id": 0, "created_at": ""} == {
        "id": 0,
        "role": "user",
        "content": "Quiero que Ximena pelee",
        "language": "es",
        "channel": "voice",
        "created_at": "",
    }
    assert turn["assistant_message"]["language"] == "es"

    assert live.headers["Authorization"] == "Token dg-test-key"
    assert parse_qs(urlparse(live.urls[0]).query)["keyterm"] == ["Ximena", "Tepito"]
    assert live.audio == [b"\x00\x01" * 160]
    # The model was told the text was spoken.
    assert "said this aloud" in fake_openrouter.requests[0]["messages"][-1]["content"]

    async with session_factory() as session:
        records = list(await session.scalars(select(UsageRecord).order_by(UsageRecord.id)))
        stored = list(await session.scalars(select(SessionMessage)))
    stt = records[0]
    assert (stt.service, stt.mode, stt.session_log_id) == ("deepgram", "stt", sid)
    assert stt.audio_seconds == Decimal("3.00")
    assert stt.cost_usd == Decimal("0.000460")
    assert records[1].task == "voice_brainstorm"
    assert [m.content for m in stored] == ["Quiero que Ximena pelee", "¿Contra quién?"]
    detail = (await client.get(f"/api/sessions/{sid}")).json()
    assert detail["channel"] == "voice"


async def test_hands_free_ends_on_utterance_end(
    client: AsyncClient, fake_openrouter: FakeOpenRouter
) -> None:
    _, sid = await make_session(client)
    live = FakeLive(
        on_audio=[results("Add a rooftop scene", final=True), {"type": "UtteranceEnd"}],
        on_close=[],
    )
    app.dependency_overrides[get_deepgram] = lambda: deepgram_client(live)
    fake_openrouter.reply(json.dumps({"reply": "Day or night?", "language": "en"}))

    messages = await asyncio.to_thread(
        _talk, sid, [json.dumps({"type": "start", "hands_free": True}), b"\x00" * 320]
    )
    assert messages[-1]["type"] == "turn"
    assert messages[-1]["turn"]["user_message"]["content"] == "Add a rooftop scene"


async def test_dictate_listens_through_pauses_and_returns_text_without_a_turn(
    client: AsyncClient,
    fake_openrouter: FakeOpenRouter,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    _, sid = await make_session(client)
    live = FakeLive(
        on_audio=[
            results("Quiero que Ximena", final=True, lang="es"),
            {"type": "UtteranceEnd"},  # A pause: dictation keeps listening.
            results("pelee en Tepito", final=True, lang="es"),
        ],
        on_close=[{"type": "Metadata", "duration": 6.0}],
    )
    app.dependency_overrides[get_deepgram] = lambda: deepgram_client(live)
    messages = await asyncio.to_thread(
        _talk,
        sid,
        [
            json.dumps({"type": "start", "mode": "dictate", "hands_free": True}),
            b"\x00" * 320,
            '{"type":"stop"}',
        ],
    )
    assert messages[-1] == {
        "type": "dictation",
        "text": "Quiero que Ximena pelee en Tepito",
        "language": "es",
    }
    assert fake_openrouter.requests == []  # Nothing is sent to the model.
    # Dictation never asks Deepgram to end utterances on silence.
    assert "utterance_end_ms" not in parse_qs(urlparse(live.urls[0]).query)
    async with session_factory() as session:
        records = list(await session.scalars(select(UsageRecord)))
        stored = list(await session.scalars(select(SessionMessage)))
    assert [(r.service, r.mode) for r in records] == [("deepgram", "stt")]
    assert stored == []


async def test_project_dictation_socket_needs_no_session(
    client: AsyncClient,
    fake_openrouter: FakeOpenRouter,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    pid, _ = await make_session(client)
    live = FakeLive(
        on_audio=[results("Que Toño diga órale", final=True, lang="es")],
        on_close=[{"type": "Metadata", "duration": 3.0}],
    )
    app.dependency_overrides[get_deepgram] = lambda: deepgram_client(live)
    script: list[str | bytes] = [
        json.dumps({"type": "start", "mode": "dictate"}),
        b"\x00" * 320,
        '{"type":"stop"}',
    ]
    messages = await asyncio.to_thread(_talk, 0, script, f"/ws/projects/{pid}/dictate")
    assert messages[-1] == {"type": "dictation", "text": "Que Toño diga órale", "language": "es"}
    async with session_factory() as session:
        records = list(await session.scalars(select(UsageRecord)))
    assert [(r.service, r.project_id, r.session_log_id) for r in records] == [
        ("deepgram", pid, None)
    ]
    assert fake_openrouter.requests == []

    missing = await asyncio.to_thread(_talk, 0, script[:1], "/ws/projects/999/dictate")
    assert missing == [{"type": "error", "message": "Project 999 not found"}]


async def test_dictated_message_tells_the_model_names_may_be_misheard(
    client: AsyncClient, fake_openrouter: FakeOpenRouter
) -> None:
    _, sid = await make_session(client)
    fake_openrouter.reply(json.dumps({"reply": "Sure"}))
    turn = (
        await client.post(
            f"/api/sessions/{sid}/messages", json={"content": "Ximena pelea", "dictated": True}
        )
    ).json()
    prompt = fake_openrouter.requests[0]["messages"][-1]["content"]
    assert "dictated" in prompt and "read aloud" not in prompt
    assert turn["user_message"]["content"] == "Ximena pelea"
    assert turn["user_message"]["channel"] == "text"


async def test_silence_gives_empty_and_no_turn(
    client: AsyncClient, fake_openrouter: FakeOpenRouter
) -> None:
    _, sid = await make_session(client)
    live = FakeLive(on_audio=[results("", final=True)], on_close=[])
    app.dependency_overrides[get_deepgram] = lambda: deepgram_client(live)
    messages = await asyncio.to_thread(
        _talk, sid, ['{"type":"start"}', b"\x00" * 320, '{"type":"stop"}']
    )
    assert messages[-1]["type"] == "empty"
    assert fake_openrouter.requests == []


async def test_voice_without_deepgram_key_reports_error(
    client: AsyncClient, fake_openrouter: FakeOpenRouter
) -> None:
    _, sid = await make_session(client)
    app.dependency_overrides[get_deepgram] = lambda: DeepgramClient(Settings(_env_file=None))
    messages = await asyncio.to_thread(_talk, sid, ['{"type":"start"}'])
    assert messages[0] == {
        "type": "error",
        "message": "Deepgram API key is not set (DEEPGRAM_API_KEY)",
    }
