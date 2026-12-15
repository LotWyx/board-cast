"""Роли, отключение плат, сроки сеанса, журналы подключений и входов.

- roles — словарь ролей: 0 student, 1 admin; users.role_id ссылается на него.
- users: ФИО (full_name) и время последнего входа (last_login_at).
- boards: is_enabled (администратор отключает плату) и last_checked_at (последний опрос агента).
- board_sessions: ends_at — жёсткий конец сеанса (подключение + 90 минут),
  last_activity_at — последняя прошивка или подтверждение «я здесь».
  expires_at остаётся фактическим концом: min(ends_at, last_activity_at + 30 + 5 минут).
- board_session_log — журнал подключений к платам. Его ведут триггеры на board_sessions,
  поэтому в него попадает любое завершение сеанса, в том числе фоновыми задачами.
  Причину код уточняет в своей транзакции:
      SELECT set_config('boardcast.end_reason', 'admin', true), set_config('boardcast.actor', '<user_id>', true)
- login_log — журнал входов на сайт: удачные, неудачные, выходы.

Таблицы jobs и statuses (0001) не меняются: в jobs хранится прошивка текущего сеанса.

Revision ID: 0006
Revises: 0005
"""
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

END_REASONS = (
    "released",        # вышел сам
    "switched",        # подключился к другой плате
    "expired",         # закончилось время сеанса
    "idle",            # не подтвердил, что работает, после долгой неактивности
    "board_offline",   # агент платы перестал отвечать
    "board_disabled",  # администратор отключил плату
    "board_deleted",   # администратор удалил плату
    "admin",           # администратор освободил плату
)


def upgrade() -> None:
    reasons = ", ".join(f"'{r}'" for r in END_REASONS)
    op.execute(
        f"""
        CREATE TABLE roles (
            role_id   smallint NOT NULL,
            role_name varchar  NOT NULL,
            CONSTRAINT roles_pk PRIMARY KEY (role_id),
            CONSTRAINT roles_unique_name UNIQUE (role_name)
        );
        INSERT INTO roles (role_id, role_name) VALUES (0, 'student'), (1, 'admin');

        ALTER TABLE users
            ADD COLUMN role_id       smallint NOT NULL DEFAULT 0,
            ADD COLUMN full_name     varchar  NOT NULL DEFAULT '',
            ADD COLUMN last_login_at timestamptz,
            ADD CONSTRAINT users_role_fk FOREIGN KEY (role_id) REFERENCES roles (role_id);

        ALTER TABLE boards
            ADD COLUMN is_enabled      boolean NOT NULL DEFAULT true,
            ADD COLUMN last_checked_at timestamptz;

        ALTER TABLE board_sessions
            ADD COLUMN ends_at          timestamptz,
            ADD COLUMN last_activity_at timestamptz NOT NULL DEFAULT now();
        UPDATE board_sessions SET ends_at = expires_at;
        ALTER TABLE board_sessions ALTER COLUMN ends_at SET NOT NULL;

        CREATE TABLE board_session_log (
            log_id           integer GENERATED ALWAYS AS IDENTITY,
            board_session_id integer NOT NULL,
            board_id         integer,
            board_code       varchar NOT NULL,
            user_id          integer NOT NULL,
            started_at       timestamptz NOT NULL DEFAULT now(),
            last_activity_at timestamptz NOT NULL DEFAULT now(),
            ended_at         timestamptz,
            end_reason       varchar(20),
            ended_by         integer,
            flashes          integer NOT NULL DEFAULT 0,
            CONSTRAINT board_session_log_pk PRIMARY KEY (log_id),
            CONSTRAINT board_session_log_unique_session UNIQUE (board_session_id),
            CONSTRAINT board_session_log_board_fk FOREIGN KEY (board_id)
                REFERENCES boards (board_id) ON DELETE SET NULL,
            CONSTRAINT board_session_log_user_fk FOREIGN KEY (user_id)
                REFERENCES users (user_id) ON DELETE CASCADE,
            CONSTRAINT board_session_log_ended_by_fk FOREIGN KEY (ended_by)
                REFERENCES users (user_id) ON DELETE SET NULL,
            CONSTRAINT board_session_log_reason_check CHECK (end_reason IN ({reasons}))
        );
        CREATE INDEX board_session_log_started_idx ON board_session_log (started_at DESC);
        CREATE INDEX board_session_log_user_idx ON board_session_log (user_id, started_at DESC);

        INSERT INTO board_session_log (board_session_id, board_id, board_code, user_id, started_at)
        SELECT s.board_session_id, s.board_id, b.board_code, s.user_id, COALESCE(s.created_at, now())
        FROM board_sessions s JOIN boards b ON b.board_id = s.board_id;

        CREATE FUNCTION board_session_log_start() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO board_session_log (board_session_id, board_id, board_code, user_id, started_at)
            SELECT NEW.board_session_id, NEW.board_id, b.board_code, NEW.user_id, COALESCE(NEW.created_at, now())
            FROM boards b WHERE b.board_id = NEW.board_id;
            RETURN NEW;
        END $$;

        CREATE FUNCTION board_session_log_touch() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            UPDATE board_session_log SET last_activity_at = NEW.last_activity_at
            WHERE board_session_id = NEW.board_session_id;
            RETURN NEW;
        END $$;

        CREATE FUNCTION board_session_log_end() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            UPDATE board_session_log SET
                ended_at = LEAST(now(), OLD.expires_at),
                end_reason = COALESCE(
                    NULLIF(current_setting('boardcast.end_reason', true), ''),
                    CASE
                        WHEN OLD.expires_at > now() THEN 'released'
                        WHEN OLD.expires_at >= OLD.ends_at THEN 'expired'
                        ELSE 'idle'
                    END),
                ended_by = NULLIF(current_setting('boardcast.actor', true), '')::integer
            WHERE board_session_id = OLD.board_session_id AND ended_at IS NULL;
            RETURN OLD;
        END $$;

        CREATE TRIGGER board_sessions_log_start AFTER INSERT ON board_sessions
            FOR EACH ROW EXECUTE FUNCTION board_session_log_start();
        CREATE TRIGGER board_sessions_log_touch AFTER UPDATE OF last_activity_at ON board_sessions
            FOR EACH ROW EXECUTE FUNCTION board_session_log_touch();
        CREATE TRIGGER board_sessions_log_end AFTER DELETE ON board_sessions
            FOR EACH ROW EXECUTE FUNCTION board_session_log_end();

        CREATE TABLE login_log (
            log_id     integer GENERATED ALWAYS AS IDENTITY,
            user_id    integer,
            login      varchar(64) NOT NULL,
            event      varchar(10) NOT NULL,
            ip         inet,
            user_agent varchar(300) NOT NULL DEFAULT '',
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT login_log_pk PRIMARY KEY (log_id),
            CONSTRAINT login_log_user_fk FOREIGN KEY (user_id) REFERENCES users (user_id) ON DELETE CASCADE,
            CONSTRAINT login_log_event_check CHECK (event IN ('login', 'failed', 'logout'))
        );
        CREATE INDEX login_log_created_idx ON login_log (created_at DESC);
        CREATE INDEX login_log_user_idx ON login_log (user_id, created_at DESC);
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP TABLE login_log;
        DROP TRIGGER board_sessions_log_end ON board_sessions;
        DROP TRIGGER board_sessions_log_touch ON board_sessions;
        DROP TRIGGER board_sessions_log_start ON board_sessions;
        DROP FUNCTION board_session_log_end();
        DROP FUNCTION board_session_log_touch();
        DROP FUNCTION board_session_log_start();
        DROP TABLE board_session_log;
        ALTER TABLE board_sessions DROP COLUMN last_activity_at, DROP COLUMN ends_at;
        ALTER TABLE boards DROP COLUMN last_checked_at, DROP COLUMN is_enabled;
        ALTER TABLE users DROP CONSTRAINT users_role_fk,
            DROP COLUMN last_login_at, DROP COLUMN full_name, DROP COLUMN role_id;
        DROP TABLE roles;
        """
    )
