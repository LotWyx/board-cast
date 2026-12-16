"""Настройки плат — в базе, в hosts.json остаются только ключи агентов.

У платы в boards: адрес агента (agent_url; agent_address — он же в одном виде, уникальный —
один агент не может быть у двух плат), включена ли, модель ПЛИС. Код платы уникален (0002).

Перенос адресов из hosts.json прошлой версии делает сервер при запуске
(app.hosts.import_legacy): миграции файл плат не видят.

Revision ID: 0008
Revises: 0007
"""
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE boards ADD COLUMN agent_url varchar(200)")
    op.execute("ALTER TABLE boards ADD COLUMN agent_address varchar(200)")
    op.execute("ALTER TABLE boards ADD COLUMN is_enabled boolean NOT NULL DEFAULT true")
    op.execute("ALTER TABLE boards ADD COLUMN chip varchar(32)")
    op.execute("ALTER TABLE boards ADD CONSTRAINT boards_unique_agent UNIQUE (agent_address)")


def downgrade() -> None:
    op.execute("ALTER TABLE boards DROP CONSTRAINT boards_unique_agent")
    op.execute("ALTER TABLE boards DROP COLUMN chip")
    op.execute("ALTER TABLE boards DROP COLUMN is_enabled")
    op.execute("ALTER TABLE boards DROP COLUMN agent_address")
    op.execute("ALTER TABLE boards DROP COLUMN agent_url")
