"""
Keys for your other agents, what each is working on, and the change sets they write

Revision ID: 0102
Revises: 0101
Create Date: 2026-12-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import (
    created_at_column,
    item_fk,
    protect_user_rows,
    record_changes,
    run_sql_script,
    user_fk,
    user_id_column,
)

revision: str = "0102"
down_revision: str | None = "0101"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

KEYS, TOKENS, NOTES = "agent_keys", "agent_tokens", "agent_notes"
ACTORS = "actor IN ('you', 'jess', 'system')"
ACTORS_WITH_AGENTS = "actor IN ('you', 'jess', 'system', 'agent')"
ORIGINS = "origin_kind IN ('you', 'jess_breakdown', 'extracted', 'import')"
ORIGINS_WITH_AGENTS = "origin_kind IN ('you', 'jess_breakdown', 'extracted', 'import', 'agent')"
CANDIDATE = "state = 'active' OR priority IS NULL OR origin_kind = 'you'"
CANDIDATE_WITH_AGENTS = "state = 'active' OR priority IS NULL OR origin_kind IN ('you', 'agent')"

# `jess_agent_key` runs as the owner, as `jess_signed_in_user` does: knowing the token is what lets in, before any user
# is set. `jess_agent_spaces` is null outside an agent's transaction: read once a query, not once a row.
FUNCTIONS = """
    CREATE FUNCTION jess_agent_key(p_token_hash bytea) RETURNS TABLE (key_id uuid, user_id uuid)
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public AS $$
    DECLARE
        found_key uuid;
        found_user uuid;
        last_used timestamptz;
    BEGIN
        SELECT t.key_id, t.user_id, t.last_used_at INTO found_key, found_user, last_used
            FROM agent_tokens t JOIN agent_keys k ON k.id = t.key_id
            WHERE t.token_hash = p_token_hash AND k.removed_at IS NULL
                AND (k.ends_at IS NULL OR k.ends_at > clock_timestamp());
        IF found_key IS NULL THEN
            RETURN;
        END IF;
        IF (last_used IS NULL OR last_used < now() - interval '1 minute')
            AND current_setting('transaction_read_only') = 'off' THEN
            UPDATE agent_tokens t SET last_used_at = now() WHERE t.token_hash = p_token_hash;
        END IF;
        RETURN QUERY SELECT found_key, found_user;
    END $$;
    REVOKE ALL ON FUNCTION jess_agent_key(bytea) FROM PUBLIC;
    GRANT EXECUTE ON FUNCTION jess_agent_key(bytea) TO jess_app;

    CREATE FUNCTION jess_agent_spaces() RETURNS uuid[] LANGUAGE sql STABLE AS $$
        SELECT nullif(current_setting('jess.agent_spaces', true), '')::uuid[]
    $$;
    CREATE POLICY agent_spaces ON items AS RESTRICTIVE TO jess_app USING (
        (SELECT jess_agent_spaces()) IS NULL OR space_id = ANY ((SELECT jess_agent_spaces())::uuid[])
    );
"""


def _replace_check(table: str, name: str, rule: str) -> None:
    op.drop_constraint(op.f(f"ck_{table}_{name}"), table, type_="check")
    op.create_check_constraint(op.f(f"ck_{table}_{name}"), table, rule)


def _keys() -> None:
    op.create_table(
        KEYS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("can_read", sa.Boolean(), nullable=False),
        sa.Column("can_add", sa.Boolean(), nullable=False),
        sa.Column("can_update", sa.Boolean(), nullable=False),
        sa.Column("trusted", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("space_ids", sa.ARRAY(sa.Uuid()), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=True),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("removed_at", sa.DateTime(timezone=True), nullable=True),
        created_at_column(),
        sa.CheckConstraint("name = btrim(name) AND length(name) BETWEEN 1 AND 60", name=op.f("ck_agent_keys_name")),
        sa.CheckConstraint("(ends_on IS NULL) = (ends_at IS NULL)", name=op.f("ck_agent_keys_ends")),
        user_fk(KEYS),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_keys")),
    )
    op.create_table(
        TOKENS,
        sa.Column("key_id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("token_hash", sa.LargeBinary(), nullable=False),
        created_at_column(),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        user_fk(TOKENS),
        sa.ForeignKeyConstraint(
            ["key_id"], ["agent_keys.id"], name=op.f("fk_agent_tokens_key_id_agent_keys"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("key_id", name=op.f("pk_agent_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_agent_tokens_token_hash")),
    )


def _notes() -> None:
    op.create_table(
        NOTES,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("item_id", sa.Uuid(), nullable=False),
        sa.Column("key_id", sa.Uuid(), nullable=False),
        sa.Column("link", sa.Text(), nullable=True),
        sa.Column("until", sa.DateTime(timezone=True), nullable=False),
        created_at_column(),
        sa.CheckConstraint("length(link) BETWEEN 1 AND 2000", name=op.f("ck_agent_notes_link")),
        user_fk(NOTES),
        item_fk(NOTES),
        sa.ForeignKeyConstraint(["key_id"], ["agent_keys.id"], name=op.f("fk_agent_notes_key_id_agent_keys")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_notes")),
        sa.UniqueConstraint("item_id", name=op.f("uq_agent_notes_item_id")),
    )
    op.create_index(op.f("ix_agent_notes_key_id"), NOTES, ["key_id"])


def upgrade() -> None:
    _keys()
    _notes()
    tables = [*(protect_user_rows(each) for each in (KEYS, TOKENS, NOTES)), record_changes(KEYS), record_changes(NOTES)]
    run_sql_script("".join(tables) + FUNCTIONS)
    op.add_column("change_sets", sa.Column("agent_key_id", sa.Uuid(), nullable=True))
    op.add_column("change_sets", sa.Column("outside", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.create_index(
        op.f("ix_change_sets_agent_key_id"),
        "change_sets",
        ["agent_key_id"],
        postgresql_where="agent_key_id IS NOT NULL",
    )
    _replace_check("change_sets", "actor", ACTORS_WITH_AGENTS)
    op.create_check_constraint(
        op.f("ck_change_sets_agent"),
        "change_sets",
        "(actor = 'agent') = (agent_key_id IS NOT NULL) AND (NOT outside OR actor = 'agent')",
    )
    _replace_check("item_events", "actor", ACTORS_WITH_AGENTS)
    _replace_check("items", "origin_kind", ORIGINS_WITH_AGENTS)
    _replace_check("items", "candidate", CANDIDATE_WITH_AGENTS)


def _forget_agents() -> None:
    """What they did stays, as Jess's."""
    run_sql_script("""
        UPDATE item_events SET actor = 'jess' WHERE actor = 'agent';
        ALTER TABLE change_sets DROP CONSTRAINT ck_change_sets_agent;
        UPDATE change_sets SET actor = 'jess' WHERE actor = 'agent';
        ALTER TABLE items DISABLE TRIGGER USER;
        UPDATE items SET priority = NULL WHERE origin_kind = 'agent' AND state = 'candidate';
        UPDATE items SET origin_kind = 'you', origin_ref = NULL WHERE origin_kind = 'agent';
        ALTER TABLE items ENABLE TRIGGER USER;
    """)


def downgrade() -> None:
    _forget_agents()
    _replace_check("items", "candidate", CANDIDATE)
    _replace_check("items", "origin_kind", ORIGINS)
    _replace_check("item_events", "actor", ACTORS)
    _replace_check("change_sets", "actor", ACTORS)
    op.drop_index(op.f("ix_change_sets_agent_key_id"), "change_sets")
    op.drop_column("change_sets", "outside")
    op.drop_column("change_sets", "agent_key_id")
    run_sql_script("""
        DROP POLICY agent_spaces ON items;
        DROP FUNCTION jess_agent_spaces();
        DROP FUNCTION jess_agent_key(bytea);
    """)
    for table in (NOTES, TOKENS, KEYS):
        op.drop_table(table)
