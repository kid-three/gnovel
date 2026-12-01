#!/bin/sh
# Nightly backup of the database and the generated images. Runs inside the "backup" Compose service.
#   pg-backup.sh         loop forever: back up once a day at BACKUP_HOUR (container time, UTC)
#   pg-backup.sh once    back up now and exit
# Database: /backups/*.dump, custom format (restore with pg_restore). Dumps older than
# BACKUP_KEEP_DAYS days are deleted after each run.
# Images: /media (read-only) is copied into /backups/media. Image files are never rewritten,
# so only new files are copied, and files deleted in the app are kept in the backup.
set -u

BACKUP_DIR=/backups
MEDIA_DIR=/media
BACKUP_HOUR=${BACKUP_HOUR:-3}
BACKUP_KEEP_DAYS=${BACKUP_KEEP_DAYS:-7}

log() { echo "$(date -u '+%Y-%m-%dT%H:%M:%SZ') backup: $*"; }

dump_database() {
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

copy_media() {
    if [ ! -d "$MEDIA_DIR" ]; then
        log "no $MEDIA_DIR mounted; skipping images"
        return 0
    fi
    mkdir -p "$BACKUP_DIR/media"
    # File by file: BusyBox cp -n/-u skip whole folders that already exist.
    new=0
    failed=0
    cd "$MEDIA_DIR" || return 1
    for src in $(find . -type f); do
        dest="$BACKUP_DIR/media/${src#./}"
        [ -e "$dest" ] && continue
        if mkdir -p "$(dirname "$dest")" && cp "$src" "$dest.partial" && mv "$dest.partial" "$dest"; then
            new=$((new + 1))
        else
            rm -f "$dest.partial"
            failed=$((failed + 1))
        fi
    done
    cd / || return 1
    total=$(find "$BACKUP_DIR/media" -type f | wc -l)
    log "images: $new new, $total in backup ($(du -sh "$BACKUP_DIR/media" | cut -f1))"
    if [ "$failed" -gt 0 ]; then
        log "ERROR: $failed images could not be copied"
        return 1
    fi
}

run_backup() {
    status=0
    dump_database || status=1
    copy_media || status=1
    return $status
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

log "started; daily at ${BACKUP_HOUR}:00 UTC, keeping ${BACKUP_KEEP_DAYS} days of dumps"
while true; do
    wait=$(seconds_until_next_run)
    log "next backup in ${wait}s"
    sleep "$wait"
    run_backup || true
done
