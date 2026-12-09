from decimal import Decimal

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.main import app
from app.models import ModelChoice, UsageRecord
from tests.conftest import FakeOpenRouter

OPTIONS = {
    "openrouter_model_live_chat": "a/live",
    "openrouter_alternatives_live_chat": ["b/live", "a/live", "c/live"],
    "openrouter_model_deep_reasoning": "a/deep",
    "openrouter_alternatives_deep_reasoning": [],
    "openrouter_model_utility": "",
    "openrouter_alternatives_utility": [],
}


def use_settings(**values: object) -> None:
    settings = Settings(_env_file=None, **{**OPTIONS, **values})  # type: ignore[arg-type]
    app.dependency_overrides[get_settings] = lambda: settings


def test_alternatives_parse_comma_separated_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_ALTERNATIVES_UTILITY", "x/one, x/two,")
    assert Settings(_env_file=None).openrouter_alternatives_utility == ["x/one", "x/two"]


async def test_list_models_shows_default_first_without_repeats(client: AsyncClient) -> None:
    use_settings()
    response = await client.get("/api/models")
    assert response.status_code == 200
    by_mode = {m["mode"]: m for m in response.json()}
    assert list(by_mode) == ["live_chat", "deep_reasoning", "utility", "image"]
    assert by_mode["live_chat"] == {
        "mode": "live_chat",
        "active": "a/live",
        "default": "a/live",
        "options": ["a/live", "b/live", "c/live"],
    }
    assert by_mode["utility"] == {"mode": "utility", "active": "", "default": "", "options": []}


async def test_switch_model_and_switch_again(client: AsyncClient) -> None:
    use_settings()
    response = await client.put("/api/models/live_chat", json={"model": "c/live"})
    assert response.status_code == 200
    assert response.json()["active"] == "c/live"
    response = await client.put("/api/models/live_chat", json={"model": "b/live"})
    assert response.json()["active"] == "b/live"
    listed = {m["mode"]: m["active"] for m in (await client.get("/api/models")).json()}
    assert listed["live_chat"] == "b/live"
    assert listed["deep_reasoning"] == "a/deep"


async def test_rejects_model_not_offered_and_unknown_mode(client: AsyncClient) -> None:
    use_settings()
    response = await client.put("/api/models/live_chat", json={"model": "evil/model"})
    assert response.status_code == 422
    assert "not offered" in response.json()["detail"]
    response = await client.put("/api/models/painting", json={"model": "a/live"})
    assert response.status_code == 422


async def test_stale_choice_falls_back_to_default(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    async with session_factory() as session:
        session.add(ModelChoice(mode="live_chat", model="removed/model"))
        await session.commit()
    use_settings()
    listed = {m["mode"]: m["active"] for m in (await client.get("/api/models")).json()}
    assert listed["live_chat"] == "a/live"


async def test_chat_calls_the_chosen_model(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        session.add(ModelChoice(mode="live_chat", model="deepseek/flash"))
        await session.commit()

    fake = FakeOpenRouter()
    fake.reply("hi", model="deepseek/flash")
    client = fake.client(openrouter_alternatives_live_chat=["deepseek/flash"])
    async with session_factory() as session:
        await client.chat(
            session, mode="live_chat", messages=[{"role": "user", "content": "x"}], task="t"
        )
        await session.commit()
        record = (await session.scalars(select(UsageRecord))).one()

    assert fake.requests[0]["model"] == "deepseek/flash"
    assert record.model == "deepseek/flash"
    assert record.cost_usd == Decimal("0.0012")
