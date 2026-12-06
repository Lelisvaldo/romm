"""Classify the apps a store sells: games, DLC and apps to ignore

Revision ID: 0162_storefront_apps
Revises: 0161_user_steam_progression
Create Date: 2026-12-06 00:00:00.000000

"""

import sqlalchemy as sa
from alembic import op

from utils.database import CustomJSON

# revision identifiers, used by Alembic.
revision = "0162_storefront_apps"
down_revision = "0161_user_steam_progression"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "storefront_apps",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("storefront", sa.String(length=32), nullable=False),
        sa.Column("app_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=400), nullable=False),
        sa.Column("store_found", sa.Boolean(), nullable=True),
        sa.Column("store_type", sa.String(length=50), nullable=True),
        sa.Column("store_category_ids", CustomJSON(), nullable=False),
        sa.Column("store_genres", CustomJSON(), nullable=False),
        sa.Column("store_parent_app_id", sa.Integer(), nullable=True),
        sa.Column("checked_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.String(length=100), nullable=True),
        sa.Column("vr", sa.String(length=16), nullable=False),
        sa.Column("parent_app_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("storefront", "app_id", name="unique_storefront_app"),
        if_not_exists=True,
    )
    op.create_index(
        "ix_storefront_apps_parent",
        "storefront_apps",
        ["storefront", "parent_app_id"],
        unique=False,
        if_not_exists=True,
    )


def downgrade() -> None:
    op.drop_table("storefront_apps", if_exists=True)
