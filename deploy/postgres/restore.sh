#!/bin/sh
# The database as it was at a moment, in a new folder: the `postgres-restore` one-shot of compose.yaml (tech §2.8), which
# `jess go-back` and `jess restore` run. In the official PostgreSQL image, so sh: it has no Python.
#
#   BACKUP     the full backup to start from, by wal-g's name for it
#   UNTIL      the moment, as `2026-12-21 18:00:00+00`; empty: every change there is
#   OLDER      a folder of backups fetched from the bucket, for a moment older than the ones on this server; or empty
#
# PostgreSQL recovers with no network, then becomes a server of its own again: that starts a new timeline, which it
# saves among the local backups like any other change. Its two accounts get this server's passwords: on a new server,
# they are not those the backup was made with.
set -eu
umask 077
wal_g=${WAL_G:-/opt/wal-g/wal-g}
log=/tmp/restore.log

# Whatever a restore cut short left: the folder is only ever this script's until it ends
rm -rf "$PGDATA"
mkdir -p "$PGDATA"
WALG_FILE_PREFIX=${OLDER:-$WALG_FILE_PREFIX} "$wal_g" backup-fetch "$PGDATA" "$BACKUP"
chmod 700 "$PGDATA"
touch "$PGDATA/recovery.signal"

# The changes, and every timeline there was: a new one never takes the name of one before
fetch="$wal_g wal-fetch \"%f\" \"%p\""
if [ -n "${OLDER:-}" ]; then
    fetch="WALG_FILE_PREFIX=$OLDER $fetch || $fetch"
fi
# `current`: the timeline of the full backup. One Jess went back from may be newer, and is not what this moment was
start() {
    pg_ctl --pgdata "$PGDATA" --wait --timeout 3600 --log "$log" --options "-c listen_addresses='' \
        -c unix_socket_directories=/tmp -c hba_file=$HBA_FILE -c hot_standby=on -c archive_mode=on \
        -c archive_command='umask 027 && $wal_g wal-push \"%p\" || exit 1' -c restore_command='$fetch' \
        -c recovery_target_timeline=current -c recovery_target_time='${UNTIL:-}' -c recovery_target_action=promote" start
}
query() { psql --no-psqlrc --host /tmp --username postgres --dbname postgres --tuples-only --no-align --command "$1"; }
failed() {
    grep -E 'FATAL|PANIC' "$log" | tail -n 1 >&2
    exit 1
}
start >/dev/null || failed
until [ "$(query 'SELECT pg_is_in_recovery()' 2>/dev/null)" = f ]; do
    pg_ctl --pgdata "$PGDATA" status >/dev/null || failed
    sleep 0.2
done

psql --no-psqlrc --quiet --host /tmp --username postgres --dbname postgres --set ON_ERROR_STOP=1 <<SQL
\set owner_password \`cat $SECRETS/db_owner_password\`
\set app_password \`cat $SECRETS/db_app_password\`
ALTER ROLE jess_owner PASSWORD :'owner_password';
ALTER ROLE jess_app PASSWORD :'app_password';
SQL
# Its last changes are saved before it ends
pg_ctl --pgdata "$PGDATA" --wait --timeout 600 --mode fast stop >/dev/null
