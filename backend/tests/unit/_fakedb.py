"""Заглушка psycopg-соединения для тестов маршрутов (платы, прошивка, админ-панель)."""
import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path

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


# временные hosts.json тестов — в одной папке, она удаляется по окончании
_HOSTS_DIR = tempfile.TemporaryDirectory(prefix="boardcast-test-hosts-")


def use_hosts(monkeypatch, boards: dict[str, dict]) -> Path:
    """Платы теста: код → {url, token, enabled, chip}. Ключи (token) — в настоящий hosts.json
    во временной папке; адрес, enabled и chip — «строки boards» для app.hosts.read() (через неё
    платы читают опрос, камера и прошивка; маршруты сайта читают boards сами — через FakeConn,
    см. board_cols). Возвращает путь к файлу ключей."""
    from app import hosts

    path = Path(tempfile.mkdtemp(dir=_HOSTS_DIR.name)) / "hosts.json"
    path.write_text(json.dumps({code: e["token"] for code, e in boards.items() if e.get("token")}), encoding="utf-8")
    monkeypatch.setattr(hosts, "HOSTS_FILE", path)
    monkeypatch.setattr(hosts, "_board_rows", lambda: [
        (code, e.get("url"), e.get("enabled", True), e.get("chip")) for code, e in sorted(boards.items())
    ])
    hosts._cache.update(key=None, value=None)
    return path


def board_cols(boards: dict[str, dict], code: str) -> tuple:
    """Колонки boards (is_enabled, agent_url, chip) платы из описания теста."""
    e = boards[code]
    return e.get("enabled", True), e.get("url"), e.get("chip")


def hosts_on_disk(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))
