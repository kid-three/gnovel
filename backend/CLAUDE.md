# Backend (FastAPI)

- Python 3.12, managed with uv. Lint and format with ruff. Type-check with mypy.
- Layout: app/api (routers), app/services (deepgram, openrouter, flux, usage),
  app/models (SQLAlchemy), app/schemas (Pydantic v2), app/jobs (ARQ tasks).
- Async everywhere. Use httpx.AsyncClient for external APIs.
- WebSocket /ws/voice: browser audio in, proxied to Deepgram streaming; transcripts
  and TTS audio back to the client.
- Image generation and long LLM work run as ARQ jobs; progress pushed over WebSocket.
- Settings via pydantic-settings from .env. Never log API keys.
- Tests with pytest and pytest-asyncio; mock external services.
- Migrations with Alembic; never edit the database schema by hand.
