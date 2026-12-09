from typing import Any

from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.services.brainstorm import build_story_context
from tests.test_proposals import _proposal


async def _story(client: AsyncClient) -> tuple[int, list[int], dict[str, int]]:
    """Two chapters: A, B, C in the first and D in the second."""
    pid = (await client.post("/api/projects", json={"title": "Moves"})).json()["id"]
    chapters = [
        (await client.post(f"/api/projects/{pid}/chapters", json={"title": t})).json()["id"]
        for t in ("Uno", "Dos")
    ]
    scenes: dict[str, int] = {}
    for chapter, titles in zip(chapters, ("ABC", "D"), strict=True):
        for title in titles:
            response = await client.post(f"/api/chapters/{chapter}/scenes", json={"title": title})
            scenes[title] = response.json()["id"]
    return pid, chapters, scenes


def _titles(outline: dict[str, Any]) -> list[list[str]]:
    return [[s["title"] for s in c["scenes"]] for c in outline["chapters"]] + [
        [s["title"] for s in outline["unsorted"]]
    ]


def _positions(outline: dict[str, Any]) -> list[list[int]]:
    return [[s["position"] for s in c["scenes"]] for c in outline["chapters"]]


async def test_move_within_and_across_chapters(client: AsyncClient) -> None:
    pid, (uno, dos), s = await _story(client)

    moved = await client.post(f"/api/scenes/{s['C']}/move", json={"chapter_id": uno, "position": 0})
    assert moved.status_code == 200
    assert _titles(moved.json()) == [["C", "A", "B"], ["D"], []]

    moved = await client.post(f"/api/scenes/{s['A']}/move", json={"chapter_id": dos, "position": 0})
    assert _titles(moved.json()) == [["C", "B"], ["A", "D"], []]
    assert _positions(moved.json()) == [[0, 1], [0, 1]]  # Both chapters renumbered.

    # No position, or one past the end: last.
    moved = await client.post(f"/api/scenes/{s['C']}/move", json={"chapter_id": dos})
    assert _titles(moved.json()) == [["B"], ["A", "D", "C"], []]
    moved = await client.post(
        f"/api/scenes/{s['B']}/move", json={"chapter_id": dos, "position": 99}
    )
    assert _titles(moved.json()) == [[], ["A", "D", "C", "B"], []]
    assert _titles((await client.get(f"/api/projects/{pid}/outline")).json()) == _titles(
        moved.json()
    )


async def test_unsorted_bin(client: AsyncClient) -> None:
    pid, (uno, _), s = await _story(client)
    outline = (await client.get(f"/api/projects/{pid}/outline")).json()
    assert outline["unsorted"] == []
    assert len(outline["chapters"]) == 2  # The bin is not a chapter of the story.

    created = await client.post(f"/api/projects/{pid}/unsorted/scenes", json={"title": "Idea"})
    assert created.status_code == 201
    moved = await client.post(f"/api/scenes/{s['B']}/move", json={"chapter_id": None})
    assert _titles(moved.json()) == [["A", "C"], ["D"], ["Idea", "B"]]
    assert len(moved.json()["chapters"]) == 2

    # And back into the story, between A and C.
    moved = await client.post(f"/api/scenes/{s['B']}/move", json={"chapter_id": uno, "position": 1})
    assert _titles(moved.json()) == [["A", "B", "C"], ["D"], ["Idea"]]

    # The bin itself cannot be renamed or deleted.
    bin_id = created.json()["chapter_id"]
    assert (await client.patch(f"/api/chapters/{bin_id}", json={"title": "x"})).status_code == 409
    assert (await client.delete(f"/api/chapters/{bin_id}")).status_code == 409
    # New chapters still number after the real ones.
    new = (await client.post(f"/api/projects/{pid}/chapters", json={"title": "Tres"})).json()
    assert new["position"] == 2


async def test_cannot_move_into_another_project(client: AsyncClient) -> None:
    _, _, s = await _story(client)
    _, (other, _), _ = await _story(client)
    response = await client.post(f"/api/scenes/{s['A']}/move", json={"chapter_id": other})
    assert response.status_code == 409
    assert (
        await client.post("/api/scenes/999999/move", json={"chapter_id": other})
    ).status_code == 404


async def test_proposals_move_scenes_and_park_new_ones(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    pid, (uno, _), s = await _story(client)
    proposal = await _proposal(
        session_factory,
        pid,
        [
            {"op": "move_scene", "scene_id": s["D"], "chapter_id": uno, "after_scene_id": s["A"]},
            {"op": "move_scene", "scene_id": s["C"], "chapter_id": uno, "at_start": True},
            {"op": "move_scene", "scene_id": s["B"], "chapter_id": None},
            {"op": "add_scene", "title": "Someday", "summary": "Not placed yet"},
        ],
    )
    assert (await client.post(f"/api/proposals/{proposal}/accept")).status_code == 200
    outline = (await client.get(f"/api/projects/{pid}/outline")).json()
    assert _titles(outline) == [["C", "A", "D"], [], ["B", "Someday"]]

    # The brainstorm model sees the bin, with ids it can move from.
    async with session_factory() as session:
        context = await build_story_context(session, pid)
    assert "Unsorted (scenes not placed in the story yet) [chapter_id=null]" in context
    assert f"[scene_id={s['B']}]: B" in context


async def test_move_after_a_scene_in_another_chapter_is_a_conflict(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    pid, (_, dos), s = await _story(client)
    proposal = await _proposal(
        session_factory,
        pid,
        [{"op": "move_scene", "scene_id": s["A"], "chapter_id": dos, "after_scene_id": s["B"]}],
    )
    assert (await client.post(f"/api/proposals/{proposal}/accept")).status_code == 409
    outline = (await client.get(f"/api/projects/{pid}/outline")).json()
    assert _titles(outline) == [["A", "B", "C"], ["D"], []]
