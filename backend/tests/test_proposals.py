from typing import Any

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Proposal, SessionLog, SessionMessage


async def _project(client: AsyncClient, title: str = "Night Harbor") -> int:
    return int((await client.post("/api/projects", json={"title": title})).json()["id"])


async def _proposal(
    session_factory: async_sessionmaker[AsyncSession],
    project_id: int,
    operations: list[dict[str, Any]],
) -> int:
    """Store a pending proposal directly, as a brainstorming turn would."""
    async with session_factory() as session:
        log = SessionLog(project_id=project_id)
        session.add(log)
        await session.flush()
        message = SessionMessage(session_log_id=log.id, role="assistant", content="Idea")
        session.add(message)
        await session.flush()
        proposal = Proposal(
            project_id=project_id,
            session_log_id=log.id,
            message_id=message.id,
            summary="Idea",
            operations=operations,
        )
        session.add(proposal)
        await session.commit()
        return proposal.id


async def test_accept_applies_outline_and_bible_changes(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    pid = await _project(client)
    await client.put(
        f"/api/projects/{pid}/story-bible",
        json={"characters": [{"name": "Mara", "description": "pilot"}]},
    )
    proposal_id = await _proposal(
        session_factory,
        pid,
        [
            {"op": "update_project", "logline": "A town that drowns every winter"},
            {
                "op": "add_chapter",
                "title": "Arrival",
                "scenes": [
                    {"title": "The Pier", "panels": [{"description": "Fog", "dialogue": "Hello?"}]}
                ],
            },
            {"op": "add_chapter", "title": "Storm"},
            {"op": "upsert_character", "name": "mara", "description": "harbor pilot, 40s"},
            {"op": "upsert_character", "name": "Ilse", "description": "lighthouse keeper"},
            {"op": "upsert_location", "name": "Pier 9"},
            {"op": "add_world_rule", "rule": "The sea rises one step each winter"},
            {"op": "set_style_notes", "style_notes": "Ink wash, muted blues"},
        ],
    )

    response = await client.post(f"/api/proposals/{proposal_id}/accept")
    assert response.status_code == 200
    assert response.json()["status"] == "accepted"
    assert response.json()["resolved_at"] is not None

    outline = (await client.get(f"/api/projects/{pid}/outline")).json()
    assert outline["logline"] == "A town that drowns every winter"
    assert [(c["title"], c["position"]) for c in outline["chapters"]] == [
        ("Arrival", 0),
        ("Storm", 1),
    ]
    scene = outline["chapters"][0]["scenes"][0]
    assert scene["title"] == "The Pier"
    assert scene["panels"][0]["dialogue"] == "Hello?"

    bible = (await client.get(f"/api/projects/{pid}/story-bible")).json()
    assert bible["characters"] == [
        {"name": "Mara", "description": "harbor pilot, 40s"},
        {"name": "Ilse", "description": "lighthouse keeper"},
    ]
    assert bible["locations"] == [{"name": "Pier 9", "description": ""}]
    assert bible["world_rules"] == ["The sea rises one step each winter"]
    assert bible["style_notes"] == "Ink wash, muted blues"

    async with session_factory() as session:
        proposal = await session.get(Proposal, proposal_id)
        assert proposal is not None
        log = await session.get(SessionLog, proposal.session_log_id)
        assert log is not None
        assert [c["proposal_id"] for c in log.changes] == [proposal_id]


async def test_accept_updates_existing_items(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    pid = await _project(client)
    chapter = (await client.post(f"/api/projects/{pid}/chapters", json={"title": "A"})).json()
    scene = (await client.post(f"/api/chapters/{chapter['id']}/scenes", json={"title": "S"})).json()
    panel = (await client.post(f"/api/scenes/{scene['id']}/panels", json={})).json()
    proposal_id = await _proposal(
        session_factory,
        pid,
        [
            {"op": "update_chapter", "chapter_id": chapter["id"], "summary": "Mara arrives"},
            {"op": "update_scene", "scene_id": scene["id"], "title": "Dawn"},
            {"op": "add_panel", "scene_id": scene["id"], "description": "Gulls"},
            {"op": "update_panel", "panel_id": panel["id"], "description": "Wide shot"},
        ],
    )
    assert (await client.post(f"/api/proposals/{proposal_id}/accept")).status_code == 200

    outline = (await client.get(f"/api/projects/{pid}/outline")).json()
    ch = outline["chapters"][0]
    assert (ch["title"], ch["summary"]) == ("A", "Mara arrives")
    assert ch["scenes"][0]["title"] == "Dawn"
    assert [p["description"] for p in ch["scenes"][0]["panels"]] == ["Wide shot", "Gulls"]


async def test_accept_is_all_or_nothing_when_an_item_is_gone(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    pid = await _project(client)
    proposal_id = await _proposal(
        session_factory,
        pid,
        [
            {"op": "add_chapter", "title": "Fine"},
            {"op": "add_panel", "scene_id": 9999, "description": "Lost"},
        ],
    )
    response = await client.post(f"/api/proposals/{proposal_id}/accept")
    assert response.status_code == 409
    assert "Scene 9999" in response.json()["detail"]

    outline = (await client.get(f"/api/projects/{pid}/outline")).json()
    assert outline["chapters"] == []
    detail = (
        await client.get(f"/api/sessions/{await _session_id(session_factory, proposal_id)}")
    ).json()
    assert detail["proposals"][0]["status"] == "pending"


async def test_accept_rejects_items_from_another_project(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    pid = await _project(client)
    other = await _project(client, "Other")
    chapter = (await client.post(f"/api/projects/{other}/chapters", json={"title": "X"})).json()
    proposal_id = await _proposal(
        session_factory, pid, [{"op": "update_chapter", "chapter_id": chapter["id"], "title": "Y"}]
    )
    assert (await client.post(f"/api/proposals/{proposal_id}/accept")).status_code == 409
    outline = (await client.get(f"/api/projects/{other}/outline")).json()
    assert outline["chapters"][0]["title"] == "X"


async def test_reject_and_double_resolve(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    pid = await _project(client)
    proposal_id = await _proposal(session_factory, pid, [{"op": "add_chapter", "title": "No"}])

    response = await client.post(f"/api/proposals/{proposal_id}/reject")
    assert response.status_code == 200
    assert response.json()["status"] == "rejected"

    again = await client.post(f"/api/proposals/{proposal_id}/accept")
    assert again.status_code == 409
    assert (await client.get(f"/api/projects/{pid}/outline")).json()["chapters"] == []


async def test_unknown_proposal_returns_404(client: AsyncClient) -> None:
    assert (await client.post("/api/proposals/999/accept")).status_code == 404


async def _session_id(session_factory: async_sessionmaker[AsyncSession], proposal_id: int) -> int:
    async with session_factory() as session:
        proposal = await session.get(Proposal, proposal_id)
        assert proposal is not None
        return proposal.session_log_id
