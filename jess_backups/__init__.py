"""
The `backups` container: the database's nightly full backup, with wal-g, into `backups/db/` (tech §2.8, D63).

PostgreSQL archives its changes there itself, with the same wal-g (`archive_command` in deploy/compose.yaml); this makes
the full backups they start from, and deletes the old ones. It is a container of its own because it reads PostgreSQL's
files, as their user, and acts as its superuser: neither belongs in `jess`, which parses outside content. It has no
network: it reaches PostgreSQL through its socket, and writes the local backups only.
"""
