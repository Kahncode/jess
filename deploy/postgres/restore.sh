#!/bin/sh
# The database as it was at a moment, in a new folder: the `postgres-restore` one-shot of compose.yaml (tech §2.8), which
# `jess go-back` and `jess restore` run. In the official PostgreSQL image, so sh: it has no Python. `postgres-restore-test`
# runs it too, for the monthly test.
#
#   BACKUP     the full backup to start from, by wal-g's name for it
#   UNTIL      the moment, as `2026-12-21 18:00:00+00`; empty: every change there is
#   OLDER      a folder of backups fetched from the bucket, for a moment older than the ones on this server; or empty
#   TEST       `yes` for a database that is thrown away: it saves nothing among the backups, gets no password, must have
#              reached the last change there is, and has its rows counted, on the standard output, with the files you
#              added that it names
#
# PostgreSQL recovers with no network, then becomes a server of its own again: that starts a new timeline, which it
# saves among the local backups like any other change. Its two accounts get this server's passwords: on a new server,
# they are not those the backup was made with.
set -eu
umask 077
wal_g=${WAL_G:-/opt/wal-g/wal-g}
log=/tmp/restore.log
archive=on
[ "${TEST:-}" = yes ] && archive=off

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
        -c unix_socket_directories=/tmp -c hba_file=$HBA_FILE -c hot_standby=on -c archive_mode=$archive \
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

if [ "${TEST:-}" = yes ]; then
    # Recovery ends without an error at a change that is missing or damaged: it must have read into the last one
    timeline=$(echo "$BACKUP" | cut -c 6-13)
    last=$(find "$WALG_FILE_PREFIX/wal_005" -name "$timeline*" | sed -nE 's|.*/([0-9A-F]{24})\.[a-z0-9]+$|\1|p' | sort | tail -n 1)
    reached=$(query "SELECT pg_last_wal_replay_lsn() > '0/0'::pg_lsn + segment_number
        * pg_size_bytes(current_setting('wal_segment_size')) FROM pg_split_walfile_name('$last')")
    if [ "$reached" != t ]; then
        echo "the database's changes stop before the last one, $last: one is missing or damaged" >&2
        exit 1
    fi
    # `next`: every transaction before it is whole in the backup. The first of the last thousand that isn't, which was
    # still running then or was given up, or else the first one after the backup. The rows are counted from the tables
    # themselves, not their indexes, so every page is read and its checksum verified
    psql --no-psqlrc --quiet --host /tmp --username postgres --dbname jess --tuples-only --no-align \
        --set ON_ERROR_STOP=1 --set VERBOSITY=terse <<'SQL'
SET enable_indexscan = off;
SET enable_indexonlyscan = off;
SET enable_bitmapscan = off;
SELECT 'next', coalesce(min(each) FILTER (WHERE pg_xact_status(each::text::xid8) = 'aborted'), max(each) + 1)::text::xid8::xid
FROM (SELECT pg_snapshot_xmax(pg_current_snapshot())::text::bigint AS ended) AS backup,
    generate_series(greatest(ended - 1000, 3), ended - 1) AS each;
SELECT format('SELECT %L, count(*) FROM public.%I', relname, relname) FROM pg_class
WHERE relnamespace = 'public'::regnamespace AND relkind = 'r' ORDER BY relname \gexec
-- The files you added, for the bucket to have: not those of the last day, whose copy may still be on its way. A
-- backup of a release without them has no such table
SELECT $$SELECT 'source', sha256 FROM public.sources WHERE sha256 IS NOT NULL AND created_at < now() - interval '1 day' ORDER BY sha256$$
WHERE to_regclass('public.sources') IS NOT NULL \gexec
SQL
    pg_ctl --pgdata "$PGDATA" --wait --timeout 600 --mode fast stop >/dev/null
    exit
fi

psql --no-psqlrc --quiet --host /tmp --username postgres --dbname postgres --set ON_ERROR_STOP=1 <<SQL
\set owner_password \`cat $SECRETS/db_owner_password\`
\set app_password \`cat $SECRETS/db_app_password\`
ALTER ROLE jess_owner PASSWORD :'owner_password';
ALTER ROLE jess_app PASSWORD :'app_password';
SQL
# Its last changes are saved before it ends
pg_ctl --pgdata "$PGDATA" --wait --timeout 600 --mode fast stop >/dev/null
