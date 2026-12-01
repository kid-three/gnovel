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


def _docx_bytes() -> bytes:
    import io

    import docx

    document = docx.Document()
    document.add_paragraph("Capítulo uno: Ximena llega a Tepito.")
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "XIMENA"
    table.rows[0].cells[1].text = "¡Órale!"
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _pdf_bytes(text: str) -> bytes:
    """A one-page PDF with a text layer (offsets are computed so the xref is valid)."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    return bytes(out)


async def test_upload_word_and_pdf_extracts_text(client: AsyncClient) -> None:
    project = (await client.post("/api/projects", json={"title": "Calaveras"})).json()
    url = f"/api/projects/{project['id']}/context"

    response = await client.post(url, files={"file": ("borrador.docx", _docx_bytes(), "x")})
    assert response.status_code == 201
    doc = (await client.get(f"/api/context/{response.json()['id']}")).json()
    assert "Ximena llega a Tepito" in doc["text"]
    assert "XIMENA | ¡Órale!" in doc["text"]

    response = await client.post(
        url, files={"file": ("notas.pdf", _pdf_bytes("Ximena es luchadora"), "application/pdf")}
    )
    assert response.status_code == 201
    doc = (await client.get(f"/api/context/{response.json()['id']}")).json()
    assert "Ximena es luchadora" in doc["text"]


async def test_upload_rejects_broken_or_textless_files(client: AsyncClient) -> None:
    project = (await client.post("/api/projects", json={"title": "Calaveras"})).json()
    url = f"/api/projects/{project['id']}/context"
    response = await client.post(url, files={"file": ("broken.docx", b"not a zip", "x")})
    assert response.status_code == 422
    assert response.json()["detail"] == "Could not read this Word file"
    response = await client.post(url, files={"file": ("scan.pdf", _pdf_bytes(""), "x")})
    assert response.status_code == 422
    assert "no text layer" in response.json()["detail"]
