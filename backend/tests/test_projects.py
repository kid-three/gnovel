from httpx import AsyncClient


async def test_create_list_get_project(client: AsyncClient) -> None:
    created = await client.post(
        "/api/projects", json={"title": "Night Harbor", "logline": "A port"}
    )
    assert created.status_code == 201
    project = created.json()
    assert project["title"] == "Night Harbor"
    assert project["logline"] == "A port"

    listed = await client.get("/api/projects")
    assert [p["id"] for p in listed.json()] == [project["id"]]

    fetched = await client.get(f"/api/projects/{project['id']}")
    assert fetched.json()["title"] == "Night Harbor"


async def test_create_project_requires_title(client: AsyncClient) -> None:
    response = await client.post("/api/projects", json={"title": ""})
    assert response.status_code == 422


async def test_update_project(client: AsyncClient) -> None:
    project = (await client.post("/api/projects", json={"title": "Old"})).json()
    response = await client.patch(f"/api/projects/{project['id']}", json={"title": "New"})
    assert response.status_code == 200
    assert response.json()["title"] == "New"
    assert response.json()["logline"] == ""


async def test_delete_project_cascades(client: AsyncClient) -> None:
    project = (await client.post("/api/projects", json={"title": "Gone"})).json()
    chapter = (
        await client.post(f"/api/projects/{project['id']}/chapters", json={"title": "Ch 1"})
    ).json()

    assert (await client.delete(f"/api/projects/{project['id']}")).status_code == 204
    assert (await client.get(f"/api/projects/{project['id']}")).status_code == 404
    # The chapter went with it.
    response = await client.patch(f"/api/chapters/{chapter['id']}", json={"title": "x"})
    assert response.status_code == 404


async def test_missing_project_returns_404(client: AsyncClient) -> None:
    assert (await client.get("/api/projects/999")).status_code == 404
    assert (await client.get("/api/projects/999/outline")).status_code == 404


async def test_story_bible_created_with_project_and_replaceable(client: AsyncClient) -> None:
    project = (await client.post("/api/projects", json={"title": "Bible"})).json()
    url = f"/api/projects/{project['id']}/story-bible"

    empty = (await client.get(url)).json()
    assert empty["characters"] == []
    assert empty["style_notes"] == ""

    bible = {
        "characters": [{"name": "Mara", "description": "Harbor pilot"}],
        "locations": [{"name": "The Docks", "description": ""}],
        "world_rules": ["Fog hides the dead"],
        "style_notes": "Heavy inks, muted teal",
    }
    replaced = await client.put(url, json=bible)
    assert replaced.status_code == 200
    assert (await client.get(url)).json()["characters"] == bible["characters"]
    assert (await client.get(url)).json()["world_rules"] == ["Fog hides the dead"]


async def test_story_bible_rejects_unnamed_character(client: AsyncClient) -> None:
    project = (await client.post("/api/projects", json={"title": "Bible"})).json()
    response = await client.put(
        f"/api/projects/{project['id']}/story-bible", json={"characters": [{"name": ""}]}
    )
    assert response.status_code == 422
