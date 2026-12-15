"""Заглушка psycopg-соединения для тестов маршрутов (платы, прошивка, админ-панель)."""
from datetime import datetime, timezone

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
BEARER = {"Authorization": "Bearer sometoken"}
# строки deps.user_from_token: user_id, login, role_name, full_name
USER = (1, "student", "student", "Иванов Иван Иванович")
OTHER_USER = (2, "other", "student", "")
ADMIN_ROW = (5, "admin", "admin", "Администратор")


class FakeResult:
    def __init__(self, value):
        self.value = value
        self.rowcount = len(value) if isinstance(value, list) else int(value is not None)

    def fetchone(self):
        if isinstance(self.value, list):
            return self.value[0] if self.value else None
        return self.value

    def fetchall(self):
        if self.value is None:
            return []
        return self.value if isinstance(self.value, list) else [self.value]


class FakeConn:
    """handler(sql, params) решает, что вернуть; запрос токена отвечает пользователем user."""

    def __init__(self, user=USER, handler=None, error=None):
        self.user = user
        self.handler = handler or (lambda sql, params: None)
        self.error = error
        self.queries = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, params=()):
        sql = " ".join(sql.split())
        if "FROM user_sessions s JOIN users u" in sql:  # проверка токена (deps.user_from_token)
            return FakeResult(self.user)
        if self.error:
            raise self.error
        self.queries.append((sql, params))
        return FakeResult(self.handler(sql, params))

    def ran(self, prefix):
        return [(s, p) for s, p in self.queries if s.startswith(prefix)]

    def has(self, fragment):
        return [(s, p) for s, p in self.queries if fragment in s]


def use_db(monkeypatch, conn, *modules):
    for module in modules:
        monkeypatch.setattr(module, "connect", lambda: conn)
