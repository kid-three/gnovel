import json
from typing import Any

import httpx
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.main import app
from app.models import UsageRecord
from app.services.openrouter import OpenRouterClient, get_openrouter
from tests.conftest import FakeOpenRouter


async def _setup(client: AsyncClient) -> tuple[int, int, int]:
    """A project with one chapter, plus a brainstorming session. Returns ids."""
    project = (await client.post("/api/projects", json={"title": "Night Harbor"})).json()
    chapter = (
        await client.post(f"/api/projects/{project['id']}/chapters", json={"title": "Arrival"})
    ).json()
    session = (await client.post(f"/api/projects/{project['id']}/sessions", json={})).json()
    return project["id"], chapter["id"], session["id"]


def _reply(reply: str, proposals: list[dict[str, Any]] | None = None) -> str:
    return json.dumps({"reply": reply, "proposals": proposals or []})


async def test_create_and_list_sessions(client: AsyncClient) -> None:
    pid, _, sid = await _setup(client)
    listed = (await client.get(f"/api/projects/{pid}/sessions")).json()
    assert [s["id"] for s in listed] == [sid]
    assert listed[0]["channel"] == "text"
    assert listed[0]["title"] == ""


async def test_send_message_stores_turn_proposals_and_usage(
    client: AsyncClient,
    fake_openrouter: FakeOpenRouter,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    pid, chapter_id, sid = await _setup(client)
    fake_openrouter.reply(
        _reply(
            "A storm scene would raise the stakes.",
            [
                {
                    "summary": "Add a storm scene",
                    "operations": [
                        {"op": "add_scene", "chapter_id": chapter_id, "title": "The Storm"}
                    ],
                }
            ],
        ),
        cost=0.0031,
    )

    response = await client.post(
        f"/api/sessions/{sid}/messages", json={"content": "What should happen next?"}
    )
    assert response.status_code == 200
    turn = response.json()
    assert turn["user_message"]["content"] == "What should happen next?"
    assert turn["assistant_message"]["content"] == "A storm scene would raise the stakes."
    assert float(turn["cost_usd"]) == 0.0031
    [proposal] = turn["proposals"]
    assert proposal["status"] == "pending"
    assert proposal["operations"] == [
        {
            "op": "add_scene",
            "chapter_id": chapter_id,
            "title": "The Storm",
            "summary": "",
            "panels": [],
        }
    ]

    # The prompt carries the outline with ids, and asks for structured output.
    sent = fake_openrouter.requests[0]
    assert sent["model"] == "test/live-chat"
    assert sent["response_format"] == {"type": "json_object"}
    assert f"[chapter_id={chapter_id}]: Arrival" in sent["messages"][0]["content"]

    detail = (await client.get(f"/api/sessions/{sid}")).json()
    assert detail["title"] == "What should happen next?"
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant"]
    assert [p["id"] for p in detail["proposals"]] == [proposal["id"]]

    async with session_factory() as session:
        record = (await session.scalars(select(UsageRecord))).one()
    assert (record.project_id, record.mode, record.task) == (pid, "live_chat", "brainstorm")

    # Nothing changed in the story yet: proposals wait for the author.
    outline = (await client.get(f"/api/projects/{pid}/outline")).json()
    assert outline["chapters"][0]["scenes"] == []


async def test_history_and_proposal_status_are_sent_back(
    client: AsyncClient, fake_openrouter: FakeOpenRouter
) -> None:
    _, _, sid = await _setup(client)
    fake_openrouter.reply(
        _reply(
            "Try this.",
            [{"summary": "Retitle", "operations": [{"op": "update_project", "title": "Tide"}]}],
        )
    )
    turn = (await client.post(f"/api/sessions/{sid}/messages", json={"content": "One"})).json()
    await client.post(f"/api/proposals/{turn['proposals'][0]['id']}/reject")

    fake_openrouter.reply(_reply("Sure."))
    await client.post(f"/api/sessions/{sid}/messages", json={"content": "Two"})

    messages = fake_openrouter.requests[1]["messages"]
    assert [m["role"] for m in messages] == ["system", "user", "assistant", "user"]
    assert messages[2]["content"] == "Try this.\n[Proposal rejected: Retitle]"
    assert messages[3]["content"] == "Two"


async def test_plain_text_reply_and_invalid_proposals_are_tolerated(
    client: AsyncClient, fake_openrouter: FakeOpenRouter
) -> None:
    _, _, sid = await _setup(client)
    fake_openrouter.reply("Not JSON at all")
    turn = (await client.post(f"/api/sessions/{sid}/messages", json={"content": "Hi"})).json()
    assert turn["assistant_message"]["content"] == "Not JSON at all"
    assert turn["proposals"] == []

    fake_openrouter.reply(
        _reply("Ok", [{"summary": "Bad", "operations": [{"op": "delete_everything"}]}])
    )
    turn = (await client.post(f"/api/sessions/{sid}/messages", json={"content": "Hi"})).json()
    assert turn["proposals"] == []


async def test_send_message_when_not_configured_returns_503(client: AsyncClient) -> None:
    _, _, sid = await _setup(client)
    app.dependency_overrides[get_openrouter] = lambda: OpenRouterClient(Settings(_env_file=None))
    response = await client.post(f"/api/sessions/{sid}/messages", json={"content": "Hi"})
    assert response.status_code == 503
    assert "OPENROUTER_API_KEY" in response.json()["detail"]
    assert (await client.get(f"/api/sessions/{sid}")).json()["messages"] == []


async def test_openrouter_failure_returns_502_and_saves_nothing(
    client: AsyncClient, fake_openrouter: FakeOpenRouter
) -> None:
    _, _, sid = await _setup(client)
    for _ in range(2):  # The first failure is retried once.
        fake_openrouter.replies.append(httpx.Response(502, json={"error": {"message": "upstream"}}))
    response = await client.post(f"/api/sessions/{sid}/messages", json={"content": "Hi"})
    assert response.status_code == 502
    assert "upstream" in response.json()["detail"]
    assert (await client.get(f"/api/sessions/{sid}")).json()["messages"] == []


async def test_blank_message_is_rejected(client: AsyncClient) -> None:
    _, _, sid = await _setup(client)
    response = await client.post(f"/api/sessions/{sid}/messages", json={"content": "   "})
    assert response.status_code == 422


async def test_delete_session(client: AsyncClient) -> None:
    pid, _, sid = await _setup(client)
    assert (await client.delete(f"/api/sessions/{sid}")).status_code == 204
    assert (await client.get(f"/api/projects/{pid}/sessions")).json() == []
