"""The Usage page's Deepgram check: the app's records next to Deepgram's own report."""

from decimal import Decimal
from typing import Any

import httpx
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.main import app
from app.models import UsageRecord
from app.services.deepgram import get_deepgram
from tests.test_voice import deepgram_client

PROJECT = "dg-project-1"

USAGE = {
    "start": "2026-11-25",
    "end": "2026-12-01",
    "results": [
        {"hours": 0.05, "tts_characters": 0, "requests": 3, "grouping": {"endpoint": "listen"}},
        {"hours": 0.0, "tts_characters": 2000, "requests": 4, "grouping": {"endpoint": "speak"}},
    ],
}
BILLING = {"results": [{"dollars": 0.03}, {"dollars": 0.06}]}
NO_BILLING_SCOPE = {
    "category": "INSUFFICIENT_PERMISSIONS",
    "message": "Your account does not have the required scope to perform that action.",
    "details": "Check that your account has the 'billing:read' scope for this project.",
}


async def seed_records(session_factory: async_sessionmaker[AsyncSession]) -> None:
    async with session_factory() as session:
        session.add_all(
            [
                UsageRecord(
                    service="deepgram",
                    mode="stt",
                    audio_seconds=Decimal("150"),
                    cost_usd=Decimal("0.023"),
                ),
                UsageRecord(
                    service="deepgram", mode="tts", characters=1000, cost_usd=Decimal("0.03")
                ),
                UsageRecord(service="flux", images=1, cost_usd=Decimal("0.04")),
            ]
        )
        await session.commit()


def use_deepgram(handler: httpx.MockTransport, **settings: Any) -> None:
    app.dependency_overrides[get_deepgram] = lambda: deepgram_client(
        transport=handler, deepgram_project_id=PROJECT, **settings
    )


async def test_check_compares_records_report_and_bill(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    await seed_records(session_factory)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/usage/breakdown"):
            return httpx.Response(200, json=USAGE)
        return httpx.Response(200, json=BILLING)

    use_deepgram(httpx.MockTransport(handler))
    check = (await client.get("/api/usage/deepgram", params={"days": 7})).json()

    assert check["recorded"] == {
        "stt_minutes": "2.50",
        "tts_characters": 1000,
        "calls": 2,
        "cost_usd": "0.053000",
    }
    assert check["reported"] == {"stt_minutes": "3.00", "tts_characters": 2000, "requests": 7}
    # 3 min x $0.0092 + 2,000 chars x $0.030/1k
    assert Decimal(check["estimated_usd"]) == Decimal("0.087600")
    assert Decimal(check["billed_usd"]) == Decimal("0.09")
    assert check["reported_error"] is None and check["billed_error"] is None

    assert [r.url.path for r in seen] == [
        f"/v1/projects/{PROJECT}/usage/breakdown",
        f"/v1/projects/{PROJECT}/billing/breakdown",
    ]
    assert seen[0].headers["Authorization"] == "Token dg-test-key"
    assert seen[0].url.params["end"] == check["end"]
    assert seen[0].url.params["start"] == check["start"]


async def test_check_explains_missing_billing_scope(client: AsyncClient) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/usage/breakdown"):
            return httpx.Response(200, json=USAGE)
        return httpx.Response(403, json=NO_BILLING_SCOPE)

    use_deepgram(httpx.MockTransport(handler))
    check = (await client.get("/api/usage/deepgram")).json()
    assert check["reported"]["requests"] == 7
    assert check["billed_usd"] is None
    assert "billing:read" in check["billed_error"]


async def test_check_without_project_id_still_shows_records(
    client: AsyncClient, session_factory: async_sessionmaker[AsyncSession]
) -> None:
    await seed_records(session_factory)
    app.dependency_overrides[get_deepgram] = lambda: deepgram_client()
    check = (await client.get("/api/usage/deepgram")).json()
    assert check["recorded"]["calls"] == 2
    assert check["reported"] is None
    assert "DEEPGRAM_PROJECT_ID" in check["reported_error"]
    assert check["billed_usd"] is None and check["billed_error"] is None
