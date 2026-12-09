# Graphic Novel Studio

A voice-first web app (installable on a phone as a PWA) for writing a graphic novel with AI help:
brainstorm by talking or typing, build the story bible and the chapter → scene → panel outline,
storyboard each panel with generated images, translate the dialogue, and export a package for
the artist. Built for one author: the story is set in Mexico, the dialogue is in Mexican Spanish,
and the author talks to the app in English, Spanish, or a mix of both.

Every change the AI suggests to the story is a **proposal**. Nothing changes until you accept it.

## What it does

| Area | What you can do |
|---|---|
| **Projects and outline** | Projects with chapters, scenes and panels (art description, Spanish dialogue, English dialogue). A story bible with characters, locations, world rules and style notes. |
| **Panel edit** | Tap **Edit** on a panel and say or type what to change ("make Toño's line angrier"). The live-chat model rewrites it; you see the new text beside the old, tweak or refine it, and save. Or edit by hand. |
| **Context and import** | Upload your existing writing (.txt, .md, .docx, .pdf, up to 10 MB each). The AI can read it while you brainstorm, or **import** it: it proposes characters, places, chapters, scenes and panels, copying your Spanish dialogue word for word. |
| **Brainstorm sessions** | Chat with the live-chat model. It replies in the language you used and proposes concrete changes you accept or reject. |
| **Voice** | Tap or hold to talk, or go hands-free. Deepgram Nova-3 transcribes English and Spanish (even mixed in one sentence), using your character and place names as hints. Replies are read aloud with an English or a Spanish voice. |
| **Chapter review** | The deep-reasoning model reviews a chapter (pacing, continuity, character consistency, how drawable each panel is, natural dialogue) and proposes fixes. |
| **Translation** | Translates a chapter's dialogue into English for the English edition. Names stay in Spanish and the Mexican flavour is kept. Lands as proposals you accept line by line. |
| **Storyboard studio** | Draws rough pencil storyboard frames (staging for a human artist, not final art) with an OpenRouter image model (default: Gemini Nano Banana 3, about $0.04 a frame). The utility model writes the English prompt from the panel and the characters and places it mentions. Edit a version by instruction (in English or Spanish), "match the previous panel" for consistent characters, and approve one version per panel. |
| **Models** | Choose, in the app, which OpenRouter model each mode uses (live chat, deep reasoning, utility, image) from the options listed in `.env`. |
| **Usage and costs** | Every external call is logged with its cost. Totals per day, task, service, model and session; a cost toast when a task finishes. |
| **Obsidian** | Writes the outline (who and where per scene), characters, places and world as linked notes into a vault folder, within a minute of any change. Your own notes under "My notes" are never touched. **Import your notes** sends what you wrote there, or in your own vault notes, to the deep model as proposals. Setup: `deploy/obsidian/README.md`. |
| **Artist export** | A ZIP with a printable HTML script (with images), the script as Markdown, the story bible and every approved panel image, with dialogue in Spanish, English or both. |

## Architecture

```
browser (React PWA) ── /api, /ws, /media ──▶ backend (FastAPI) ──▶ Postgres
                                              │   │                Redis ◀── worker (ARQ)
                                              │   └─ Deepgram (speech to text, text to speech)
                                              └───── OpenRouter (LLMs; images from the worker)
```

- **backend/**: Python 3.12, FastAPI, SQLAlchemy 2 (async) + Alembic, Postgres 16, httpx, websockets.
- **worker**: the same backend image running ARQ. It renders images and runs the long deep-reasoning tasks (review, import, translation).
- **frontend/**: React 19, Vite, TypeScript, Tailwind, TanStack Query, vite-plugin-pwa. API types are generated from the backend's OpenAPI schema.
- **External services**: Deepgram (Nova-3 STT, Aura-2 TTS), OpenRouter (all LLM calls and storyboard images). API keys live only in the backend `.env`; the browser only talks to our backend.
- Each external call goes through a service wrapper in `backend/app/services/` that records a `UsageRecord`.

### Model modes

Business logic asks for a *mode*, never a model. Models are configured in `.env`:

| Mode | Used for | Default |
|---|---|---|
| `live_chat` | brainstorming replies (text and voice) | `OPENROUTER_MODEL_LIVE_CHAT` |
| `deep_reasoning` | chapter review, import, translation | `OPENROUTER_MODEL_DEEP_REASONING` |
| `utility` | image prompts, edit instructions | `OPENROUTER_MODEL_UTILITY` |

`OPENROUTER_ALTERNATIVES_<MODE>` (comma-separated) lists the other models you can switch to on the Models page.

## Running it

Requirements: Docker with Compose.

```bash
cp .env.example .env      # then fill in the API keys and the three OpenRouter models
docker compose up -d --build
```

| Service | URL |
|---|---|
| App | http://localhost:5173 |
| API docs (Swagger) | http://localhost:8000/docs |

Compose runs `db` (Postgres), `redis`, `backend` (applies migrations on start), `worker`,
`frontend` (Vite dev server) and `backup` (every night: a `pg_dump` into `./backups` and a copy
of new images into `./backups/media`). Generated images live in the `media` Docker volume.

**Voice needs HTTPS** (browsers only give microphone access on HTTPS or localhost). On the
Tailscale network, `tailscale serve --bg 5173` on the server gives you
`https://<machine>.<tailnet>.ts.net`.

**Production** runs on the Hetzner server at https://gnovel.kbarcelo.com, reachable only over
Tailscale: see [docs/deploy.md](docs/deploy.md).

### Keys

| Variable | Where to get it |
|---|---|
| `DEEPGRAM_API_KEY` | https://console.deepgram.com |
| `DEEPGRAM_PROJECT_ID` | the Deepgram console (optional: the Usage page compares with Deepgram's own report) |
| `OPENROUTER_API_KEY` | https://openrouter.ai/settings/keys |

## Development

Run the checks inside the containers (the backend image has the dev tools):

```bash
# Backend: lint, format, types, tests (tests use a separate gnovel_test database)
docker compose exec backend sh -c "uv run --no-sync ruff check . && uv run --no-sync ruff format --check . && uv run --no-sync mypy app tests && uv run --no-sync pytest -q"

# Frontend (on the host, in frontend/)
npm run lint && npm run typecheck && npm test && npm run build
```

External services are always mocked in tests: the test fixtures hide any real API keys.

After changing backend routes or schemas, regenerate the frontend API types:

```bash
cd frontend && BACKEND_URL=http://localhost:8000 npm run gen:api
```

Database changes go through Alembic migrations (`backend/migrations/versions`). A test fails if
the models and migrations disagree.

### Layout

```
backend/app/
  api/        routes: projects, outline, context, sessions, proposals, voice, images, tasks, usage, models
  services/   openrouter, deepgram, brainstorm, proposals, storyboard, deep_tasks, export, documents, usage
  jobs/       ARQ worker (render_image, run_deep_task) and the queue wrapper
  models/     SQLAlchemy models        schemas/  Pydantic request/response models
frontend/src/
  pages/      Projects, Outline (+ Context, Export), Session (+ voice), Studio, Usage, Models
  voice/      microphone capture (AudioWorklet, 16 kHz PCM), socket protocol, playback
```

## Status

See [status.md](status.md) for where the project stands, how to test each feature and what is
still open.
