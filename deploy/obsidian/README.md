# Obsidian export: setting up the bridge on Hetzner

The app writes each project's story as linked notes into `./vault/<project folder>/` on the
server (outline, characters, places, world, and a hub note). A livesync-bridge container
syncs `./vault/` with the vault's `Graphic Novel/` folder in CouchDB on kserv, over
Tailscale. Obsidian then shows them under `Graphic Novel/<project folder>/`.

The app only writes above the marker line in each note; `## My notes` below it is yours.

You do the steps that touch secrets or the vault database (Claude does not read them).
Done 9 Dec 2026: steps 1–4, against the test copy.
Steps 1 and 2 run on **kserv**, the rest on **Hetzner** (`ssh kbweb`, `cd ~/apps/gnovel`).

## 1. Back up the vault database (kserv)

```sh
mkdir -p ~/backups/couchdb
docker exec couchdb sh -c 'curl -s -u "$COUCHDB_USER:$COUCHDB_PASSWORD" \
  "http://localhost:5984/obsidian/_all_docs?include_docs=true"' \
  | gzip > ~/backups/couchdb/obsidian-$(date +%F).json.gz
ls -lh ~/backups/couchdb/
```

(If your database is not called `obsidian`, use the `database` value from
`/opt/stacks/livesync-bridge/dat/config.json`.)

## 2. Make a test copy to try the bridge on first (kserv)

CouchDB 3.5 refuses bare database names in `_replicate` (`local_endpoints_not_supported`):
give both ends as URLs with the admin login.

```sh
docker exec couchdb sh -c 'A="{\"basic\":{\"username\":\"$COUCHDB_USER\",\"password\":\"$COUCHDB_PASSWORD\"}}";
  curl -s -u "$COUCHDB_USER:$COUCHDB_PASSWORD" -H "Content-Type: application/json" \
  -X POST http://localhost:5984/_replicate -d "{
    \"source\": {\"url\": \"http://localhost:5984/obsidian\", \"auth\": $A},
    \"target\": {\"url\": \"http://localhost:5984/obsidian_gnovel_test\", \"auth\": $A},
    \"create_target\": true}"'
```

**Then copy the E2EE salt by hand.** `_replicate` does not copy `_local` documents, and
LiveSync keeps its encryption parameters in `_local/obsidian_livesync_sync_parameters`.
Without it the bridge fails with `OperationError: Decryption failed`. Copy that document
from `obsidian` to `obsidian_gnovel_test` (GET it, drop `_rev`, PUT it). The real `obsidian`
database already has it, so step 5 does not need this.

## 3. A CouchDB user for the bridge, and its config

The bridge does **not** use the admin account or kserv's bridge login. It has its own
non-admin CouchDB user, `gnovel-bridge` (password kept root-only on kserv in
`/root/backup-secrets/couchdb-gnovel-bridge-password`), made a member of
`obsidian_gnovel_test` only. It gets 403 on `obsidian` until step 5.

On Hetzner:

```sh
cp deploy/obsidian/dat/config.example.json deploy/obsidian/dat/config.json
chmod 600 deploy/obsidian/dat/config.json
nano deploy/obsidian/dat/config.json
```

- `username`: `gnovel-bridge`, `password`: its password (above).
- `database`: `obsidian_gnovel_test` for now.
- `passphrase`, `obfuscatePassphrase`, `idDerivationKey`, `pathNormalizationVersion`: copy
  from the couchdb peer in kserv's `/opt/stacks/livesync-bridge/dat/config.json` (the vault's
  encryption settings; leave that bridge itself alone, it is devhub's).

`config.json` is in `.gitignore`.

## 4. Turn it on (Hetzner)

```sh
mkdir -p vault
echo 'OBSIDIAN_VAULT_DIR=/app/vault' >> .env
docker compose up -d                                   # backend and worker see the folder
docker compose --profile obsidian up -d --build obsidian-bridge
docker compose logs -f obsidian-bridge
```

In the app: Outline page → **Obsidian** → folder `Huitzil - Battlefield` → **Save** →
**Sync now**. The bridge log should show the notes going to the database, and any files
already in the vault's `Graphic Novel/` folder arriving in `./vault/`.

## 5. Switch to the real vault (Hetzner)

First, on kserv, add `gnovel-bridge` as a member of the real database: in `obsidian`'s
`_security`, add `"names": ["gnovel-bridge"]` under `members`, keeping the `_admin` roles.
Then:

```sh
docker compose --profile obsidian stop obsidian-bridge
nano deploy/obsidian/dat/config.json            # "database": "obsidian"
docker compose --profile obsidian rm -f obsidian-bridge
docker volume rm gnovel_obsidian_bridge_state   # forget the test database's checkpoints
docker compose --profile obsidian up -d obsidian-bridge
```

Open Obsidian: `Graphic Novel/Huitzil - Battlefield/` should appear within a minute or two.
Then delete `obsidian_gnovel_test` on kserv.

## Good to know

- The worker checks every minute and writes only notes whose content changed.
- When it creates a new folder it waits 5 s before writing into it: the bridge misses files
  written into a folder it is not watching yet. If notes are ever missing in Obsidian,
  `docker compose --profile obsidian restart obsidian-bridge` rescans and sends them.
- Renamed or removed characters keep their old note (it may hold your notes): delete it
  in Obsidian if you do not need it.
- Turning the export off for a project (**Stop syncing**) leaves its notes where they are.
- Editing above the marker in Obsidian is overwritten by the next change in the app.
  Importing your edits back into the app is the next build step.
