"""Deep tasks (review, import, translate), usage summaries and the artist export."""

import io
import json
import zipfile
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.jobs.queue import get_queue
from app.main import app
from app.models import ImageVersion, UsageRecord
from app.services import deep_tasks
from app.services.openrouter import OpenRouterClient, get_openrouter
from tests.conftest import FakeOpenRouter


class FakeQueue:
    def __init__(self) -> None:
        self.jobs: list[tuple[str, tuple[Any, ...]]] = []

    async def enqueue(self, function: str, *args: Any) -> None:
        self.jobs.append((function, args))


@pytest.fixture
def queue(client: AsyncClient) -> FakeQueue:
    fake = FakeQueue()
    app.dependency_overrides[get_queue] = lambda: fake
    return fake


async def make_story(client: AsyncClient) -> dict[str, int]:
    project = (await client.post("/api/projects", json={"title": "Calaveras"})).json()
    pid = project["id"]
    c1 = (await client.post(f"/api/projects/{pid}/chapters", json={"title": "Uno"})).json()
    c2 = (await client.post(f"/api/projects/{pid}/chapters", json={"title": "Dos"})).json()
    scene = (
        await client.post(f"/api/chapters/{c2['id']}/scenes", json={"title": "Mercado"})
    ).json()
    panel = (
        await client.post(
            f"/api/scenes/{scene['id']}/panels",
            json={"description": "Ximena runs", "dialogue": "¡Órale, güey, córrele!"},
        )
    ).json()
    return {"project": pid, "c1": c1["id"], "c2": c2["id"], "panel": panel["id"]}


async def run_job(
    session_factory: async_sessionmaker[AsyncSession],
    fake: FakeOpenRouter,
    job: tuple[str, tuple[Any, ...]],
) -> None:
    name, args = job
    assert name == "run_deep_task"
    async with session_factory() as session:
        await deep_tasks.run(session, fake.client(), *args)


# --- Deep tasks ---------------------------------------------------------------------


async def test_translate_chapter_proposes_dialogue_en(
    client: AsyncClient,
    queue: FakeQueue,
    fake_openrouter: FakeOpenRouter,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    ids = await make_story(client)
    response = await client.post(f"/api/chapters/{ids['c2']}/translate")
    assert response.status_code == 202
    log = response.json()
    assert log["channel"] == "translate"
    assert log["title"] == "Translate to English: chapter 2, Dos"
    assert queue.jobs == [("run_deep_task", (log["id"], "translate", ids["c2"]))]

    # Before the worker finishes, the session holds only the request.
    detail = (await client.get(f"/api/sessions/{log['id']}")).json()
    assert [m["role"] for m in detail["messages"]] == ["user"]

    fake_openrouter.reply(
        json.dumps(
            {
                "reply": "Kept 'güey' since readers follow it from context.",
                "proposals": [
                    {
                        "summary": "English dialogue for Mercado",
                        "operations": [
                            {
                                "op": "update_panel",
                                "panel_id": ids["panel"],
                                "dialogue_en": "Come on, güey, run!",
                            }
                        ],
                    }
                ],
            }
        )
    )
    await run_job(session_factory, fake_openrouter, queue.jobs[0])

    sent = fake_openrouter.requests[0]
    assert sent["model"] == "test/deep"
    assert "dialogue_en" in sent["messages"][0]["content"]
    assert f"chapter_id={ids['c2']}" in sent["messages"][1]["content"]
    assert "¡Órale, güey, córrele!" in sent["messages"][0]["content"]

    detail = (await client.get(f"/api/sessions/{log['id']}")).json()
    assert detail["messages"][1]["content"].startswith("Kept 'güey'")
    proposal = detail["proposals"][0]
    assert (await client.post(f"/api/proposals/{proposal['id']}/accept")).status_code == 200
    outline = (await client.get(f"/api/projects/{ids['project']}/outline")).json()
    panel = outline["chapters"][1]["scenes"][0]["panels"][0]
    assert panel["dialogue"] == "¡Órale, güey, córrele!"
    assert panel["dialogue_en"] == "Come on, güey, run!"

    cost = (await client.get(f"/api/sessions/{log['id']}/cost")).json()
    assert cost == {"session_id": log["id"], "cost_usd": "0.001200", "calls": 1}


async def test_review_includes_notes_and_uses_review_task(
    client: AsyncClient,
    queue: FakeQueue,
    fake_openrouter: FakeOpenRouter,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    ids = await make_story(client)
    await client.post(
        f"/api/projects/{ids['project']}/context",
        files={"file": ("notes.md", b"Ximena es luchadora.", "text/markdown")},
    )
    log = (await client.post(f"/api/chapters/{ids['c1']}/review")).json()
    assert log["title"] == "Review chapter 1, Uno"
    fake_openrouter.reply(json.dumps({"reply": "Strong opening; the middle drags."}))
    await run_job(session_factory, fake_openrouter, queue.jobs[0])
    assert "Ximena es luchadora." in fake_openrouter.requests[0]["messages"][0]["content"]
    async with session_factory() as session:
        record = await session.get(UsageRecord, 1)
    assert record is not None
    assert (record.task, record.mode, record.session_log_id) == (
        "chapter_review",
        "deep_reasoning",
        log["id"],
    )


async def test_import_sends_the_whole_writing_and_needs_documents(
    client: AsyncClient,
    queue: FakeQueue,
    fake_openrouter: FakeOpenRouter,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    ids = await make_story(client)
    response = await client.post(f"/api/projects/{ids['project']}/import", json={})
    assert response.status_code == 409

    long_text = "Capítulo 1. " + "La lucha sigue. " * 10_000  # beyond the brainstorm budget
    doc = (
        await client.post(
            f"/api/projects/{ids['project']}/context",
            files={"file": ("borrador.txt", long_text.encode(), "text/plain")},
        )
    ).json()
    log = (await client.post(f"/api/projects/{ids['project']}/import", json={})).json()
    assert (log["channel"], log["title"]) == ("import", "Import borrador.txt")
    assert queue.jobs[0] == ("run_deep_task", (log["id"], "import", None, None))

    fake_openrouter.reply(
        json.dumps(
            {
                "reply": "Found two characters.",
                "proposals": [
                    {
                        "summary": "Story bible",
                        "operations": [
                            {"op": "upsert_character", "name": "Ximena", "description": "luchadora"}
                        ],
                    }
                ],
            }
        )
    )
    await run_job(session_factory, fake_openrouter, queue.jobs[0])
    user_content = fake_openrouter.requests[0]["messages"][1]["content"]
    assert user_content.startswith("Import this writing:")
    assert len(user_content) > 150_000  # not cut to the 60k brainstorm budget
    detail = (await client.get(f"/api/sessions/{log['id']}")).json()
    assert detail["proposals"][0]["summary"] == "Story bible"

    # Importing chosen documents only.
    await client.post(f"/api/projects/{ids['project']}/import", json={"document_ids": [doc["id"]]})
    assert queue.jobs[1][1][3] == [doc["id"]]


async def test_task_failure_is_reported_in_the_session(
    client: AsyncClient,
    queue: FakeQueue,
    fake_openrouter: FakeOpenRouter,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    ids = await make_story(client)
    log = (await client.post(f"/api/chapters/{ids['c1']}/review")).json()
    # No reply queued: the fake answers 500.
    await run_job(session_factory, fake_openrouter, queue.jobs[0])
    detail = (await client.get(f"/api/sessions/{log['id']}")).json()
    assert detail["messages"][1]["content"].startswith("Sorry, this task failed: OpenRouter error")


async def test_tasks_need_a_deep_model(client: AsyncClient, queue: FakeQueue) -> None:
    ids = await make_story(client)
    app.dependency_overrides[get_openrouter] = lambda: OpenRouterClient(Settings(_env_file=None))
    response = await client.post(f"/api/chapters/{ids['c1']}/review")
    assert response.status_code == 503
    assert queue.jobs == []


# --- Usage --------------------------------------------------------------------------


async def test_usage_summary_groups_costs(
    client: AsyncClient,
    fake_openrouter: FakeOpenRouter,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    ids = await make_story(client)
    log = (await client.post(f"/api/projects/{ids['project']}/sessions", json={})).json()
    fake_openrouter.reply(json.dumps({"reply": "Hola"}), cost=0.01)
    await client.post(f"/api/sessions/{log['id']}/messages", json={"content": "Hola"})
    async with session_factory() as session:
        session.add_all(
            [
                UsageRecord(
                    service="flux",
                    mode="image",
                    model="flux-kontext-pro",
                    task="panel_image",
                    project_id=ids["project"],
                    images=1,
                    cost_usd=Decimal("0.04"),
                ),
                UsageRecord(service="deepgram", mode="stt", cost_usd=Decimal("0.002")),
            ]
        )
        await session.commit()

    summary = (await client.get("/api/usage", params={"days": 7})).json()
    assert summary["total_usd"] == "0.052000"
    assert summary["calls"] == 3
    assert summary["by_service"][0] == {"key": "flux", "cost_usd": "0.040000", "calls": 1}
    assert {g["key"] for g in summary["by_task"]} == {"panel_image", "brainstorm", "—"}
    assert len(summary["by_day"]) == 1
    assert summary["top_sessions"][0]["session_id"] == log["id"]
    assert len(summary["recent"]) == 3

    project_only = (
        await client.get("/api/usage", params={"project_id": ids["project"], "days": 7})
    ).json()
    assert project_only["total_usd"] == "0.050000"
    all_time = (await client.get("/api/usage", params={"days": 0})).json()
    assert (all_time["days"], all_time["calls"]) == (None, 3)


# --- Export -------------------------------------------------------------------------


@pytest.mark.parametrize("language", ["es", "en", "both"])
async def test_export_zip(
    client: AsyncClient,
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
    language: str,
) -> None:
    settings = Settings(_env_file=None, media_dir=str(tmp_path))
    app.dependency_overrides[get_settings] = lambda: settings
    ids = await make_story(client)
    await client.put(
        f"/api/projects/{ids['project']}/story-bible",
        json={
            "characters": [{"name": "Ximena", "description": "luchadora"}],
            "locations": [],
            "world_rules": ["Masks are sacred"],
            "style_notes": "noir",
        },
    )
    image = tmp_path / "projects/1/panels/1/v1-1.png"
    image.parent.mkdir(parents=True)
    image.write_bytes(b"\x89PNG-approved")
    async with session_factory() as session:
        session.add(
            ImageVersion(
                panel_id=ids["panel"],
                version=1,
                prompt="p",
                image_path="projects/1/panels/1/v1-1.png",
                status="ready",
                is_approved=True,
            )
        )
        await session.commit()

    response = await client.get(
        f"/api/projects/{ids['project']}/export", params={"language": language}
    )
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    suffix = {"es": "es", "en": "en", "both": "es-en"}[language]
    assert f'filename="calaveras-{suffix}.zip"' in response.headers["content-disposition"]

    archive = zipfile.ZipFile(io.BytesIO(response.content))
    assert set(archive.namelist()) == {
        "images/c02-s01-p01.png",
        "script.md",
        "script.html",
        "story-bible.md",
        "README.txt",
    }
    assert archive.read("images/c02-s01-p01.png") == b"\x89PNG-approved"
    script = archive.read("script.md").decode()
    assert "## Chapter 2: Dos" in script
    assert "![Panel c02-s01-p01](images/c02-s01-p01.png)" in script
    if language == "es":
        assert "¡Órale, güey, córrele!" in script
        assert "not translated" not in script
    if language == "en":
        assert "¡Órale" not in script
        assert "[not translated yet]" in script
    if language == "both":
        assert "Diálogo (ES)" in script and "Dialogue (EN)" in script
    assert "Masks are sacred" in archive.read("story-bible.md").decode()
    assert '<img src="images/c02-s01-p01.png"' in archive.read("script.html").decode()
