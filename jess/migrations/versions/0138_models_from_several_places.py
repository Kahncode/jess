"""
Models from several places: a place beside each model, picks that are ordered lists, and what rests

What was there came from OpenRouter.

Revision ID: 0138
Revises: 0136
Create Date: 2027-01-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from jess.migrations.user_data import protect_user_rows, run_sql_script, user_fk, user_id_column

revision: str = "0138"
down_revision: str | None = "0136"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

PRICES, CHOICES, RESTS, COSTS, CHATS = "model_prices", "model_choices", "model_rests", "cost_entries", "chats"
PLACES = "place IN ('openrouter', 'openai', 'anthropic')"
WITH_PLACE = (PRICES, CHOICES, COSTS)
OLD_PRICES = "read_price >= 0 AND written_price >= 0 AND call_price >= 0"
NEW_PRICES = f"{OLD_PRICES} AND plain_price >= 0 AND cached_price >= 0"
REST_CHECKS = {"place": PLACES, "model": "length(model) BETWEEN 1 AND 200", "failures": "failures >= 1"}
BY_POSITION, BY_MODEL = "uq_model_choices_user_id_slot_position", "uq_model_choices_user_id_slot_place_model"


def upgrade() -> None:
    for table in WITH_PLACE:
        op.add_column(table, sa.Column("place", sa.Text(), server_default="openrouter", nullable=False))
        op.alter_column(table, "place", server_default=None)
        op.create_check_constraint(op.f(f"ck_{table}_place"), table, PLACES)
    _prices()
    op.add_column(CHOICES, sa.Column("position", sa.Integer(), server_default="0", nullable=False))
    op.alter_column(CHOICES, "position", server_default=None)
    op.create_check_constraint(op.f("ck_model_choices_position"), CHOICES, "position >= 0")
    op.drop_constraint(op.f("uq_model_choices_user_id_slot"), CHOICES, type_="unique")
    late = {"deferrable": True, "initially": "DEFERRED"}
    op.create_unique_constraint(op.f(BY_POSITION), CHOICES, ["user_id", "slot", "position"], **late)
    op.create_unique_constraint(op.f(BY_MODEL), CHOICES, ["user_id", "slot", "place", "model"], **late)
    op.add_column(COSTS, sa.Column("instead", sa.Boolean(), server_default=sa.false(), nullable=False))
    op.add_column(CHATS, sa.Column("place", sa.Text(), nullable=True))
    op.execute("UPDATE chats SET place = 'openrouter' WHERE model IS NOT NULL")
    op.create_check_constraint(op.f("ck_chats_model"), CHATS, "(place IS NULL) = (model IS NULL)")
    _cards()
    _rests()


def _cards() -> None:
    """Those that suggest a model say where both come from."""
    op.execute("ALTER TABLE decisions DISABLE TRIGGER USER")
    op.execute("""
        UPDATE decisions SET about = jsonb_set(
            jsonb_set(about, '{yours,place}', '"openrouter"'), '{other,place}', '"openrouter"'
        ) WHERE kind IN ('models.better', 'models.ending') AND about IS NOT NULL
    """)
    op.execute("ALTER TABLE decisions ENABLE TRIGGER USER")


def _prices() -> None:
    op.add_column(PRICES, sa.Column("plain_price", sa.Numeric(20, 12), nullable=True))
    op.add_column(PRICES, sa.Column("cached_price", sa.Numeric(20, 12), nullable=True))
    op.execute("UPDATE model_prices SET plain_price = read_price, cached_price = read_price")
    op.alter_column(PRICES, "plain_price", nullable=False)
    op.alter_column(PRICES, "cached_price", nullable=False)
    op.drop_constraint(op.f("ck_model_prices_prices"), PRICES, type_="check")
    op.create_check_constraint(op.f("ck_model_prices_prices"), PRICES, NEW_PRICES)
    op.drop_constraint(op.f("uq_model_prices_user_id_model"), PRICES, type_="unique")
    op.create_unique_constraint(op.f("uq_model_prices_user_id_place_model"), PRICES, ["user_id", "place", "model"])


def _rests() -> None:
    op.create_table(
        RESTS,
        sa.Column("id", sa.Uuid(), nullable=False),
        user_id_column(),
        sa.Column("place", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=True),
        sa.Column("why", sa.Text(), nullable=False),
        sa.Column("failures", sa.Integer(), nullable=False),
        sa.Column("until", sa.DateTime(timezone=True), nullable=False),
        *(sa.CheckConstraint(check, name=op.f(f"ck_{RESTS}_{name}")) for name, check in REST_CHECKS.items()),
        user_fk(RESTS),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{RESTS}")),
        sa.UniqueConstraint(
            "user_id",
            "place",
            "model",
            name=op.f("uq_model_rests_user_id_place_model"),
            postgresql_nulls_not_distinct=True,
        ),
    )
    run_sql_script(protect_user_rows(RESTS))


def downgrade() -> None:
    op.drop_table(RESTS)
    op.drop_constraint(op.f("ck_chats_model"), CHATS, type_="check")
    op.execute("UPDATE chats SET model = NULL WHERE place <> 'openrouter'")
    op.drop_column(CHATS, "place")
    op.drop_column(COSTS, "instead")
    # Before, a pick was one model of OpenRouter's
    op.execute("ALTER TABLE model_choices DISABLE TRIGGER USER")
    op.execute("DELETE FROM model_choices WHERE place <> 'openrouter'")
    op.execute("""
        DELETE FROM model_choices later USING model_choices first
        WHERE first.user_id = later.user_id AND first.slot = later.slot AND first.position < later.position
    """)
    op.execute("ALTER TABLE model_choices ENABLE TRIGGER USER")
    op.drop_constraint(op.f(BY_MODEL), CHOICES, type_="unique")
    op.drop_constraint(op.f(BY_POSITION), CHOICES, type_="unique")
    op.create_unique_constraint(op.f("uq_model_choices_user_id_slot"), CHOICES, ["user_id", "slot"])
    op.drop_column(CHOICES, "position")
    op.execute("DELETE FROM model_prices WHERE place <> 'openrouter'")
    op.drop_constraint(op.f("uq_model_prices_user_id_place_model"), PRICES, type_="unique")
    op.create_unique_constraint(op.f("uq_model_prices_user_id_model"), PRICES, ["user_id", "model"])
    op.drop_constraint(op.f("ck_model_prices_prices"), PRICES, type_="check")
    op.create_check_constraint(op.f("ck_model_prices_prices"), PRICES, OLD_PRICES)
    op.drop_column(PRICES, "cached_price")
    op.drop_column(PRICES, "plain_price")
    for table in WITH_PLACE:
        op.drop_constraint(op.f(f"ck_{table}_place"), table, type_="check")
        op.drop_column(table, "place")
