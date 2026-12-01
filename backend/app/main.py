from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import context, health, models, outline, projects, proposals, sessions, voice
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
    return app


app = create_app()
