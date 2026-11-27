from typing import Any

from httpx import AsyncClient


async def _project(client: AsyncClient) -> dict[str, Any]:
    response = await client.post("/api/projects", json={"title": "Outline test"})
    result: dict[str, Any] = response.json()
    return result


async def test_build_and_read_outline_tree(client: AsyncClient) -> None:
    project = await _project(client)
    pid = project["id"]

    ch1 = (await client.post(f"/api/projects/{pid}/chapters", json={"title": "Arrival"})).json()
    ch2 = (await client.post(f"/api/projects/{pid}/chapters", json={"title": "Storm"})).json()
    assert (ch1["position"], ch2["position"]) == (0, 1)

    scene = (await client.post(f"/api/chapters/{ch1['id']}/scenes", json={"title": "Pier"})).json()
    p1 = (
        await client.post(f"/api/scenes/{scene['id']}/panels", json={"description": "Fog"})
    ).json()
    p2 = (
        await client.post(
            f"/api/scenes/{scene['id']}/panels", json={"description": "Ship", "dialogue": "Land!"}
        )
    ).json()
    assert (p1["position"], p2["position"]) == (0, 1)

    outline = (await client.get(f"/api/projects/{pid}/outline")).json()
    assert [c["title"] for c in outline["chapters"]] == ["Arrival", "Storm"]
    first = outline["chapters"][0]
    assert [s["title"] for s in first["scenes"]] == ["Pier"]
    assert [p["description"] for p in first["scenes"][0]["panels"]] == ["Fog", "Ship"]
    assert first["scenes"][0]["panels"][1]["dialogue"] == "Land!"
    assert outline["chapters"][1]["scenes"] == []


async def test_positions_are_per_parent(client: AsyncClient) -> None:
    a = await _project(client)
    b = await _project(client)
    ch_a = (await client.post(f"/api/projects/{a['id']}/chapters", json={"title": "A"})).json()
    ch_b = (await client.post(f"/api/projects/{b['id']}/chapters", json={"title": "B"})).json()
    assert ch_a["position"] == 0
    assert ch_b["position"] == 0


async def test_update_and_delete_items(client: AsyncClient) -> None:
    project = await _project(client)
    chapter = (
        await client.post(f"/api/projects/{project['id']}/chapters", json={"title": "Ch"})
    ).json()
    scene = (
        await client.post(f"/api/chapters/{chapter['id']}/scenes", json={"title": "Sc"})
    ).json()
    panel = (await client.post(f"/api/scenes/{scene['id']}/panels", json={})).json()

    updated = await client.patch(f"/api/panels/{panel['id']}", json={"dialogue": "Hello"})
    assert updated.json()["dialogue"] == "Hello"
    renamed = await client.patch(f"/api/scenes/{scene['id']}", json={"summary": "Quiet"})
    assert renamed.json()["summary"] == "Quiet"
    assert renamed.json()["title"] == "Sc"

    assert (await client.delete(f"/api/scenes/{scene['id']}")).status_code == 204
    outline = (await client.get(f"/api/projects/{project['id']}/outline")).json()
    assert outline["chapters"][0]["scenes"] == []
    assert (await client.delete(f"/api/panels/{panel['id']}")).status_code == 404


async def test_create_under_missing_parent_returns_404(client: AsyncClient) -> None:
    assert (await client.post("/api/projects/999/chapters", json={"title": "x"})).status_code == 404
    assert (await client.post("/api/chapters/999/scenes", json={"title": "x"})).status_code == 404
    assert (await client.post("/api/scenes/999/panels", json={})).status_code == 404
