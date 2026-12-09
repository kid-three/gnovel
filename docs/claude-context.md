# Context for Claude (working notes)

Read this at the start of a session, together with CLAUDE.md, README.md and status.md.
It records decisions, deviations from CLAUDE.md, and gotchas that are not obvious from the code.
Last updated: 2026-12-01, end of build step 6.

## Where things stand

- **Production is on the Hetzner server** (`ssh kbweb`, `~/apps/gnovel`, `compose.prod.yml`),
  https://gnovel.kbarcelo.com, Tailscale only (no app login, author's choice). Read
  docs/deploy.md before touching it, including its gotchas (Caddy handle/abort order, Docker
  port publishing hiding Tailscale client IPs). The kserv dev stack is stopped, kept as fallback.
  kserv pulls the server's backups nightly (cron 05:30 Madrid, scripts/pull-server-backups.sh,
  into ~/backups/gnovel-server). clientFeedback on the server was stopped at the author's request (data kept on disk).

- All six build steps are done. Branches are stacked and pushed to
  git@github.com:kid-three/gnovel.git: step-1-skeleton → step-2-data-model → step-3-brainstorm →
  step-4-voice (model-switcher was fast-forwarded into it) → step-5-storyboard → step-6-costs-export.
  master was fast-forwarded to step-6-costs-export (author's choice). Later work goes on new
  branches; ask before fast-forwarding master again.
- The author's working rules: new branch per build step; commit and push after every finished
  chunk; keep changes small; tests for services and routes; LLM story changes are proposals.
- The author is away and works asynchronously: leave open questions in status.md.

## The author and the story

- Talks to the app mostly in English, sometimes Spanish, often mixed.
- The story is set in Mexico: character and place names are Spanish and are never translated;
  character dialogue is Mexican Spanish; an English edition is planned (panel field `dialogue_en`).
- Picked models (in .env): live_chat `anthropic/claude-sonnet-5.5`, deep_reasoning
  `anthropic/claude-opus-5.5`, utility `anthropic/claude-haiku-5.5`. Alternatives per mode: a
  DeepSeek model plus another vendor (Gemini 3.8 Flash / GPT-6.2 Sol / GLM-5.3 Flash). The author
  rejected GPT-6.2 Astra as too expensive: don't suggest it again.

## Running checks (important)

- `backend/.venv` on the host is root-owned (created by Docker): `uv run` on the host fails.
  Run Python tooling **inside the container**:
  `docker compose exec -T backend sh -c "uv run --no-sync ruff check . && uv run --no-sync ruff format --check . && uv run --no-sync mypy app tests && uv run --no-sync pytest -q"`.
  `uv add --no-sync <pkg>` and `uv lock` work on the host; then
  `docker compose up -d --build backend worker`.
- Only `backend/app`, `tests`, `migrations` and `alembic.ini` are mounted. pyproject changes need
  a rebuild.
- Frontend tooling runs on the host (`npm run lint/typecheck/test/build` in frontend/). Node is
  under nvm and not on the non-interactive PATH: `export PATH=~/.nvm/versions/node/v24.22.3/bin:$PATH`.
- **Browser tests (Playwright):** `npm run e2e` in frontend/ runs `e2e/*.spec.ts` in Chromium
  (Pixel 7), WebKit iPhone 15 and WebKit iPhone SE (320 px, the narrowest) against a Vite dev server on port 5174, with the API mocked
  (`e2e/api.ts`) and audio faked (`e2e/fakeAudio.ts`): no backend, no paid calls.
  `npm run e2e:screens` writes phone screenshots to `e2e/screenshots/` (gitignored); look at them
  before showing UI work. System libraries for both browsers are installed machine-wide on kserv
  (`playwright install-deps`); browsers live in `~/.cache/ms-playwright`. After upgrading
  `@playwright/test`, run `npx playwright install chromium webkit`.
- WebKit renders translucent backgrounds with `backdrop-blur` see-through (text behind shows):
  use solid backgrounds for overlays.
- **iPhone rules the e2e suite checks** (`e2e/phone.spec.ts`, `e2e/speech.spec.ts`); the author has
  no iPhone, so keep them passing: every page fits 320 px with no sideways scroll; form fields are
  16 px on touch screens (smaller makes Safari zoom in on tap) and use `color-scheme: dark` (else
  Safari draws white dropdowns with white text); audio is unlocked by playing a silent clip inside
  the tap, before any fetch, on the one shared audio element; tap targets at least 36 px. These
  global rules live in `src/index.css`, outside Tailwind's layers. Not covered by emulation: real
  iOS autoplay policy, the microphone (getUserMedia/AudioWorklet) and notch safe areas.
- Regenerate API types without starting anything extra:
  `docker compose exec -T backend uv run --no-sync python -c "import json; from app.main import app; print(json.dumps(app.openapi()))" > <scratch>/openapi.json`
  then `npx openapi-typescript <scratch>/openapi.json --default-non-nullable false -o src/api/schema.ts && npx prettier --write src/api/schema.ts`.
- New migrations apply to the live DB only when the backend restarts, or with
  `docker compose exec -T backend uv run --no-sync alembic upgrade head`.
- Tests run against the `gnovel_test` database. An autouse fixture deletes `OPENROUTER_*`,
  `DEEPGRAM_*` and `FLUX_*` environment variables, so the container's real keys never reach a
  test. (Before that, one test hit the real OpenRouter.)
- Long heredocs in Bash can trip the "can't parse removal" safety check even with no `rm`:
  write files with the Write tool instead.

## Gotchas learned against the real services

- **Model answers in prose, then JSON:** with long plain-text history the live_chat model may
  write the reply first and repeat it as JSON (bare or fenced). `parse_reply` finds the JSON
  anywhere; `python -m app.services.repair` fixes messages saved before that (preview, then
  `--apply`). In the production container run Python as `/app/.venv/bin/python` (plain
  `python` has no packages).

- **OpenRouter structured output:** Anthropic models refuse `oneOf` and also reject large or
  even flat-but-wide JSON schemas ("compiled grammar is too large" / "Schema is too complex").
  So `brainstorm.response_format()` is plain `{"type": "json_object"}`; the format lives in the
  prompt (`REPLY_FORMAT`) and `parse_reply` validates every proposal with Pydantic, dropping bad
  ones. Verified with all nine configured models. Don't reintroduce `json_schema` without
  re-testing the Claude models.
- Operations use `extra="ignore"`: models add stray keys (e.g. `op` inside nested panels).
- OpenRouter sometimes returns 400 "Provider returned error" with no detail, transiently.
  `_post` retries once (also 408/429/5xx). Errors include the provider's `metadata.raw` message.
- **arq `--watch` does not re-import modules**: the worker kept running stale code. The worker
  now runs under `watchfiles ... "arq app.jobs.worker.WorkerSettings" app`, which restarts the
  process.
- **Deepgram:** Nova-3 with `language=multi` accepts `keyterm` parameters (verified); the code
  retries without keyterms on a 400 anyway. `aura-2-celeste-es` (Spanish) and
  `aura-2-thalia-en` both work. Synthetic TTS audio fed back to STT transcribes imperfectly;
  real voices should do better.
- **Images via OpenRouter (Dec 2026, replaced Flux/BFL):** BFL assigns each job to a regional
  cluster after accepting (and billing) it; `api.us7.bfl.ai` was unreachable from Hetzner, so
  renders timed out. Now `OpenRouterClient.generate_image`: one synchronous
  `POST /chat/completions` with `modalities: ["image","text"]`, `image_config.aspect_ratio`, and a
  reference image as an `image_url` data-URL content part. The image comes back in
  `choices[0].message.images[0].image_url.url` (data URL, JPEG for Gemini 3 models), cost in
  `usage.cost`. Mode "image" (default `google/gemini-nano-banana-3`, ~$0.038/frame; alternatives
  flash-lite-image ~$0.034, 2.5-flash-image ~$0.039) is switchable on the Models page. No seed.
  A reply without an image is still billed: it records a UsageRecord with images=0.
- **Image prompts:** models treat "no text" as a request for text: prompts describe signs as
  blank, and `storyboard.clean_prompt` strips "no text/captions…" sentences. Gemini draws empty
  balloons when asked to "leave room for balloons": ask for plain empty sky in the top third.
  Frames are rough pencil storyboard sketches (`STORYBOARD_STYLE`, added in code); the bible's
  style notes are for the human artist and are not sent.
- **Deepgram reports:** `GET /v1/projects/{id}/usage/breakdown` works with the current key
  (hours, tts_characters, requests). `billing/breakdown` and `balances` return 403: they need
  the `billing:read` scope (Admin/Owner key). `GET /api/usage/deepgram` uses both and degrades.
  These management calls are free, so they record no UsageRecord.
- **Backup container:** mount folders, not single files: editors replace a file's inode and a
  single-file bind mount keeps serving the old one. BusyBox `cp -n`/`-u` skip existing
  folders, so `scripts/pg-backup.sh` copies images file by file.
- The browser needs HTTPS for the mic (author enabled `tailscale serve`; it works). The suggested fix is `tailscale serve --bg 5173`
  (https://kserv.taila7f642.ts.net). Vite `allowedHosts` already includes `.ts.net` and `kserv`.

## Deviations from CLAUDE.md (and why)

- Voice socket is `/ws/sessions/{session_id}/voice`, not `/ws/voice`: a socket belongs to a session.
- TTS audio is fetched over REST (`POST /api/messages/{id}/speech`), not pushed over the socket:
  the same endpoint serves the per-message Listen button.
- Job progress is **polled**, not pushed over a WebSocket: image versions poll every 2 s while
  queued or running; task sessions poll every 3 s while the last message is the user's request.
  Fine for one user; revisit if needed.
- Deep tasks (review, import, translate) are sessions with `channel` set to the task. The request
  is the user message, the worker adds the assistant message and proposals. "Pending" means the
  last message is the user's (no extra column).
- Usage: `UsageRecord` gained `session_log_id` and `characters` (TTS). Deepgram costs are
  computed from config prices. Old rows with service "flux" are from before the switch.

## Data model additions since step 2

- `model_choices` (mode → chosen model; stale choices fall back to the default).
- **Obsidian export (Dec 2026, plan step 2):** `services.obsidian` renders notes and writes them
  to `OBSIDIAN_VAULT_DIR/<project.obsidian_folder>/`; the worker cron `sync_obsidian` runs every
  minute and writes only changed files. Links use full vault paths
  (`OBSIDIAN_VAULT_PREFIX/folder/...`) so they never hit same-named notes elsewhere. The app owns
  the text above `MARKER`; below it is the author's. On Hetzner a livesync-bridge
  (compose profile `obsidian`, runs as root so it can rewrite root-written notes) maps
  `./vault` ↔ vault `Graphic Novel/`. Its config holds secrets: the author fills it
  (deploy/obsidian/README.md). Claude must not read CouchDB credentials, even inside containers.
- **Obsidian import (Dec 2026, plan step 3):** `obsidian.list_notes` offers the author part
  (below `MARKER`, minus the "## My notes" heading) of the project's notes, plus whole notes
  anywhere in the vault dir outside other projects' folders; hidden folders and empty text are
  skipped. `POST .../obsidian/import` starts deep task kind `obsidian` (session channel
  `obsidian`; the first user message holds the notes, as for review the story goes in as
  context) and records `obsidian_imports` (project, path, sha256 of the author text). The sync
  writes an "imported on" line above the marker of imported project notes, plus "changed since"
  when the hash differs. The author's own notes outside the project folder are never written.
- **Panel edit (Dec 2026):** `POST /api/panels/{id}/suggest` (services.panel_edit, mode
  live_chat, task `panel_edit`) returns the rewritten panel without saving; the client saves
  with the ordinary `PATCH /api/panels/{id}`. That is the "proposal" here: the author sees and
  accepts it, so no SessionLog or Proposal rows. `draft` refines an earlier suggestion. The
  model sees the scene's other panels and the bible characters named in the scene.
  Dictation outside a session uses `/ws/projects/{id}/dictate` (same protocol as dictate mode;
  `useVoice({ socketPath })`).
- **Unsorted bin (Dec 2026):** `chapters.is_unsorted` marks one hidden chapter per project
  (partial unique index; created lazily by `services.outline.unsorted_chapter`, position -1).
  `Project.chapters` filters it out via its primaryjoin, so every reading-order walk (export,
  brainstorm outline, review, `previous_approved`) skips it without extra code; the outline API
  returns its scenes as `unsorted`. Moves go through `services.outline.move_scene`, which
  renumbers both chapters (positions 0..n). Proposal op `move_scene` (after_scene_id / at_start)
  and `add_scene` with no chapter_id (lands in Unsorted). The bin cannot be renamed or deleted.
- `session_messages.language` (en/es/"") and `.channel` (text/voice).
- `image_versions`: status, error, kind (new/edit/continue), instruction, source_version_id,
  aspect_ratio, model, seed, cost_usd. Files live in `media_dir`
  (`projects/{p}/panels/{panel}/v{n}-{id}.png`), served at `/media`.
- `panels.dialogue_en`.

## Ideas not done yet (also in status.md)

Inline panel editing in the
Outline, a lettering preview over approved images, pushing job progress over a WebSocket.
