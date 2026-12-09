"""ARQ worker: `arq app.jobs.worker.WorkerSettings` (the `worker` Compose service)."""

import logging
from pathlib import Path
from typing import Any

from arq import cron
from arq.connections import RedisSettings
from sqlalchemy import update

from app.core.config import get_settings
from app.db.session import get_sessionmaker
from app.models import ImageVersion
from app.services import deep_tasks, obsidian, storyboard
from app.services.openrouter import get_openrouter

logger = logging.getLogger(__name__)


async def render_image(ctx: dict[str, Any], version_id: int) -> str:
    async with get_sessionmaker()() as session:
        version = await storyboard.render_version(
            session, get_openrouter(), version_id, Path(get_settings().media_dir)
        )
        return version.status


async def run_deep_task(
    ctx: dict[str, Any],
    log_id: int,
    kind: deep_tasks.TaskKind,
    target_id: int | None = None,
    document_ids: list[int] | None = None,
) -> None:
    async with get_sessionmaker()() as session:
        await deep_tasks.run(
            session,
            get_openrouter(),
            log_id,
            kind,
            target_id,
            document_ids,
        )


async def sync_obsidian(ctx: dict[str, Any]) -> None:
    """Keep each project's Obsidian notes up to date (writes only what changed)."""
    async with get_sessionmaker()() as session:
        await obsidian.sync_all(session, get_settings())


async def startup(ctx: dict[str, Any]) -> None:
    # A render that was running when the worker stopped will never finish: mark it failed.
    async with get_sessionmaker()() as session:
        await session.execute(
            update(ImageVersion)
            .where(ImageVersion.status == "running")
            .values(status="failed", error="Interrupted: the worker restarted. Try again.")
        )
        await session.commit()


class WorkerSettings:
    functions = [render_image, run_deep_task]
    cron_jobs = [cron(sync_obsidian, second=0, run_at_startup=True, unique=True, timeout=60)]
    on_startup = startup
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    max_jobs = 4
    job_timeout = 900
    max_tries = 1  # A retry would pay for another image; the author can retry instead.
