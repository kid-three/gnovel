# Graphic Novel Studio

Voice-first app to brainstorm, structure and storyboard a graphic novel.
Single user (the author) for now. Runs via Docker Compose on kserv over Tailscale for now;
moving to a Hetzner server later.

## Architecture
- backend/: Python 3.12, FastAPI, SQLAlchemy 2 + Alembic, Postgres, Redis + ARQ for jobs
- frontend/: React + Vite + TypeScript PWA, Tailwind, TanStack Query
- External services: Deepgram (STT + Aura TTS), OpenRouter (LLMs and storyboard images)
- All API keys live in the backend .env only. The frontend never calls external APIs directly.

## Domain model
Project > Chapter > Scene > Panel. Panel has many ImageVersions, one approved.
StoryBible holds characters, locations, world rules, style notes.
SessionLog stores voice transcripts and the structured changes they produced.
UsageRecord logs every external call: service, mode, model, tokens/seconds/images, cost in USD.

## Model modes (OpenRouter)
Models are set per mode in config, never hard-coded in business logic:
live_chat (fast mid-tier), deep_reasoning (top-tier: story bible, chapter review),
utility (cheap: transcript cleanup, image prompt writing).

## Conventions
- Every external call goes through a service wrapper that records a UsageRecord.
- LLM changes to the story are proposals; the user accepts or rejects them.
- Keep changes small. Write tests for services and API routes.
- docker compose up must run the whole stack locally.

## Build order
1. Repo, Docker Compose, FastAPI skeleton, Postgres, React PWA shell
2. Data model + context upload
3. Text brainstorming with OpenRouter and structured proposals
4. Deepgram voice in/out over WebSocket
5. Storyboard studio (OpenRouter image models), versioning, approval
6. Cost dashboard, per-task cost summaries, artist export

## Working notes
Read docs/claude-context.md (decisions, deviations, gotchas) and status.md (current state,
open questions for the author) before starting work.
