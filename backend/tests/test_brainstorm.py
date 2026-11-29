import json

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.services.brainstorm import build_story_context, parse_reply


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


def test_parse_reply_falls_back_to_plain_text() -> None:
    assert parse_reply("  just words ").reply == "just words"
    assert parse_reply("[1, 2]").reply == "[1, 2]"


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
