"""Включена ли плата — только в hosts.json.

hosts.json — единственный источник плат (адрес агента, ключ, enabled); в базе от платы
хранится только код, который связывает файл с сеансами и журналом.

Revision ID: 0007
Revises: 0006
"""
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE boards DROP COLUMN is_enabled")


def downgrade() -> None:
    op.execute("ALTER TABLE boards ADD COLUMN is_enabled boolean NOT NULL DEFAULT true")
