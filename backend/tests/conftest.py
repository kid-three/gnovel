"""Tests run against a real Postgres test database (gnovel_test by default).

The schema is built with the Alembic migrations, so tests also prove they apply.
"""

import asyncio
import json
import os
from collections.abc import AsyncIterator, Iterator
from typing import Any

import asyncpg
import httpx
import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.session import get_session
from app.main import app
from app.services.openrouter import OpenRouterClient, get_openrouter


def _test_database_url() -> str:
    explicit = os.environ.get("TEST_DATABASE_URL")
    if explicit:
        return explicit
    return (
        make_url(get_settings().database_url)
        .set(database="gnovel_test")
        .render_as_string(hide_password=False)
    )


TEST_DATABASE_URL = _test_database_url()


async def _recreate_database(url: str) -> None:
    parsed = make_url(url)
    conn = await asyncpg.connect(
        user=parsed.username,
        password=parsed.password,
        host=parsed.host,
        port=parsed.port or 5432,
        database="postgres",
    )
    try:
        await conn.execute(f'DROP DATABASE IF EXISTS "{parsed.database}" WITH (FORCE)')
        await conn.execute(f'CREATE DATABASE "{parsed.database}"')
    finally:
        await conn.close()


@pytest.fixture(autouse=True)
def no_real_service_config(monkeypatch: pytest.MonkeyPatch) -> None:
    """Hide real API keys and model settings (e.g. from the container's .env) from tests,
    so no test can reach a paid service by accident."""
    for name in list(os.environ):
        if name.startswith(("OPENROUTER_", "DEEPGRAM_", "FLUX_")):
            monkeypatch.delenv(name)


@pytest.fixture(scope="session")
def migrated_database() -> Iterator[str]:
    asyncio.run(_recreate_database(TEST_DATABASE_URL))
    config = Config("alembic.ini")
    config.attributes["database_url"] = TEST_DATABASE_URL
    config.attributes["configure_logger"] = False
    command.upgrade(config, "head")
    yield TEST_DATABASE_URL


@pytest.fixture
async def session_factory(
    migrated_database: str,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(migrated_database, poolclass=NullPool)
    yield async_sessionmaker(engine, expire_on_commit=False)
    # Empty every table so each test starts clean.
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    await engine.dispose()


@pytest.fixture
async def client(session_factory: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncClient]:
    async def override_session() -> AsyncIterator[AsyncSession]:
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_session] = override_session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()


class FakeOpenRouter:
    """Queue chat replies; every request the app sends is kept in `requests`."""

    def __init__(self) -> None:
        self.replies: list[httpx.Response] = []
        self.requests: list[dict[str, Any]] = []

    def reply(self, content: str, cost: float = 0.0012, model: str = "test/live-chat") -> None:
        self.replies.append(
            httpx.Response(
                200,
                json={
                    "model": model,
                    "choices": [{"message": {"role": "assistant", "content": content}}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 20, "cost": cost},
                },
            )
        )

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(json.loads(request.content))
        if not self.replies:
            return httpx.Response(500, json={"error": {"message": "no reply queued"}})
        return self.replies.pop(0)

    def client(self, **overrides: Any) -> OpenRouterClient:
        values: dict[str, Any] = {
            "openrouter_api_key": SecretStr("sk-test-key"),
            "openrouter_model_live_chat": "test/live-chat",
            "openrouter_model_deep_reasoning": "test/deep",
            "openrouter_model_utility": "test/utility",
            **overrides,
        }
        settings = Settings(_env_file=None, **values)

        async def no_sleep(_: float) -> None:
            return None

        return OpenRouterClient(
            settings, transport=httpx.MockTransport(self.handler), sleep=no_sleep
        )


@pytest.fixture
def fake_openrouter(client: AsyncClient) -> FakeOpenRouter:
    fake = FakeOpenRouter()
    app.dependency_overrides[get_openrouter] = lambda: fake.client()
    return fake
