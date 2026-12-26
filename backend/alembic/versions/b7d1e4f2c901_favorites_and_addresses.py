"""add favorites and user_addresses tables

Revision ID: b7d1e4f2c901
Revises: a9b542a5554e
Create Date: 2026-12-24 13:25:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "b7d1e4f2c901"
down_revision: Union[str, Sequence[str], None] = "a9b542a5554e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create favorites and user_addresses tables without modifying existing data."""
    op.create_table(
        "favorites",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("item_type", sa.String(length=20), nullable=False),
        sa.Column("item_id", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("item_type IN ('restaurant', 'dish')", name="ck_favorites_item_type"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "item_type", "item_id", name="uq_favorites_user_item"),
    )
    op.create_index("ix_favorites_user_type", "favorites", ["user_id", "item_type"], unique=False)

    op.create_table(
        "user_addresses",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("label", sa.String(length=50), nullable=False),
        sa.Column("address_line", sa.Text(), nullable=False),
        sa.Column("city", sa.String(length=50), nullable=False),
        sa.Column("lat", sa.Float(), nullable=True),
        sa.Column("lng", sa.Float(), nullable=True),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_user_addresses_user_default",
        "user_addresses",
        ["user_id", "is_default"],
        unique=False,
    )


def downgrade() -> None:
    """Drop user_addresses and favorites tables cleanly."""
    op.drop_index("ix_user_addresses_user_default", table_name="user_addresses")
    op.drop_table("user_addresses")
    op.drop_index("ix_favorites_user_type", table_name="favorites")
    op.drop_table("favorites")
