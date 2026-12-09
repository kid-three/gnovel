import json

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import SessionMessage
from app.services.brainstorm import build_story_context, parse_reply
from app.services.repair import repair_messages


def test_parse_reply_reads_fenced_json() -> None:
    content = '```json\n{"reply": "Hi", "proposals": []}\n```'
    assert parse_reply(content).reply == "Hi"


def test_parse_reply_keeps_valid_proposals_and_drops_invalid() -> None:
    content = json.dumps(
        {
            "reply": "Two ideas",
            "proposals": [
                {"summary": "Good", "operations": [{"op": "add_world_rule", "rule": "No guns"}]},
                {"summary": "Empty", "operations": []},
                {
                    "summary": "Unknown op",
                    "operations": [{"op": "delete_chapter", "chapter_id": 1}],
                },
            ],
        }
    )
    reply = parse_reply(content)
    assert [p.summary for p in reply.proposals] == ["Good"]


def test_parse_reply_finds_json_after_prose() -> None:
    """Seen live: the model answered in prose, then repeated it as JSON (bare or fenced)."""
    payload = {
        "reply": "Good calls.\n\n- One\n- Two",
        "language": "en",
        "proposals": [{"summary": "Rule", "operations": [{"op": "add_world_rule", "rule": "R"}]}],
    }
    for content in (
        f"Good calls.\n\n- One\n- Two\n\n{json.dumps(payload)}",
        f"Good calls.\n\n```json\n{json.dumps(payload)}\n```",
        f"A {{note}} first.\n{json.dumps(payload)}\nThanks!",
    ):
        reply = parse_reply(content)
        assert reply.reply == "Good calls.\n\n- One\n- Two"
        assert reply.language == "en"
        assert [p.summary for p in reply.proposals] == ["Rule"]


def test_parse_reply_uses_prose_when_json_reply_is_empty() -> None:
    content = 'Here you go.\n{"reply": "", "proposals": []}'
    assert parse_reply(content).reply == "Here you go."


def test_parse_reply_falls_back_to_plain_text() -> None:
    assert parse_reply("  just words ").reply == "just words"
    assert parse_reply("[1, 2]").reply == "[1, 2]"
    assert parse_reply("Use {curly} braces freely.").reply == "Use {curly} braces freely."


async def test_story_context_includes_outline_bible_and_notes(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    pid = (await client.post("/api/projects", json={"title": "Tide", "logline": "Sea"})).json()[
        "id"
    ]
    chapter = (await client.post(f"/api/projects/{pid}/chapters", json={"title": "One"})).json()
    scene = (
        await client.post(f"/api/chapters/{chapter['id']}/scenes", json={"title": "Dock"})
    ).json()
    await client.post(
        f"/api/scenes/{scene['id']}/panels", json={"description": "Rain", "dialogue": "Late."}
    )
    await client.put(
        f"/api/projects/{pid}/story-bible",
        json={"characters": [{"name": "Mara", "description": "pilot"}], "world_rules": ["Tides"]},
    )
    files = {"file": ("notes.md", b"Mara hates boats.", "text/markdown")}
    await client.post(f"/api/projects/{pid}/context", files=files)

    async with session_factory() as session:
        context = await build_story_context(session, pid)

    assert "# Project: Tide" in context
    assert f"Chapter 1 [chapter_id={chapter['id']}]: One" in context
    assert f"Scene 1 [scene_id={scene['id']}]: Dock" in context
    assert "Rain | Dialogue: Late." in context
    assert "- Mara: pilot" in context
    assert "- Tides" in context
    assert "## notes.md\nMara hates boats." in context


async def test_repair_fixes_raw_json_messages_and_recovers_proposals(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    pid = (await client.post("/api/projects", json={"title": "Tide"})).json()["id"]
    sid = (await client.post(f"/api/projects/{pid}/sessions", json={})).json()["id"]
    payload = {
        "reply": "Good calls.",
        "language": "en",
        "proposals": [{"summary": "Rule", "operations": [{"op": "add_world_rule", "rule": "R"}]}],
    }
    async with session_factory() as session:
        broken = SessionMessage(
            session_log_id=sid,
            role="assistant",
            content=f"Good calls.\n\n{json.dumps(payload)}",
            channel="voice",
            language="",
        )
        fine = SessionMessage(
            session_log_id=sid, role="assistant", content="Just {words}.", channel="text"
        )
        session.add_all([broken, fine])
        await session.commit()
        broken_id, fine_id = broken.id, fine.id

        preview = await repair_messages(session, apply=False)
        assert [(r.message_id, r.proposals_added) for r in preview] == [(broken_id, 1)]
        await session.rollback()
        assert (await session.get(SessionMessage, broken_id)).content.endswith("}")  # type: ignore[union-attr]

        await repair_messages(session, apply=True)
        await session.commit()
        # Running again finds nothing left to do.
        assert await repair_messages(session, apply=True) == []

    detail = (await client.get(f"/api/sessions/{sid}")).json()
    by_id = {m["id"]: m for m in detail["messages"]}
    assert by_id[broken_id]["content"] == "Good calls."
    assert by_id[broken_id]["language"] == "en"
    assert by_id[fine_id]["content"] == "Just {words}."
    assert [(p["message_id"], p["summary"], p["status"]) for p in detail["proposals"]] == [
        (broken_id, "Rule", "pending")
    ]
