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
from app.services.openrouter import OpenRouterClient, OpenRouterError, get_openrouter
from tests.conftest import FakeOpenRouter

PNG = b"\x89PNG\r\n\x1a\nfake-image"


class FakeQueue:
    def __init__(self) -> None:
        self.jobs: list[tuple[str, tuple[Any, ...]]] = []

    async def enqueue(self, function: str, *args: Any) -> None:
        self.jobs.append((function, args))


class FakeImages:
    """OpenRouter image calls; text calls (the prompt writer) go to FakeOpenRouter."""

    def __init__(self, openrouter: FakeOpenRouter) -> None:
        self.openrouter = openrouter
        self.submitted: list[dict[str, Any]] = []
        self.cost: float | None = 0.04
        self.content_type = "image/png"
        self.no_image_text: str | None = None  # Set to make the model answer without an image.

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if "modalities" not in body:
            return self.openrouter.handler(request)
        assert request.headers["authorization"] == "Bearer sk-test-key"
        self.submitted.append(body)
        url = f"data:{self.content_type};base64,{base64.b64encode(PNG).decode()}"
        message: dict[str, Any] = {"role": "assistant", "content": ""}
        if self.no_image_text is None:
            message["images"] = [{"type": "image_url", "image_url": {"url": url}}]
        else:
            message["content"] = self.no_image_text
        usage: dict[str, Any] = {"prompt_tokens": 300, "completion_tokens": 1290}
        if self.cost is not None:
            usage["cost"] = self.cost
        return httpx.Response(
            200, json={"model": body["model"], "choices": [{"message": message}], "usage": usage}
        )

    def client(self, **overrides: Any) -> OpenRouterClient:
        values: dict[str, Any] = {
            "openrouter_api_key": SecretStr("sk-test-key"),
            "openrouter_model_utility": "test/utility",
            "openrouter_model_image": "test/image",
            **overrides,
        }

        async def no_sleep(_: float) -> None:
            return None

        return OpenRouterClient(
            Settings(_env_file=None, **values),
            transport=httpx.MockTransport(self.handler),
            sleep=no_sleep,
        )

    @staticmethod
    def prompt(body: dict[str, Any]) -> str:
        content = body["messages"][0]["content"]
        return content if isinstance(content, str) else content[0]["text"]

    @staticmethod
    def reference(body: dict[str, Any]) -> bytes | None:
        content = body["messages"][0]["content"]
        if isinstance(content, str):
            return None
        url = content[1]["image_url"]["url"]
        return base64.b64decode(url.split(",", 1)[1])


@pytest.fixture
def queue(client: AsyncClient) -> FakeQueue:
    fake = FakeQueue()
    app.dependency_overrides[get_queue] = lambda: fake
    return fake


@pytest.fixture
def images(client: AsyncClient, fake_openrouter: FakeOpenRouter, tmp_path: Path) -> FakeImages:
    fake = FakeImages(fake_openrouter)
    app.dependency_overrides[get_openrouter] = lambda: fake.client()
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
    images: FakeImages,
    version_id: int,
    media: Path,
) -> ImageVersion:
    async with session_factory() as session:
        return await storyboard.render_version(session, images.client(), version_id, media)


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
    images: FakeImages,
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
    version = await render(session_factory, images, queued["id"], tmp_path)
    assert version.status == "ready", version.error

    # The utility model wrote the prompt from the panel and the bible, in English.
    sent = fake_openrouter.requests[0]
    assert sent["model"] == "test/utility"
    assert "25, short black hair" in sent["messages"][1]["content"]
    # The prompt is the panel content plus the fixed storyboard sketch style.
    sent_image = images.submitted[0]
    assert sent_image["model"] == "test/image"
    assert images.prompt(sent_image).startswith("A woman in a red lucha mask")
    assert images.prompt(sent_image).endswith(storyboard.STORYBOARD_STYLE)
    assert version.prompt == "A woman in a red lucha mask sprints through market stalls"
    assert sent_image["image_config"] == {"aspect_ratio": "3:4"}
    assert sent_image["modalities"] == ["image", "text"]
    assert images.reference(sent_image) is None

    rows = (await client.get(f"/api/panels/{panel}/images")).json()
    assert rows[0]["status"] == "ready"
    assert rows[0]["seed"] is None
    assert rows[0]["cost_usd"] == "0.040000"
    assert (tmp_path / rows[0]["image_url"].removeprefix("/media/")).read_bytes() == PNG

    async with session_factory() as session:
        records = list(await session.scalars(select(UsageRecord).order_by(UsageRecord.id)))
    assert [(r.service, r.task) for r in records] == [
        ("openrouter", "image_prompt"),
        ("openrouter", "panel_image"),
    ]
    assert records[1].images == 1


async def test_custom_prompt_skips_the_prompt_writer_and_reported_cost_is_used(
    client: AsyncClient,
    queue: FakeQueue,
    images: FakeImages,
    fake_openrouter: FakeOpenRouter,
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    _, (panel, _) = await make_panels(client)
    images.cost = 0.08
    queued = (
        await client.post(f"/api/panels/{panel}/images", json={"prompt": "  my own prompt "})
    ).json()
    version = await render(session_factory, images, queued["id"], tmp_path)
    assert version.prompt == "my own prompt"
    assert fake_openrouter.requests == []
    assert version.cost_usd == Decimal("0.08")


async def test_edit_sends_the_source_image(
    client: AsyncClient,
    queue: FakeQueue,
    images: FakeImages,
    fake_openrouter: FakeOpenRouter,
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    _, (panel, _) = await make_panels(client)
    first = (await client.post(f"/api/panels/{panel}/images", json={"prompt": "p"})).json()
    await render(session_factory, images, first["id"], tmp_path)

    response = await client.post(
        f"/api/images/{first['id']}/edits", json={"instruction": "que llueva"}
    )
    assert response.status_code == 202
    edit = response.json()
    assert (edit["kind"], edit["version"], edit["source_version_id"]) == ("edit", 2, first["id"])

    fake_openrouter.reply("Add heavy rain; keep everything else the same.")
    version = await render(session_factory, images, edit["id"], tmp_path)
    assert version.status == "ready", version.error
    assert fake_openrouter.requests[0]["messages"][1]["content"] == "que llueva"
    assert images.prompt(images.submitted[1]) == (
        storyboard.EDIT_PREFIX + "Add heavy rain; keep everything else the same."
    )
    assert images.reference(images.submitted[1]) == PNG


async def test_continue_uses_previous_approved_panel(
    client: AsyncClient,
    queue: FakeQueue,
    images: FakeImages,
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
    await render(session_factory, images, v1["id"], tmp_path)
    approved = await client.post(f"/api/images/{v1['id']}/approve")
    assert approved.status_code == 200
    assert approved.json()["panel_cost_usd"] == "0.040000"

    response = await client.post(
        f"/api/panels/{second_panel}/images",
        json={"reference": "previous_panel", "prompt": "Ximena jumps"},
    )
    queued = response.json()
    assert (queued["kind"], queued["source_version_id"]) == ("continue", v1["id"])
    await render(session_factory, images, queued["id"], tmp_path)
    assert images.prompt(images.submitted[1]).endswith(
        "draw a new scene: Ximena jumps" + storyboard.STORYBOARD_STYLE
    )
    assert images.reference(images.submitted[1]) == PNG


async def test_approve_keeps_one_approved_and_lists_it(
    client: AsyncClient,
    queue: FakeQueue,
    images: FakeImages,
    fake_openrouter: FakeOpenRouter,
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    project_id, (panel, _) = await make_panels(client)
    ids = []
    for _ in range(2):
        queued = (await client.post(f"/api/panels/{panel}/images", json={"prompt": "p"})).json()
        await render(session_factory, images, queued["id"], tmp_path)
        ids.append(queued["id"])

    await client.post(f"/api/images/{ids[0]}/approve")
    result = (await client.post(f"/api/images/{ids[1]}/approve")).json()
    assert result["version"]["is_approved"] is True
    assert result["panel_cost_usd"] == "0.080000"
    rows = (await client.get(f"/api/panels/{panel}/images")).json()
    assert [i["is_approved"] for i in rows] == [True, False]  # newest first

    listed = (await client.get(f"/api/projects/{project_id}/approved-images")).json()
    assert listed == [{"panel_id": panel, "version_id": ids[1], "image_url": rows[0]["image_url"]}]


async def test_failed_render_is_marked_and_cannot_be_approved(
    client: AsyncClient,
    queue: FakeQueue,
    images: FakeImages,
    fake_openrouter: FakeOpenRouter,
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    _, (panel, _) = await make_panels(client)
    images.no_image_text = "I can't draw that."
    queued = (await client.post(f"/api/panels/{panel}/images", json={"prompt": "p"})).json()
    version = await render(session_factory, images, queued["id"], tmp_path)
    assert version.status == "failed"
    assert version.error == "The image model drew nothing: I can't draw that."
    async with session_factory() as session:
        record = await session.scalar(select(UsageRecord).where(UsageRecord.mode == "image"))
    assert record is not None and record.images == 0  # Billed, but no image.
    assert (await client.post(f"/api/images/{queued['id']}/approve")).status_code == 409


async def test_delete_removes_the_file(
    client: AsyncClient,
    queue: FakeQueue,
    images: FakeImages,
    fake_openrouter: FakeOpenRouter,
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    _, (panel, _) = await make_panels(client)
    queued = (await client.post(f"/api/panels/{panel}/images", json={"prompt": "p"})).json()
    version = await render(session_factory, images, queued["id"], tmp_path)
    path = tmp_path / version.image_path
    assert path.exists()
    assert (await client.delete(f"/api/images/{queued['id']}")).status_code == 204
    assert not path.exists()
    assert (await client.get(f"/api/panels/{panel}/images")).json() == []


async def test_jpeg_is_saved_as_jpg(
    client: AsyncClient,
    queue: FakeQueue,
    images: FakeImages,
    session_factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
) -> None:
    _, (panel, _) = await make_panels(client)
    images.content_type = "image/jpeg"
    queued = (await client.post(f"/api/panels/{panel}/images", json={"prompt": "p"})).json()
    version = await render(session_factory, images, queued["id"], tmp_path)
    assert version.image_path.endswith(".jpg")
    assert version.model == "test/image"


async def test_timeout_is_reported(session_factory: async_sessionmaker[AsyncSession]) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    settings = Settings(_env_file=None, openrouter_api_key=SecretStr("sk-test-key"))
    client = OpenRouterClient(settings, transport=httpx.MockTransport(handler))
    async with session_factory() as session:
        with pytest.raises(OpenRouterError, match="timed out"):
            await client.generate_image(session, prompt="A harbor")


async def test_generate_without_openrouter_key_is_503(
    client: AsyncClient, queue: FakeQueue
) -> None:
    _, (panel, _) = await make_panels(client)
    app.dependency_overrides[get_openrouter] = lambda: OpenRouterClient(Settings(_env_file=None))
    response = await client.post(f"/api/panels/{panel}/images", json={})
    assert response.status_code == 503
    assert queue.jobs == []


async def test_draft_prompt(client: AsyncClient, fake_openrouter: FakeOpenRouter) -> None:
    _, (panel, _) = await make_panels(client)
    fake_openrouter.reply('"Wide shot of a masked woman running"')
    response = await client.post(f"/api/panels/{panel}/image-prompt")
    assert response.json() == {"prompt": "Wide shot of a masked woman running"}
