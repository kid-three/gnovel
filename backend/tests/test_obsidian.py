import json
from pathlib import Path

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.main import app
from app.services import obsidian
from app.services.obsidian import MARKER, author_part, safe_name, sync_all
from tests.conftest import FakeOpenRouter
from tests.test_step6 import FakeQueue, queue, run_job  # noqa: F401

BASE = "Graphic Novel/Huitzil - Battlefield"


@pytest.fixture(autouse=True)
def no_settle(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Record the wait for new folders instead of sleeping."""
    waits: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        waits.append(seconds)

    monkeypatch.setattr("app.services.obsidian.asyncio.sleep", fake_sleep)
    return waits


@pytest.fixture
def vault(client: AsyncClient, tmp_path: Path) -> Path:
    settings = Settings(_env_file=None, obsidian_vault_dir=str(tmp_path))
    app.dependency_overrides[get_settings] = lambda: settings
    return tmp_path


async def _story(client: AsyncClient) -> int:
    pid = (
        await client.post(
            "/api/projects", json={"title": "huitzil: battlefield", "logline": "Una guerra"}
        )
    ).json()["id"]
    await client.put(
        f"/api/projects/{pid}/story-bible",
        json={
            "characters": [
                {"name": "Ximena", "description": "25, red lucha mask"},
                {"name": "Toño", "description": "old taxi driver"},
                {"name": "Bonifacio 'El Chulo' Echeverría", "description": "narco boss"},
            ],
            "locations": [
                {"name": "Tepito", "description": "market"},
                {"name": "Teotihuacán", "description": "pyramids"},
            ],
            "world_rules": ["No guns in Tepito"],
            "style_notes": "Inked noir",
        },
    )
    chapter = (await client.post(f"/api/projects/{pid}/chapters", json={"title": "Uno"})).json()
    scene = (
        await client.post(
            f"/api/chapters/{chapter['id']}/scenes",
            json={
                "title": "La caravana",
                "summary": "Ximena crosses Tepito; el chulo watches. Far off, Teotihuacan.",
            },
        )
    ).json()
    await client.post(
        f"/api/scenes/{scene['id']}/panels",
        json={"description": "Wide street", "dialogue": "¡Corre, Toño!"},
    )
    await client.post(f"/api/projects/{pid}/unsorted/scenes", json={"title": "La promesa"})
    return int(pid)


async def test_sync_writes_linked_notes(client: AsyncClient, vault: Path) -> None:
    pid = await _story(client)
    status = (
        await client.put(f"/api/projects/{pid}/obsidian", json={"folder": "Huitzil: Battlefield"})
    ).json()
    assert status["folder"] == "Huitzil Battlefield"  # ":" is not allowed in Obsidian names.
    status = (
        await client.put(f"/api/projects/{pid}/obsidian", json={"folder": "Huitzil - Battlefield"})
    ).json()
    assert status == {
        "available": True,
        "folder": "Huitzil - Battlefield",
        "vault_path": BASE,
        "synced_at": None,
    }

    result = (await client.post(f"/api/projects/{pid}/obsidian/sync")).json()
    assert sorted(result["written"]) == [
        "Characters/Bonifacio 'El Chulo' Echeverría.md",
        "Characters/Toño.md",
        "Characters/Ximena.md",
        "Outline.md",
        "Places/Teotihuacán.md",
        "Places/Tepito.md",
        "World.md",
        "huitzil battlefield.md",
    ]
    assert result["status"]["synced_at"] is not None

    root = vault / "Huitzil - Battlefield"
    outline = (root / "Outline.md").read_text()
    assert outline.startswith('---\ngnovel: outline\nproject: "huitzil: battlefield"\n---')
    assert "## Part 1: Uno" in outline and "# Outline\n" in outline
    assert "### 1.1 La caravana" in outline
    # Who and where, found by name in the scene and its panels, with full vault paths.
    assert f"**Who:** [[{BASE}/Characters/Ximena|Ximena]], [[{BASE}/Characters/Toño|Toño]]" in (
        outline
    )
    # A quoted nickname and an unaccented spelling count as mentions.
    assert f"[[{BASE}/Characters/Bonifacio 'El Chulo' Echeverría|" in outline
    assert f"**Where:** [[{BASE}/Places/Tepito|Tepito]], [[{BASE}/Places/Teotihuacán|" in outline
    assert "1. Wide street — “¡Corre, Toño!”" in outline
    assert "## Unsorted" in outline and "### U.1 La promesa" in outline
    assert outline.endswith(f"{MARKER}\n## My notes\n")

    ximena = (root / "Characters/Ximena.md").read_text()
    assert "25, red lucha mask" in ximena
    assert f"- [[{BASE}/Outline#1.1 La caravana|1.1 La caravana]]" in ximena
    world = (root / "World.md").read_text()
    assert "- No guns in Tepito" in world and "Inked noir" in world


async def test_my_notes_survive_and_unchanged_files_are_not_rewritten(
    client: AsyncClient, vault: Path, no_settle: list[float]
) -> None:
    pid = await _story(client)
    await client.put(f"/api/projects/{pid}/obsidian", json={"folder": "Huitzil"})
    await client.post(f"/api/projects/{pid}/obsidian/sync")
    # New folders: wait for the bridge to watch them before writing into them.
    assert no_settle == [obsidian.FOLDER_SETTLE_SECONDS]
    note = vault / "Huitzil/Characters/Ximena.md"
    note.write_text(note.read_text() + "She hates the rain.\n")

    again = (await client.post(f"/api/projects/{pid}/obsidian/sync")).json()
    assert again["written"] == [] and again["unchanged"] == 8
    assert len(no_settle) == 1  # Existing folders: no wait.

    bible = (await client.get(f"/api/projects/{pid}/story-bible")).json()
    bible["characters"][0]["description"] = "26, red lucha mask"
    await client.put(f"/api/projects/{pid}/story-bible", json=bible)
    changed = (await client.post(f"/api/projects/{pid}/obsidian/sync")).json()
    assert changed["written"] == ["Characters/Ximena.md"]
    text = note.read_text()
    assert "26, red lucha mask" in text and "25," not in text
    assert text.endswith(f"{MARKER}\n## My notes\nShe hates the rain.\n")


async def test_a_note_the_author_made_first_is_kept_below_the_marker(
    client: AsyncClient, vault: Path
) -> None:
    pid = await _story(client)
    await client.put(f"/api/projects/{pid}/obsidian", json={"folder": "Huitzil"})
    (vault / "Huitzil/Places").mkdir(parents=True)
    (vault / "Huitzil/Places/Tepito.md").write_text("My own Tepito research\n")
    await client.post(f"/api/projects/{pid}/obsidian/sync")
    text = (vault / "Huitzil/Places/Tepito.md").read_text()
    assert text.index("# Tepito") < text.index(MARKER) < text.index("My own Tepito research")


async def test_sync_needs_a_vault_and_a_folder(client: AsyncClient, vault: Path) -> None:
    pid = await _story(client)
    response = await client.post(f"/api/projects/{pid}/obsidian/sync")
    assert response.status_code == 409
    assert "Choose an Obsidian folder" in response.json()["detail"]

    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None)
    status = (await client.get(f"/api/projects/{pid}/obsidian")).json()
    assert status["available"] is False
    await client.put(f"/api/projects/{pid}/obsidian", json={"folder": "Huitzil"})
    assert (await client.post(f"/api/projects/{pid}/obsidian/sync")).status_code == 409
    off = (await client.put(f"/api/projects/{pid}/obsidian", json={"folder": None})).json()
    assert off["folder"] is None


def test_safe_name() -> None:
    assert safe_name("huitzil: battlefield") == "huitzil battlefield"
    assert safe_name("  ..Señor [El] #1 / 2?  ") == "Señor El 1 2"
    assert safe_name(":::") == ""


async def test_worker_sync_all_writes_only_projects_with_a_folder(
    client: AsyncClient, vault: Path, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    with_folder = await _story(client)
    await _story(client)  # No folder: skipped.
    await client.put(f"/api/projects/{with_folder}/obsidian", json={"folder": "Huitzil"})
    async with session_factory() as session:
        await sync_all(session, Settings(_env_file=None, obsidian_vault_dir=str(vault)))
    assert [p.name for p in vault.iterdir()] == ["Huitzil"]  # noqa: ASYNC240
    assert (vault / "Huitzil/Outline.md").exists()


# --- Import from Obsidian -------------------------------------------------------------


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


async def _synced(client: AsyncClient, vault: Path) -> tuple[int, Path]:
    pid = await _story(client)
    await client.put(f"/api/projects/{pid}/obsidian", json={"folder": "Huitzil"})
    await client.post(f"/api/projects/{pid}/obsidian/sync")
    return pid, vault / "Huitzil"


def test_author_part() -> None:
    assert author_part(f"generated\n{MARKER}\n\n## My notes\n\nGods.\n") == "Gods."
    assert author_part(f"generated\n{MARKER}\n\n## My notes\n\n") == ""
    assert author_part("# My own note\n\nOnyxium.\n") == "# My own note\n\nOnyxium."


async def test_notes_lists_my_notes_and_the_authors_own(client: AsyncClient, vault: Path) -> None:
    pid, folder = await _synced(client, vault)
    hub = folder / "huitzil battlefield.md"
    hub.write_text(hub.read_text() + "The four Tezcatlipocas.\n", encoding="utf-8")
    _write(vault / "Onyxum.md", "Crystals that overload.")
    _write(vault / "Empty.md", "  \n")
    _write(vault / ".obsidian/workspace.md", "hidden")
    _write(vault / "Other/Outline.md", f"x\n{MARKER}\n\n## My notes\n\nNot ours.")
    other = (await client.post("/api/projects", json={"title": "Other"})).json()["id"]
    await client.put(f"/api/projects/{other}/obsidian", json={"folder": "Other"})

    notes = (await client.get(f"/api/projects/{pid}/obsidian/notes")).json()
    assert [(n["path"], n["kind"], n["status"]) for n in notes] == [
        ("Huitzil/huitzil battlefield.md", "my_notes", "new"),
        ("Onyxum.md", "note", "new"),
    ]
    assert notes[0]["preview"] == "The four Tezcatlipocas."


async def test_notes_need_a_folder(client: AsyncClient, vault: Path) -> None:
    pid = await _story(client)
    assert (await client.get(f"/api/projects/{pid}/obsidian/notes")).status_code == 409


async def test_import_sends_notes_to_the_deep_model_and_marks_them(
    client: AsyncClient,
    vault: Path,
    queue: FakeQueue,  # noqa: F811
    fake_openrouter: FakeOpenRouter,
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    pid, folder = await _synced(client, vault)
    hub = folder / "huitzil battlefield.md"
    hub.write_text(
        hub.read_text() + "Tezcat can be tied to the origin of onyxium.\n", encoding="utf-8"
    )
    _write(vault / "Onyxum.md", "Crystals that overload.")

    missing = await client.post(f"/api/projects/{pid}/obsidian/import", json={"paths": ["Nope.md"]})
    assert missing.status_code == 409

    paths = ["Huitzil/huitzil battlefield.md", "Onyxum.md"]
    response = await client.post(f"/api/projects/{pid}/obsidian/import", json={"paths": paths})
    assert response.status_code == 202
    log = response.json()
    assert log["channel"] == "obsidian"
    assert log["title"] == "Obsidian: huitzil battlefield, Onyxum"
    assert queue.jobs == [("run_deep_task", (log["id"], "obsidian"))]

    notes = (await client.get(f"/api/projects/{pid}/obsidian/notes")).json()
    assert {n["status"] for n in notes} == {"imported"}

    fake_openrouter.reply(
        json.dumps(
            {
                "reply": "Should Tezcat create onyxium, or only find it?",
                "proposals": [
                    {
                        "summary": "Add Tezcatlipoca",
                        "operations": [
                            {
                                "op": "upsert_character",
                                "name": "Tezcatlipoca",
                                "description": "Smoking mirror; tied to onyxium",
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
    user = sent["messages"][-1]["content"]
    assert "## Huitzil/huitzil battlefield.md (my notes)" in user
    assert "Tezcat can be tied to the origin of onyxium." in user
    assert "## Onyxum.md\nCrystals that overload." in user
    detail = (await client.get(f"/api/sessions/{log['id']}")).json()
    assert detail["proposals"][0]["summary"] == "Add Tezcatlipoca"

    # The next sync says the notes were imported; an edit afterwards shows as changed.
    await client.post(f"/api/projects/{pid}/obsidian/sync")
    text = hub.read_text()
    assert "imported into the app on" in text.split(MARKER)[0]
    assert text.endswith("Tezcat can be tied to the origin of onyxium.\n")
    assert (vault / "Onyxum.md").read_text() == "Crystals that overload."  # Not ours to edit.

    hub.write_text(text + "Xipe Totec too.\n", encoding="utf-8")
    notes = (await client.get(f"/api/projects/{pid}/obsidian/notes")).json()
    assert [n["status"] for n in notes] == ["changed", "imported"]
    await client.post(f"/api/projects/{pid}/obsidian/sync")
    assert "changed them since" in hub.read_text().split(MARKER)[0]
