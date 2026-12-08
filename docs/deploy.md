# Production: the Hetzner server

gnovel runs at **https://gnovel.kbarcelo.com**, on the Hetzner server (`ssh kbweb`), in
`~/apps/gnovel`. It is reachable **only over Tailscale**: the app has no login, so the tailnet is
the access control. Any device with Tailscale switched on and logged in to your account can open it.

## How it fits together

- `compose.prod.yml` (the server's `.env` sets `COMPOSE_FILE=compose.prod.yml`, so plain
  `docker compose` uses it there): `db`, `redis`, `backend`, `worker`, `backup`, and `web`.
- `web` is Caddy with the built PWA (`frontend/Dockerfile.prod`) and the config in
  `deploy/caddy/Caddyfile`. It serves plain http on `127.0.0.1:8080` and proxies `/api`, `/ws`,
  `/media` and `/health` to the backend on `127.0.0.1:8000` (loopback only).
- **The server's shared Caddy** (`~/apps/caddy`, source in the pw-manager repo under
  `hetzner/caddy/`) owns port 443 for every app on the server. It does HTTPS and the Tailscale
  check, and forwards `gnovel.kbarcelo.com` to `127.0.0.1:8080`. Stopping gnovel doesn't affect
  other apps, and stopping that Caddy makes gnovel unreachable.
- **Tailscale only, three layers:**
  1. DNS (Cloudflare): `gnovel` is an A record to the server's Tailscale address
     (100.103.164.126), DNS only (grey cloud), no AAAA record.
  2. The shared Caddy answers only clients from Tailscale addresses (`100.64.0.0/10`, `fd7a:115c:a1e0::/48`)
     and drops every other connection without a response.
  3. Nothing else is published: Postgres and Redis stay inside Docker, the backend is on
     loopback, and port 80 is not opened.
- **HTTPS:** Let's Encrypt can't reach a Tailscale-only name, so the shared Caddy proves ownership
  with a DNS challenge through Cloudflare. `CLOUDFLARE_API_TOKEN` in `~/apps/caddy/.env` is a
  Cloudflare token with *DNS Write* on kbarcelo.com, limited to the server's public IPs. It never
  expires; if you revoke it, certificate renewal (about every 60 days) fails.

## Updating the server

```bash
ssh kbweb
cd ~/apps/gnovel
git pull
docker compose up -d --build      # migrations run when the backend starts
docker compose logs -f backend worker web
```

After editing only `deploy/caddy/Caddyfile`: `docker compose restart web` (its admin API is off,
because the shared Caddy uses `localhost:2019`).

## Checks after a change

From a tailnet device, `curl https://gnovel.kbarcelo.com/health` → 200. From the public
internet the connection must be dropped. Test that from any machine by forcing the public address:

```bash
curl --resolve gnovel.kbarcelo.com:443:5.222.31.80 https://gnovel.kbarcelo.com/health
# expected: curl: (92) ... or (52) Empty reply. Never a 200.
```

## Backups

The `backup` service writes a nightly `pg_dump` (03:00 UTC, kept 7 days) and copies new images
into `~/apps/gnovel/backups` on the server.

**Off-server copy:** every night at 05:30 (Madrid time) kserv pulls that folder over Tailscale
into `~/backups/gnovel-server/`, with `scripts/pull-server-backups.sh` (user crontab of
`kbarcelo` on kserv: `crontab -l`). Dumps are kept 30 days there, images forever. Each run adds a
line to `~/backups/gnovel-server/pull.log`: `ok: N new files`, `ERROR: ...` if the server could
not be reached, or `WARNING` if the newest dump is more than two days old. Check it now and then:
`tail ~/backups/gnovel-server/pull.log`.

Restore a dump into a fresh database:

```bash
docker compose up -d --wait db
docker compose exec -T db pg_restore -U gnovel -d gnovel --no-owner --exit-on-error < backups/<file>.dump
docker compose up -d
```

## Gotchas (learned while setting this up)

- **The inner Caddy's site address must not name a host.** With `http://127.0.0.1:8080`, Caddy
  only answers requests whose Host header is `127.0.0.1`. The shared Caddy forwards
  `Host: gnovel.kbarcelo.com`, so every request got an empty 200 and the browser showed a blank
  page. The site is `http://:8080` with `bind 127.0.0.1`. Testing with
  `curl http://127.0.0.1:8080/` hides this; use `curl -H 'Host: gnovel.kbarcelo.com' http://127.0.0.1:8080/`.

- **Caddy runs `handle` before `abort`.** A bare `abort @outside` next to a catch-all `handle`
  never runs. That is why every route sits inside `handle @tailnet { ... }` with a final
  `handle { abort }`.
- **Docker port publishing hides Tailscale clients.** With `ports: "443:443"`, tailnet
  connections reached Caddy through `docker-proxy` and showed up as the Docker gateway
  (172.18.0.1), so the address check could not tell them apart. `web` therefore uses
  `network_mode: host`, which gives Caddy the real client address. The shared Caddy keeps
  that setup.
- Only one program can own port 443, so Caddy now lives in its own stack (`~/apps/caddy`) shared
  by every app on the server. A new app gets a site block there and listens on a loopback port.
- The old development copy on kserv is stopped and kept as a fallback (`docker compose up -d` in
  `~/projects/gnovel`). Don't run both against the same Deepgram/OpenRouter keys and expect the
  Usage pages to agree: each has its own database.
