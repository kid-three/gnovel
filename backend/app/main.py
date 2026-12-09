from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api import (
    context,
    health,
    images,
    models,
    obsidian,
    outline,
    projects,
    proposals,
    sessions,
    tasks,
    usage,
    voice,
)
from app.core.config import get_settings


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="Graphic Novel Studio API", version="0.1.0")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health.router)
    app.include_router(projects.router)
    app.include_router(outline.router)
    app.include_router(context.router)
    app.include_router(sessions.router)
    app.include_router(proposals.router)
    app.include_router(models.router)
    app.include_router(voice.router)
    app.include_router(images.router)
    app.include_router(tasks.router)
    app.include_router(usage.router)
    app.include_router(obsidian.router)
    # Generated panel images. check_dir=False: the folder appears with the first image.
    app.mount("/media", StaticFiles(directory=settings.media_dir, check_dir=False), name="media")
    return app


app = create_app()
