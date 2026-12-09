"""Voice: talk to the brainstorm over a WebSocket, and hear replies read aloud.

WebSocket /ws/sessions/{session_id}/voice, one utterance at a time:

  client → {"type": "start", "hands_free": bool,     open a Deepgram stream
            "mode": "talk" | "dictate"}
  client → binary frames                              16 kHz mono 16-bit PCM
  client → {"type": "stop"}                           done talking (push-to-talk)
  server → {"type": "listening"}                      Deepgram is ready for audio
  server → {"type": "transcript", "text", "final"}    live words while talking
  server → {"type": "processing", "text"}             utterance closed; stop sending audio
  server → {"type": "turn", "turn": TurnResult}       the reply and any proposals
  server → {"type": "dictation", "text", "language"}  dictate mode: the words, no turn
  server → {"type": "empty"}                          nothing was heard
  server → {"type": "error", "message"}               the socket stays open

In hands-free mode Deepgram's UtteranceEnd (1.5 s of silence) also closes the utterance.
Dictate mode (the mic in the message box) listens until stop, however long the pauses, and
returns the text for the author to edit and send; it never starts a turn.
WebSocket /ws/projects/{project_id}/dictate speaks the same protocol for dictation outside a
session (the panel editor); every start is a dictation.
The client reads a message aloud in parts: GET /api/messages/{id}/speech/parts says how many,
then POST /api/messages/{id}/speech?part=N returns each as MP3. The first part is short, so
playback starts while the rest is made.
"""

import asyncio
import contextlib
import json
import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, WebSocket, status
from fastapi.websockets import WebSocketDisconnect
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import OpenRouterDep, SessionDep, get_or_404
from app.models import Project, SessionLog, SessionMessage, StoryBible
from app.services import brainstorm
from app.services.deepgram import (
    DeepgramClient,
    DeepgramError,
    DeepgramNotConfigured,
    LiveConnection,
    Transcript,
    TranscriptBuilder,
    get_deepgram,
    parse_message,
    speech_parts,
)
from app.services.openrouter import OpenRouterError

logger = logging.getLogger(__name__)

router = APIRouter(tags=["voice"])

DeepgramDep = Annotated[DeepgramClient, Depends(get_deepgram)]

FLUSH_TIMEOUT_SECONDS = 10  # Wait this long for Deepgram's last words after CloseStream.


async def story_keyterms(session: AsyncSession, project_id: int) -> list[str]:
    """Character and location names, so Spanish names are transcribed correctly."""
    bible = await session.scalar(select(StoryBible).where(StoryBible.project_id == project_id))
    if bible is None:
        return []
    names = [str(item.get("name", "")).strip() for item in bible.characters + bible.locations]
    return list(dict.fromkeys(name for name in names if name))


async def _relay_utterance(
    websocket: WebSocket, dg: LiveConnection, *, hands_free: bool
) -> Transcript:
    """Pass audio to Deepgram and live transcripts back, until stop or UtteranceEnd."""
    builder = TranscriptBuilder()
    utterance_over = asyncio.Event()

    async def read_deepgram() -> None:
        async for raw in dg:
            message = parse_message(raw)
            kind = builder.add(message)
            if kind == "results":
                await websocket.send_json(
                    {
                        "type": "transcript",
                        "text": builder.live_text,
                        "final": bool(message.get("is_final")),
                    }
                )
            elif kind == "utterance_end" and hands_free and builder.text:
                utterance_over.set()

    async def pump_client() -> None:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                raise WebSocketDisconnect(message.get("code", 1000))
            if message.get("bytes"):
                await dg.send(message["bytes"])
            elif message.get("text") and parse_message(message["text"]).get("type") == "stop":
                return

    reader = asyncio.create_task(read_deepgram())
    pump = asyncio.create_task(pump_client())
    over = asyncio.create_task(utterance_over.wait())
    try:
        done, _ = await asyncio.wait({reader, pump, over}, return_when=asyncio.FIRST_COMPLETED)
        if pump in done:
            pump.result()  # Re-raise a disconnect.
        if reader in done:
            reader.result()  # Deepgram closed early: re-raise its error, if any.
    finally:
        pump.cancel()
        over.cancel()

    await websocket.send_json({"type": "processing", "text": builder.live_text})
    if not reader.done():
        with contextlib.suppress(Exception):
            await dg.send(json.dumps({"type": "CloseStream"}))
        try:
            await asyncio.wait_for(reader, FLUSH_TIMEOUT_SECONDS)
        except TimeoutError:
            logger.warning("Deepgram did not close after CloseStream")
        except Exception:  # The words so far are still worth using.
            logger.exception("Deepgram stream failed while flushing")
    return builder.result()


async def _listen(
    websocket: WebSocket,
    session: AsyncSession,
    deepgram: DeepgramClient,
    *,
    project_id: int,
    session_log_id: int | None,
    hands_free: bool,
) -> Transcript | None:
    """One utterance: relay it to Deepgram and record the listening cost. None (and the
    client told why) when Deepgram failed or nothing was heard."""
    keyterms = await story_keyterms(session, project_id)
    try:
        async with deepgram.live(keyterms=keyterms, hands_free=hands_free) as dg:
            await websocket.send_json({"type": "listening"})
            transcript = await _relay_utterance(websocket, dg, hands_free=hands_free)
    except DeepgramError as exc:
        await websocket.send_json({"type": "error", "message": str(exc)})
        return None
    if transcript.audio_seconds:
        await deepgram.record_listen(
            session, transcript, project_id=project_id, session_log_id=session_log_id
        )
        await session.commit()
    if not transcript.text:
        await websocket.send_json({"type": "empty"})
        return None
    return transcript


@router.websocket("/ws/projects/{project_id}/dictate")
async def dictate(
    websocket: WebSocket, project_id: int, session: SessionDep, deepgram: DeepgramDep
) -> None:
    """Dictation outside a session (e.g. editing a panel): the same messages as dictate mode
    on the session socket; every start is a dictation."""
    await websocket.accept()
    if await session.get(Project, project_id) is None:
        await websocket.send_json({"type": "error", "message": f"Project {project_id} not found"})
        await websocket.close(code=4404)
        return
    try:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                return
            if parse_message(message.get("text") or "").get("type") != "start":
                continue
            transcript = await _listen(
                websocket,
                session,
                deepgram,
                project_id=project_id,
                session_log_id=None,
                hands_free=False,
            )
            if transcript is not None:
                await websocket.send_json(
                    {"type": "dictation", "text": transcript.text, "language": transcript.language}
                )
    except WebSocketDisconnect:
        return


@router.websocket("/ws/sessions/{session_id}/voice")
async def voice_session(
    websocket: WebSocket,
    session_id: int,
    session: SessionDep,
    openrouter: OpenRouterDep,
    deepgram: DeepgramDep,
) -> None:
    await websocket.accept()
    log = await session.get(SessionLog, session_id)
    if log is None:
        await websocket.send_json({"type": "error", "message": f"Session {session_id} not found"})
        await websocket.close(code=4404)
        return

    async def error(message: str) -> None:
        await websocket.send_json({"type": "error", "message": message})

    try:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                return
            command: dict[str, Any] = parse_message(message.get("text") or "")
            if command.get("type") != "start":
                continue  # Late audio from the last utterance, or an unknown command.

            dictate = command.get("mode") == "dictate"
            hands_free = bool(command.get("hands_free")) and not dictate
            transcript = await _listen(
                websocket,
                session,
                deepgram,
                project_id=log.project_id,
                session_log_id=log.id,
                hands_free=hands_free,
            )
            if transcript is None:
                continue
            if dictate:
                await websocket.send_json(
                    {"type": "dictation", "text": transcript.text, "language": transcript.language}
                )
                continue

            try:
                turn = await brainstorm.take_turn(
                    session,
                    openrouter,
                    log,
                    transcript.text,
                    channel="voice",
                    language=transcript.language,
                )
            except OpenRouterError as exc:
                await session.commit()  # Keep the UsageRecord of a failed call.
                await error(str(exc))
                continue
            await websocket.send_json({"type": "turn", "turn": turn.model_dump(mode="json")})
    except WebSocketDisconnect:
        return


class SpeechParts(BaseModel):
    parts: int
    characters: list[int]  # Length of each part, so the client can show progress.


@router.get("/api/messages/{message_id}/speech/parts")
async def message_speech_parts(message_id: int, session: SessionDep) -> SpeechParts:
    """How many parts a message is read aloud in (free: no Deepgram call)."""
    message = await get_or_404(session, SessionMessage, message_id)
    parts = speech_parts(message.content)
    return SpeechParts(parts=len(parts), characters=[len(p) for p in parts])


@router.post(
    "/api/messages/{message_id}/speech",
    response_class=Response,
    responses={200: {"content": {"audio/mpeg": {}}}},
)
async def speak_message(
    message_id: int,
    session: SessionDep,
    deepgram: DeepgramDep,
    part: Annotated[int | None, Query(ge=0)] = None,
) -> Response:
    """Read a message aloud (MP3), with the voice for its language: one part, or all of it."""
    message = await get_or_404(session, SessionMessage, message_id)
    log = await session.get(SessionLog, message.session_log_id)
    assert log is not None
    language = message.language or brainstorm.guess_language(message.content) or "en"
    text = message.content
    if part is not None:
        parts = speech_parts(message.content)
        if part >= len(parts):
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"Message has {len(parts)} parts")
        text = parts[part]
    try:
        audio = await deepgram.speak(
            session,
            text,
            language=language,
            project_id=log.project_id,
            session_log_id=log.id,
        )
    except DeepgramNotConfigured as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    except DeepgramError as exc:
        await session.commit()
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
    await session.commit()
    return Response(content=audio, media_type="audio/mpeg")
