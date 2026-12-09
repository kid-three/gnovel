import base64
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
import pytest
from httpx import AsyncClient
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.jobs.queue import get_queue
from app.main import app
from app.models import ImageVersion, UsageRecord
from app.services import storyboard
from app.services.flux import FluxClient, FluxError, get_flux
from tests.conftest import FakeOpenRouter

PNG = b"\x89PNG\r\n\x1a\nfake-image"


class FakeQueue:
    def __init__(self) -> None:
        self.jobs: list[tuple[str, tuple[Any, ...]]] = []

    async def enqueue(self, function: str, *args: Any) -> None:
        self.jobs.append((function, args))


class FakeBFL:
    """Black Forest Labs: submit, one Pending poll, then Ready with a sample URL."""

    def __init__(
        self, final_status: str = "Ready", cost: float | None = None, poll_host_down: bool = False
    ):
        self.poll_host_down = poll_host_down
        self.final_status = final_status
        self.cost = cost
        self.submitted: list[dict[str, Any]] = []
        self.polls = 0

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            assert request.headers["x-key"] == "bfl-test-key"
            self.submitted.append(json.loads(request.content))
            body: dict[str, Any] = {"id": "r1", "polling_url": "https://poll.test/get_result?id=r1"}
            if self.cost is not None:
                body["cost"] = self.cost
            return httpx.Response(200, json=body)
        if request.url.host == "poll.test" and self.poll_host_down:
            raise httpx.ConnectTimeout("no answer", request=request)
        if request.url.host == "poll.test" or request.url.path.endswith("/get_result"):
            self.polls += 1
            if self.polls == 1:
                return httpx.Response(200, json={"id": "r1", "status": "Pending"})
            return httpx.Response(
                200,
                json={
                    "id": "r1",
                    "status": self.final_status,
                    "result": {"sample": "https://delivery.test/s.png", "seed": 42},
                },
            )
        assert request.url.host == "delivery.test"
        return httpx.Response(200, content=PNG, headers={"content-type": "image/png"})

    def client(self, **values: Any) -> FluxClient:
        settings = Settings(_env_file=None, flux_api_key=SecretStr("bfl-test-key"), **values)

        async def no_sleep(_: float) -> None:
            return None

        return FluxClient(settings, transport=httpx.MockTransport(self.handler), sleep=no_sleep)


@pytest.fixture
def queue(client: AsyncClient) -> FakeQueue:
    fake = FakeQueue()
    app.dependency_overrides[get_queue] = lambda: fake
    return fake


@pytest.fixture
def bfl(client: AsyncClient, tmp_path: Path) -> FakeBFL:
    fake = FakeBFL()
    app.dependency_overrides[get_flux] = lambda: fake.client()
    settings = Settings(_env_file=None, media_dir=str(tmp_path))
    app.dependency_overrides[get_settings] = lambda: settings
    return fake


async def make_panels(client: AsyncClient, count: int = 2) -> tuple[int, list[int]]:
    project = (await client.post("/api/projects", json={"title": "Calaveras"})).json()
    await client.put(
        f"/api/projects/{project['id']}/story-bible",
        json={
            "characters": [
                {"name": "Ximena", "description": "25, short black hair, red lucha mask"},
                {"name": "Toño", "description": "old taxi driver"},
            ],
            "locations": [{"name": "Tepito", "description": "crowded market stalls"}],
            "world_rules": [],
            "style_notes": "Inked noir, heavy shadows, limited palette with pink accents",
        },
    )
    chapter = (
        await client.post(f"/api/projects/{project['id']}/chapters", json={"title": "Uno"})
    ).json()
    scene = (
        await client.post(
            f"/api/chapters/{chapter['id']}/scenes",
            json={"title": "El mercado", "summary": "Night in Tepito"},
        )
    ).json()
    panels = [
        (
            await client.post(
                f"/api/scenes/{scene['id']}/panels",
                json={"description": f"Ximena runs, shot {i}", "dialogue": "¡Corre!"},
            )
        ).json()["id"]
        for i in range(count)
    ]
    return project["id"], panels


async def render(
    session_factory: async_sessionmaker[AsyncSession],
    bfl: FakeBFL,
    openrouter: FakeOpenRouter,
    version_id: int,
    media: Path,
) -> ImageVersion:
    async with session_factory() as session:
        return await storyboard.render_version(
            session, bfl.client(), openrouter.client(), version_id, media
        )


def test_clean_prompt_drops_negative_text_sentences() -> None:
    prompt = "A woman runs through a market. Tense mood. No text, no speech bubbles, no captions."
    assert storyboard.clean_prompt(prompt) == "A woman runs through a market. Tense mood."
    assert storyboard.clean_prompt('"Signs are blank."') == "Signs are blank."


def test_describe_panel_includes_only_mentioned_bible_entries() -> None:
    from app.models import Chapter, Panel, Project, Scene, StoryBible

    ctx = storyboard.PanelContext(
        panel=Panel(description="Ximena in Tepito", dialogue="¡Ay!"),
        scene=Scene(title="Night", summary=""),
        chapter=Chapter(title="Uno"),
        project=Project(title="Calaveras"),
        bible=StoryBible(
            characters=[{"name": "Ximena", "description": "red mask"}, {"name": "Toño"}],
            locations=[{"name": "Tepito", "description": "market"}],
            world_rules=[],
            style_notes="noir",
        ),
    )
    text = storyboard.describe_panel(ctx)
    assert "- Ximena: red mask" in text
    assert "Toño" not in text
    assert "- Tepito: market" in text
    # Style notes describe the final art (the artist's job), not the storyboard sketch.
    assert "noir" not in text


async def test_generate_queues_and_worker_renders(
    client: AsyncClient,
    queue: FakeQueue,
    bfl: FakeBFL,
    fake_openrouter: FakeOpenRouter,
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    _, (panel, _) = await make_panels(client)
    response = await client.post(f"/api/panels/{panel}/images", json={"aspect_ratio": "3:4"})
    assert response.status_code == 202
    queued = response.json()
    assert (queued["status"], queued["version"], queued["kind"]) == ("queued", 1, "new")
    assert queued["image_url"] is None
    assert queue.jobs == [("render_image", (queued["id"],))]

    fake_openrouter.reply("A woman in a red lucha mask sprints through market stalls")
    version = await render(session_factory, bfl, fake_openrouter, queued["id"], tmp_path)
    assert version.status == "ready", version.error

    # The utility model wrote the prompt from the panel and the bible, in English.
    sent = fake_openrouter.requests[0]
    assert sent["model"] == "test/utility"
    assert "25, short black hair" in sent["messages"][1]["content"]
    # The prompt is the panel content plus the fixed storyboard sketch style.
    assert bfl.submitted[0]["prompt"].startswith("A woman in a red lucha mask")
    assert bfl.submitted[0]["prompt"].endswith(storyboard.STORYBOARD_STYLE)
    assert version.prompt == "A woman in a red lucha mask sprints through market stalls"
    assert bfl.submitted[0]["aspect_ratio"] == "3:4"
    assert "input_image" not in bfl.submitted[0]

    images = (await client.get(f"/api/panels/{panel}/images")).json()
    assert images[0]["status"] == "ready"
    assert images[0]["seed"] == 42
    assert images[0]["cost_usd"] == "0.040000"
    assert (tmp_path / images[0]["image_url"].removeprefix("/media/")).read_bytes() == PNG

    async with session_factory() as session:
        records = list(await session.scalars(select(UsageRecord).order_by(UsageRecord.id)))
    assert [(r.service, r.task) for r in records] == [
        ("openrouter", "image_prompt"),
        ("flux", "panel_image"),
    ]
    assert records[1].images == 1


async def test_custom_prompt_skips_the_prompt_writer_and_reported_cost_is_used(
    client: AsyncClient,
    queue: FakeQueue,
    bfl: FakeBFL,
    fake_openrouter: FakeOpenRouter,
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    _, (panel, _) = await make_panels(client)
    bfl.cost = 8  # credits = $0.08
    queued = (
        await client.post(f"/api/panels/{panel}/images", json={"prompt": "  my own prompt "})
    ).json()
    version = await render(session_factory, bfl, fake_openrouter, queued["id"], tmp_path)
    assert version.prompt == "my own prompt"
    assert fake_openrouter.requests == []
    assert version.cost_usd == Decimal("0.08")


async def test_edit_sends_the_source_image(
    client: AsyncClient,
    queue: FakeQueue,
    bfl: FakeBFL,
    fake_openrouter: FakeOpenRouter,
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    _, (panel, _) = await make_panels(client)
    first = (await client.post(f"/api/panels/{panel}/images", json={"prompt": "p"})).json()
    await render(session_factory, bfl, fake_openrouter, first["id"], tmp_path)

    response = await client.post(
        f"/api/images/{first['id']}/edits", json={"instruction": "que llueva"}
    )
    assert response.status_code == 202
    edit = response.json()
    assert (edit["kind"], edit["version"], edit["source_version_id"]) == ("edit", 2, first["id"])

    fake_openrouter.reply("Add heavy rain; keep everything else the same.")
    bfl.polls = 0
    version = await render(session_factory, bfl, fake_openrouter, edit["id"], tmp_path)
    assert version.status == "ready", version.error
    assert fake_openrouter.requests[0]["messages"][1]["content"] == "que llueva"
    assert bfl.submitted[1]["prompt"] == "Add heavy rain; keep everything else the same."
    assert base64.b64decode(bfl.submitted[1]["input_image"]) == PNG


async def test_continue_uses_previous_approved_panel(
    client: AsyncClient,
    queue: FakeQueue,
    bfl: FakeBFL,
    fake_openrouter: FakeOpenRouter,
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    _, (first_panel, second_panel) = await make_panels(client)
    response = await client.post(
        f"/api/panels/{second_panel}/images", json={"reference": "previous_panel"}
    )
    assert response.status_code == 409

    v1 = (await client.post(f"/api/panels/{first_panel}/images", json={"prompt": "p"})).json()
    await render(session_factory, bfl, fake_openrouter, v1["id"], tmp_path)
    approved = await client.post(f"/api/images/{v1['id']}/approve")
    assert approved.status_code == 200
    assert approved.json()["panel_cost_usd"] == "0.040000"

    response = await client.post(
        f"/api/panels/{second_panel}/images",
        json={"reference": "previous_panel", "prompt": "Ximena jumps"},
    )
    queued = response.json()
    assert (queued["kind"], queued["source_version_id"]) == ("continue", v1["id"])
    bfl.polls = 0
    await render(session_factory, bfl, fake_openrouter, queued["id"], tmp_path)
    assert bfl.submitted[1]["prompt"].endswith(
        "draw a new scene: Ximena jumps" + storyboard.STORYBOARD_STYLE
    )
    assert base64.b64decode(bfl.submitted[1]["input_image"]) == PNG


async def test_approve_keeps_one_approved_and_lists_it(
    client: AsyncClient,
    queue: FakeQueue,
    bfl: FakeBFL,
    fake_openrouter: FakeOpenRouter,
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    project_id, (panel, _) = await make_panels(client)
    ids = []
    for _ in range(2):
        queued = (await client.post(f"/api/panels/{panel}/images", json={"prompt": "p"})).json()
        bfl.polls = 0
        await render(session_factory, bfl, fake_openrouter, queued["id"], tmp_path)
        ids.append(queued["id"])

    await client.post(f"/api/images/{ids[0]}/approve")
    result = (await client.post(f"/api/images/{ids[1]}/approve")).json()
    assert result["version"]["is_approved"] is True
    assert result["panel_cost_usd"] == "0.080000"
    images = (await client.get(f"/api/panels/{panel}/images")).json()
    assert [i["is_approved"] for i in images] == [True, False]  # newest first

    listed = (await client.get(f"/api/projects/{project_id}/approved-images")).json()
    assert listed == [
        {"panel_id": panel, "version_id": ids[1], "image_url": images[0]["image_url"]}
    ]


async def test_failed_render_is_marked_and_cannot_be_approved(
    client: AsyncClient,
    queue: FakeQueue,
    bfl: FakeBFL,
    fake_openrouter: FakeOpenRouter,
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    _, (panel, _) = await make_panels(client)
    bfl.final_status = "Content Moderated"
    queued = (await client.post(f"/api/panels/{panel}/images", json={"prompt": "p"})).json()
    version = await render(session_factory, bfl, fake_openrouter, queued["id"], tmp_path)
    assert version.status == "failed"
    assert "content moderation" in version.error
    assert (await client.post(f"/api/images/{queued['id']}/approve")).status_code == 409


async def test_delete_removes_the_file(
    client: AsyncClient,
    queue: FakeQueue,
    bfl: FakeBFL,
    fake_openrouter: FakeOpenRouter,
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    _, (panel, _) = await make_panels(client)
    queued = (await client.post(f"/api/panels/{panel}/images", json={"prompt": "p"})).json()
    version = await render(session_factory, bfl, fake_openrouter, queued["id"], tmp_path)
    path = tmp_path / version.image_path
    assert path.exists()
    assert (await client.delete(f"/api/images/{queued['id']}")).status_code == 204
    assert not path.exists()
    assert (await client.get(f"/api/panels/{panel}/images")).json() == []


async def test_unreachable_polling_host_falls_back_to_the_main_api(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    bfl = FakeBFL(poll_host_down=True)
    async with session_factory() as session:
        image = await bfl.client().generate(session, prompt="A harbor", aspect_ratio="4:3")
    assert image.data == PNG
    assert bfl.polls == 2  # Both polls went to api.bfl.ai/v1/get_result?id=r1.


async def test_timeout_names_the_step(session_factory: async_sessionmaker[AsyncSession]) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    settings = Settings(_env_file=None, flux_api_key=SecretStr("bfl-test-key"))
    client = FluxClient(settings, transport=httpx.MockTransport(handler))
    async with session_factory() as session:
        with pytest.raises(FluxError, match="timed out while sending the request"):
            await client.generate(session, prompt="A harbor", aspect_ratio="4:3")


async def test_generate_without_flux_key_is_503(client: AsyncClient, queue: FakeQueue) -> None:
    _, (panel, _) = await make_panels(client)
    app.dependency_overrides[get_flux] = lambda: FluxClient(Settings(_env_file=None))
    response = await client.post(f"/api/panels/{panel}/images", json={})
    assert response.status_code == 503
    assert queue.jobs == []


async def test_draft_prompt(client: AsyncClient, fake_openrouter: FakeOpenRouter) -> None:
    _, (panel, _) = await make_panels(client)
    fake_openrouter.reply('"Wide shot of a masked woman running"')
    response = await client.post(f"/api/panels/{panel}/image-prompt")
    assert response.json() == {"prompt": "Wide shot of a masked woman running"}
