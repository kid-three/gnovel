from typing import Any

from httpx import AsyncClient

from app.api.context import MAX_CONTEXT_BYTES


async def _project_id(client: AsyncClient) -> int:
    response = await client.post("/api/projects", json={"title": "Context"})
    project: dict[str, Any] = response.json()
    return int(project["id"])


async def test_upload_list_read_delete(client: AsyncClient) -> None:
    pid = await _project_id(client)
    files = {"file": ("notes.md", b"# Mara\nA harbor pilot.", "text/markdown")}

    uploaded = await client.post(f"/api/projects/{pid}/context", files=files)
    assert uploaded.status_code == 201
    doc = uploaded.json()
    assert doc["filename"] == "notes.md"
    assert doc["content_type"] == "text/markdown"
    assert doc["size_bytes"] == len(b"# Mara\nA harbor pilot.")
    assert "text" not in doc  # The list/summary view leaves the body out.

    listed = (await client.get(f"/api/projects/{pid}/context")).json()
    assert [d["id"] for d in listed] == [doc["id"]]

    full = (await client.get(f"/api/context/{doc['id']}")).json()
    assert full["text"] == "# Mara\nA harbor pilot."

    assert (await client.delete(f"/api/context/{doc['id']}")).status_code == 204
    assert (await client.get(f"/api/projects/{pid}/context")).json() == []


async def test_upload_strips_directories_from_filename(client: AsyncClient) -> None:
    pid = await _project_id(client)
    files = {"file": ("../../etc/plot.txt", b"twist", "text/plain")}
    doc = (await client.post(f"/api/projects/{pid}/context", files=files)).json()
    assert doc["filename"] == "plot.txt"


async def test_upload_rejects_unsupported_type(client: AsyncClient) -> None:
    pid = await _project_id(client)
    files = {"file": ("art.png", b"\x89PNG", "image/png")}
    response = await client.post(f"/api/projects/{pid}/context", files=files)
    assert response.status_code == 415


async def test_upload_rejects_non_utf8(client: AsyncClient) -> None:
    pid = await _project_id(client)
    files = {"file": ("notes.txt", b"\xff\xfe\xfa", "text/plain")}
    response = await client.post(f"/api/projects/{pid}/context", files=files)
    assert response.status_code == 422


async def test_upload_rejects_too_large(client: AsyncClient) -> None:
    pid = await _project_id(client)
    files = {"file": ("big.txt", b"a" * (MAX_CONTEXT_BYTES + 1), "text/plain")}
    response = await client.post(f"/api/projects/{pid}/context", files=files)
    assert response.status_code == 413


async def test_upload_to_missing_project_returns_404(client: AsyncClient) -> None:
    files = {"file": ("notes.txt", b"hi", "text/plain")}
    assert (await client.post("/api/projects/999/context", files=files)).status_code == 404
