#!/bin/sh
# Copy the production server's nightly backups (database dumps + images) to this machine,
# over Tailscale. Runs from cron on kserv every night, after the server's 03:00 UTC backup:
#   30 5 * * * /home/kbarcelo/projects/gnovel/scripts/pull-server-backups.sh
# Dumps are kept here for KEEP_DAYS days (the server keeps 7). Images are never deleted here.
# Each run appends a line to $DEST/pull.log; a dump older than two days is logged as a WARNING.
set -eu

SERVER=${GNOVEL_SERVER:-kbweb}                         # ssh alias (~/.ssh/config)
SERVER_TS_IP=${GNOVEL_SERVER_TS_IP:-100.103.164.126}   # its Tailscale address
HOST_KEY_ALIAS=${GNOVEL_SERVER_HOST_KEY:-5.222.31.80}  # known_hosts entry of the server
SRC=${GNOVEL_SERVER_BACKUPS:-apps/gnovel/backups/}
DEST=${GNOVEL_BACKUP_DEST:-$HOME/backups/gnovel-server}
KEEP_DAYS=${GNOVEL_BACKUP_KEEP_DAYS:-30}

mkdir -p "$DEST"
log() { echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') $*" >> "$DEST/pull.log"; }

ssh_cmd="ssh -o BatchMode=yes -o ConnectTimeout=30 -o HostName=$SERVER_TS_IP -o HostKeyAlias=$HOST_KEY_ALIAS"
if ! out=$(rsync -a --stats --exclude='*.partial' --exclude='.gitkeep' -e "$ssh_cmd" \
        "$SERVER:$SRC" "$DEST/" 2>&1); then
    log "ERROR: rsync failed: $(echo "$out" | tail -1)"
    exit 1
fi
copied=$(echo "$out" | sed -n 's/^Number of regular files transferred: //p')
log "ok: ${copied:-0} new files"

find "$DEST" -maxdepth 1 -name '*.dump' -mtime +"$KEEP_DAYS" -delete

if [ -z "$(find "$DEST" -maxdepth 1 -name '*.dump' -mtime -2)" ]; then
    log "WARNING: no dump from the last two days; check the server's backup service"
fi
