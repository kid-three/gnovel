import json
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import UsageRecord
from app.services.openrouter import OpenRouterError, OpenRouterNotConfigured
from tests.conftest import FakeOpenRouter

MESSAGES = [{"role": "user", "content": "hi"}]


async def test_chat_uses_mode_model_and_records_usage(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    fake = FakeOpenRouter()
    fake.reply("hello", cost=0.0042, model="test/utility")
    async with session_factory() as session:
        result = await fake.client().chat(
            session, mode="utility", messages=MESSAGES, task="cleanup", project_id=None
        )
        await session.commit()

    assert result.content == "hello"
    sent = fake.requests[0]
    assert sent["model"] == "test/utility"
    assert sent["usage"] == {"include": True}
    assert "response_format" not in sent

    async with session_factory() as session:
        record = (await session.scalars(select(UsageRecord))).one()
    assert record.service == "openrouter"
    assert record.mode == "utility"
    assert record.model == "test/utility"
    assert record.task == "cleanup"
    assert (record.input_tokens, record.output_tokens) == (100, 20)
    assert record.cost_usd == Decimal("0.0042")


async def test_chat_sends_auth_header_and_response_format(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"choices": [{"message": {"content": "{}"}}]})

    fake = FakeOpenRouter()
    fake.handler = handler  # type: ignore[method-assign]
    async with session_factory() as session:
        await fake.client().chat(
            session,
            mode="live_chat",
            messages=MESSAGES,
            task="t",
            response_format={"type": "json_object"},
        )
    assert seen[0].headers["Authorization"] == "Bearer sk-test-key"
    assert seen[0].url.path.endswith("/chat/completions")
    body = json.loads(seen[0].content)
    assert body["response_format"] == {"type": "json_object"}
    assert "provider" not in body


async def test_missing_key_or_model_is_not_configured(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    fake = FakeOpenRouter()
    async with session_factory() as session:
        with pytest.raises(OpenRouterNotConfigured, match="API key"):
            await fake.client(openrouter_api_key=None).chat(
                session, mode="live_chat", messages=MESSAGES, task="t"
            )
        with pytest.raises(OpenRouterNotConfigured, match="OPENROUTER_MODEL_LIVE_CHAT"):
            await fake.client(openrouter_model_live_chat="").chat(
                session, mode="live_chat", messages=MESSAGES, task="t"
            )
    assert fake.requests == []


async def test_http_error_raises_without_leaking_key(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    fake = FakeOpenRouter()
    fake.replies.append(httpx.Response(402, json={"error": {"message": "Insufficient credits"}}))
    async with session_factory() as session:
        with pytest.raises(OpenRouterError) as excinfo:
            await fake.client().chat(session, mode="live_chat", messages=MESSAGES, task="t")
    assert "Insufficient credits" in str(excinfo.value)
    assert "sk-test-key" not in str(excinfo.value)


async def test_timeout_raises_openrouter_error(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    fake = FakeOpenRouter()
    fake.handler = handler  # type: ignore[method-assign]
    async with session_factory() as session:
        with pytest.raises(OpenRouterError, match="timed out"):
            await fake.client().chat(session, mode="live_chat", messages=MESSAGES, task="t")


async def test_provider_error_message_is_included(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    fake = FakeOpenRouter()
    raw = json.dumps(
        {"type": "error", "error": {"message": "Schema type 'oneOf' is not supported"}}
    )
    fake.replies.append(
        httpx.Response(
            400,
            json={"error": {"message": "Provider returned error", "metadata": {"raw": raw}}},
        )
    )
    async with session_factory() as session:
        with pytest.raises(OpenRouterError) as excinfo:
            await fake.client().chat(session, mode="live_chat", messages=MESSAGES, task="t")
    assert str(excinfo.value) == (
        "OpenRouter error (400): Provider returned error: Schema type 'oneOf' is not supported"
    )


def test_brainstorm_asks_for_json_mode() -> None:
    from app.services.brainstorm import response_format

    assert response_format() == {"type": "json_object"}


async def test_transient_error_is_retried_once(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    fake = FakeOpenRouter()
    fake.replies.append(httpx.Response(429, json={"error": {"message": "Rate limited"}}))
    fake.reply("second time lucky")
    async with session_factory() as session:
        result = await fake.client().chat(session, mode="live_chat", messages=MESSAGES, task="t")
    assert result.content == "second time lucky"
    assert len(fake.requests) == 2


async def test_persistent_failure_raises_after_one_retry(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    fake = FakeOpenRouter()
    for _ in range(2):
        fake.replies.append(
            httpx.Response(400, json={"error": {"message": "Provider returned error"}})
        )
    async with session_factory() as session:
        with pytest.raises(OpenRouterError, match="Provider returned error"):
            await fake.client().chat(session, mode="live_chat", messages=MESSAGES, task="t")
    assert len(fake.requests) == 2
