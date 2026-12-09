# Obsidian export: setting up the bridge on Hetzner

The app writes each project's story as linked notes into `./vault/<project folder>/` on the
server (outline, characters, places, world, and a hub note). A livesync-bridge container
syncs `./vault/` with the vault's `Graphic Novel/` folder in CouchDB on kserv, over
Tailscale. Obsidian then shows them under `Graphic Novel/<project folder>/`.

The app only writes above the marker line in each note; `## My notes` below it is yours.

You do the steps that touch secrets or the vault database (Claude does not read them).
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

```sh
docker exec couchdb sh -c 'curl -s -u "$COUCHDB_USER:$COUCHDB_PASSWORD" \
  -H "Content-Type: application/json" -X POST http://localhost:5984/_replicate \
  -d "{\"source\":\"obsidian\",\"target\":\"obsidian_gnovel_test\",\"create_target\":true}"'
```

The vault user in the bridge config must be able to read and write the copy. If it is not
an admin, add it as a member of `obsidian_gnovel_test` (Fauxton → the database →
Permissions), as it is for `obsidian`.

## 3. Bridge config (Hetzner)

```sh
cp deploy/obsidian/dat/config.example.json deploy/obsidian/dat/config.json
chmod 600 deploy/obsidian/dat/config.json
nano deploy/obsidian/dat/config.json
```

Copy `username`, `password`, `passphrase`, `obfuscatePassphrase` and `idDerivationKey` from
the couchdb peer in kserv's `/opt/stacks/livesync-bridge/dat/config.json`. Set
`"database": "obsidian_gnovel_test"` for now. `config.json` is in `.gitignore`.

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

When the test looks right:

```sh
docker compose --profile obsidian stop obsidian-bridge
nano deploy/obsidian/dat/config.json            # "database": the real one (e.g. obsidian)
docker compose --profile obsidian rm -f obsidian-bridge
docker volume rm gnovel_obsidian_bridge_state   # forget the test database's checkpoints
docker compose --profile obsidian up -d obsidian-bridge
```

Open Obsidian: `Graphic Novel/Huitzil - Battlefield/` should appear within a minute or two.
Then delete the test copy on kserv (Fauxton, or `curl -X DELETE …/obsidian_gnovel_test`).

## Good to know

- The worker checks every minute and writes only notes whose content changed.
- Renamed or removed characters keep their old note (it may hold your notes): delete it
  in Obsidian if you do not need it.
- Turning the export off for a project (**Stop syncing**) leaves its notes where they are.
- Editing above the marker in Obsidian is overwritten by the next change in the app.
  Importing your edits back into the app is the next build step.
