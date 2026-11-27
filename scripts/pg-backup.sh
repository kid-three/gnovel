#!/bin/sh
# Nightly Postgres backup. Runs inside the "backup" Compose service.
#   pg-backup.sh         loop forever: dump once a day at BACKUP_HOUR (container time, UTC)
#   pg-backup.sh once    dump now and exit
# Dumps go to /backups as custom-format files (restore with pg_restore).
# Dumps older than BACKUP_KEEP_DAYS days are deleted after each run.
set -u

BACKUP_DIR=/backups
BACKUP_HOUR=${BACKUP_HOUR:-3}
BACKUP_KEEP_DAYS=${BACKUP_KEEP_DAYS:-7}

log() { echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') pg-backup: $*"; }

run_backup() {
    file="$BACKUP_DIR/${PGDATABASE}-$(date -u +%Y%m%d-%H%M%S).dump"
    if pg_dump --format=custom --file="$file.partial"; then
        mv "$file.partial" "$file"
        log "wrote $file ($(du -h "$file" | cut -f1))"
    else
        rm -f "$file.partial"
        log "ERROR: pg_dump failed"
        return 1
    fi
    # Keep today's dump plus the previous (KEEP_DAYS - 1) days.
    find "$BACKUP_DIR" -maxdepth 1 -name '*.dump' -mtime +"$((BACKUP_KEEP_DAYS - 1))" \
        -print -delete | while read -r old; do log "deleted $old"; done
}

seconds_until_next_run() {
    hour=$(date -u +%H | sed 's/^0//')
    minute=$(date -u +%M | sed 's/^0//')
    second=$(date -u +%S | sed 's/^0//')
    now=$(( ${hour:-0} * 3600 + ${minute:-0} * 60 + ${second:-0} ))
    wait=$(( (BACKUP_HOUR * 3600 - now + 86400) % 86400 ))
    [ "$wait" -eq 0 ] && wait=86400
    echo "$wait"
}

if [ "${1:-}" = "once" ]; then
    run_backup
    exit $?
fi

log "started; daily at ${BACKUP_HOUR}:00 UTC, keeping ${BACKUP_KEEP_DAYS} days"
while true; do
    wait=$(seconds_until_next_run)
    log "next backup in ${wait}s"
    sleep "$wait"
    run_backup || true
done
