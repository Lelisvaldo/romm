"""The store's own text id on each store library entry

Revision ID: 0164_storefront_launch_ref
Revises: 0163_storefront_accounts
Create Date: 2026-12-06 00:00:00.000000

"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "0164_storefront_launch_ref"
down_revision = "0163_storefront_accounts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("storefront_library_entries", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("launch_ref", sa.String(length=255), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table("storefront_library_entries", schema=None) as batch_op:
        batch_op.drop_column("launch_ref")
