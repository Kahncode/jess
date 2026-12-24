"""
What going back leaves as it is now, though the database holds it (tech §2.8).

- The passkeys and the sessions: a passkey you removed must not sign in again, nor one you added since be lost.
- The secret inventory, with the uses: it says what the vault holds, and the vault is not rolled back.

Both databases are then of the running release, so the rows fit. It also makes the database read-only, as the one Jess
left is: only the end of going back lifts the pause, once Jess is healthy.
"""

TABLES = ("passkeys", "sessions", "secrets", "secret_uses")

# The rows are the database's own a moment ago, so they are loaded without the checks between tables, then the one link
# that leads out of them is checked: a space made since doesn't exist in the other database
BEFORE = f"""\\set ON_ERROR_STOP on
BEGIN;
SET LOCAL session_replication_role = replica;
TRUNCATE {", ".join(f"public.{table}" for table in TABLES)};
"""
AFTER = """
UPDATE public.secrets SET space_id = NULL WHERE space_id NOT IN (SELECT id FROM public.spaces);
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM public.passkeys WHERE user_id NOT IN (SELECT id FROM public.users)) THEN
        RAISE EXCEPTION 'Jess had no user yet at that moment';
    END IF;
END $$;
UPDATE public.update_pause SET state = 'read_only', changed_at = now();
COMMIT;
"""


def dump_arguments() -> tuple[str, ...]:
    return ("pg_dump", "--data-only", *(f"--table=public.{table}" for table in TABLES))
