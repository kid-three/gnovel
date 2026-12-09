"""Editing a panel from the author's instruction: the live chat model suggests, nothing saved."""

import json

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import UsageRecord
from app.services.panel_edit import Draft, PanelEditError, parse_suggestion
from tests.conftest import FakeOpenRouter


async def _tasks(
    session_factory: async_sessionmaker[AsyncSession],
) -> list[tuple[str | None, str | None]]:
    async with session_factory() as session:
        return [(r.task, r.mode) for r in await session.scalars(select(UsageRecord))]


async def _scene(client: AsyncClient) -> dict[str, int]:
    pid = (await client.post("/api/projects", json={"title": "Huitzil"})).json()["id"]
    await client.put(
        f"/api/projects/{pid}/story-bible",
        json={
            "characters": [
                {"name": "Toño Ramírez", "description": "old taxi driver, swears a lot"},
                {"name": "Ximena", "description": "25, red lucha mask"},
                {"name": "Huitzilopochtli", "description": "god of war"},
            ],
            "locations": [],
            "world_rules": [],
            "style_notes": "",
        },
    )
    chapter = (await client.post(f"/api/projects/{pid}/chapters", json={"title": "Uno"})).json()
    scene = (
        await client.post(
            f"/api/chapters/{chapter['id']}/scenes",
            json={"title": "El taxi", "summary": "Ximena flags down a taxi"},
        )
    ).json()
    first = (
        await client.post(
            f"/api/scenes/{scene['id']}/panels",
            json={"description": "Ximena on the curb", "dialogue": "XIMENA: ¡Taxi!"},
        )
    ).json()
    panel = (
        await client.post(
            f"/api/scenes/{scene['id']}/panels",
            json={
                "description": "Toño leans out of the cab",
                "dialogue": "TOÑO: ¿A dónde, señorita?",
                "dialogue_en": "TOÑO: Where to, miss?",
            },
        )
    ).json()
    return {"project": pid, "panel": panel["id"], "first": first["id"]}


async def test_suggest_rewrites_the_dialogue_without_saving(
    client: AsyncClient,
    fake_openrouter: FakeOpenRouter,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    ids = await _scene(client)
    fake_openrouter.reply(
        json.dumps(
            {
                "description": "Toño leans out of the cab",
                "dialogue": "TOÑO: ¿Qué onda, güera? ¿Pa' dónde?",
                "dialogue_en": "TOÑO: What's up, blondie? Where to?",
                "note": "Made Toño's line rougher and updated the English.",
            }
        ),
        cost=0.0009,
    )
    response = await client.post(
        f"/api/panels/{ids['panel']}/suggest",
        json={"instruction": "que toño suene más rudo", "dictated": True},
    )
    assert response.status_code == 200
    assert response.json() == {
        "description": "Toño leans out of the cab",
        "dialogue": "TOÑO: ¿Qué onda, güera? ¿Pa' dónde?",
        "dialogue_en": "TOÑO: What's up, blondie? Where to?",
        "note": "Made Toño's line rougher and updated the English.",
        "cost_usd": "0.0009",
    }

    sent = fake_openrouter.requests[0]
    assert sent["model"] == "test/live-chat"
    assert sent["response_format"] == {"type": "json_object"}
    user = sent["messages"][1]["content"]
    assert "Scene: El taxi. Ximena flags down a taxi" in user
    assert '1. Ximena on the curb — "XIMENA: ¡Taxi!"' in user
    assert "2. (the panel to edit, below)" in user
    assert "- Toño Ramírez: old taxi driver" in user  # "Toño" finds "Toño Ramírez".
    assert "Huitzilopochtli" not in user  # Not in this scene.
    assert '"dialogue": "TOÑO: ¿A dónde, señorita?"' in user
    assert "request:\nque toño suene más rudo\n\n[Some of this was dictated" in user

    # Nothing changed until the author saves it.
    outline = (await client.get(f"/api/projects/{ids['project']}/outline")).json()
    saved = outline["chapters"][0]["scenes"][0]["panels"][1]
    assert saved["dialogue"] == "TOÑO: ¿A dónde, señorita?"
    assert await _tasks(session_factory) == [("panel_edit", "live_chat")]


async def test_refining_edits_the_draft_not_the_saved_panel(
    client: AsyncClient, fake_openrouter: FakeOpenRouter
) -> None:
    ids = await _scene(client)
    fake_openrouter.reply(json.dumps({"dialogue": "TOÑO: ¡Órale, súbete!", "note": "Shorter."}))
    draft = {"description": "Toño waves", "dialogue": "TOÑO: Súbete, pues.", "dialogue_en": ""}
    response = await client.post(
        f"/api/panels/{ids['panel']}/suggest",
        json={"instruction": "más corto", "draft": draft},
    )
    body = response.json()
    # Fields the model left out keep the draft's text.
    assert (body["description"], body["dialogue"], body["dialogue_en"]) == (
        "Toño waves",
        "TOÑO: ¡Órale, súbete!",
        "",
    )
    assert (
        '"dialogue": "TOÑO: Súbete, pues."' in fake_openrouter.requests[0]["messages"][1]["content"]
    )


async def test_suggest_errors(
    client: AsyncClient,
    fake_openrouter: FakeOpenRouter,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    ids = await _scene(client)
    assert (
        await client.post("/api/panels/999/suggest", json={"instruction": "x"})
    ).status_code == 404
    assert (
        await client.post(f"/api/panels/{ids['panel']}/suggest", json={"instruction": ""})
    ).status_code == 422
    fake_openrouter.reply("Sure! I made it angrier.")
    response = await client.post(f"/api/panels/{ids['panel']}/suggest", json={"instruction": "x"})
    assert response.status_code == 502
    # The failed answer was still paid for.
    assert await _tasks(session_factory) == [("panel_edit", "live_chat")]


def test_parse_suggestion_finds_fenced_json() -> None:
    old = Draft("a", "b", "c")
    draft, note = parse_suggestion('Here:\n```json\n{"dialogue": "new", "note": "ok"}\n```', old)
    assert draft == Draft("a", "new", "c")
    assert note == "ok"
    with pytest.raises(PanelEditError):
        parse_suggestion("no json here", old)
