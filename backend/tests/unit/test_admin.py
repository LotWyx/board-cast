"""Админ-панель: доступ, платы (вкл./откл., все сразу, переименование, удаление), журналы
подключений и входов, аккаунты только для просмотра."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app import deps
from app.main import app
from app.routes import admin, board_dialog
from tests.unit._fakedb import ADMIN_ROW, BEARER, NOW, USER, FakeConn, use_db

client = TestClient(app)
HOSTS = {"board-1": {"board_code": "board-1", "board_url": "http://agent:9000/", "board_token": "t"}}
JOB_ID = "4f6f7a2e-0000-4000-8000-000000000001"
# строка admin.BOARDS_SQL: плата занята студентом, идёт прошивка
BOARD_ROW = (1, "board-1", True, True, 0, NOW,
             77, NOW, NOW, NOW, NOW, 1, "student", "Иванов Иван Иванович",
             JOB_ID, 1, "lab1.sof", NOW.isoformat())


def db(monkeypatch, user=ADMIN_ROW, handler=None):
    conn = FakeConn(user, handler)
    use_db(monkeypatch, conn, deps, board_dialog)
    monkeypatch.setattr(board_dialog, "load_hosts", lambda: HOSTS)
    monkeypatch.setattr(admin, "load_hosts", lambda: HOSTS)
    return conn


def reasons(conn):
    return [p for s, p in conn.ran("SELECT set_config('boardcast.end_reason', %s")]


@pytest.mark.parametrize("method,url", [
    ("get", "/admin/boards"), ("get", "/admin/users"), ("get", "/admin/sessions"), ("get", "/admin/logins"),
    ("post", "/admin/boards/1/release"), ("patch", "/admin/boards/1"), ("delete", "/admin/boards/1"),
    ("post", "/admin/boards/disable-all"), ("post", "/admin/boards/enable-all"),
])
def test_admin_only(monkeypatch, method, url):
    conn = db(monkeypatch, USER)
    assert getattr(client, method)(url, headers=BEARER).status_code == 403
    assert conn.queries == []


def test_boards_overview(monkeypatch):
    db(monkeypatch, handler=lambda sql, p: [BOARD_ROW])
    [board] = client.get("/admin/boards", headers=BEARER).json()
    assert board["configured"] and board["is_enabled"] and board["agent_url"] == "http://agent:9000/"
    assert board["session"]["user"] == {"user_id": 1, "login": "student", "full_name": "Иванов Иван Иванович"}
    assert board["flash"] == {"job_id": JOB_ID, "status": "processing", "filename": "lab1.sof",
                              "created_at": NOW.isoformat()}
    assert "maintenance" not in board and "board_token" not in str(board)


def _session_handler(sql, params):
    if sql.startswith("SELECT board_session_id FROM board_sessions"):
        return [(77,)]
    if "FROM boards b" in sql:
        return [BOARD_ROW]
    if sql.startswith("UPDATE boards SET board_code"):
        return (params[1] if params[1] is not None else True,)
    if sql.startswith("SELECT 1 FROM boards"):
        return (1,)
    return None


def test_release_board_logs_admin_reason(monkeypatch):
    conn = db(monkeypatch, handler=_session_handler)
    assert client.post("/admin/boards/1/release", headers=BEARER).status_code == 200
    assert reasons(conn) == [("admin", "5")]
    assert conn.ran("DELETE FROM board_sessions")[0][1] == (77,)


def test_release_free_board(monkeypatch):
    db(monkeypatch)
    assert client.post("/admin/boards/1/release", headers=BEARER).status_code == 404


def test_disable_board_ends_session(monkeypatch):
    conn = db(monkeypatch, handler=_session_handler)
    r = client.patch("/admin/boards/1", headers=BEARER, json={"is_enabled": False})
    assert r.status_code == 200
    assert conn.ran("UPDATE boards SET board_code")[0][1] == (None, False, 1)
    assert reasons(conn) == [("board_disabled", "5")]


def test_rename_board(monkeypatch):
    conn = db(monkeypatch, handler=_session_handler)
    assert client.patch("/admin/boards/1", headers=BEARER, json={"board_code": "board-7"}).status_code == 200
    assert conn.ran("UPDATE boards SET board_code")[0][1] == ("board-7", None, 1)
    assert reasons(conn) == []  # включённая плата: сеанс не трогаем


def test_rename_rejects_bad_code(monkeypatch):
    db(monkeypatch, handler=_session_handler)
    assert client.patch("/admin/boards/1", headers=BEARER, json={"board_code": "board 1; drop"}).status_code == 422


def test_maintenance_is_gone(monkeypatch):
    conn = db(monkeypatch, handler=_session_handler)
    client.patch("/admin/boards/1", headers=BEARER, json={"maintenance": True})
    assert "maintenance" not in str(conn.queries)


def test_delete_board(monkeypatch):
    conn = db(monkeypatch, handler=_session_handler)
    assert client.delete("/admin/boards/1", headers=BEARER).status_code == 204
    assert reasons(conn) == [("board_deleted", "5")]
    assert conn.ran("DELETE FROM boards WHERE board_id")[0][1] == (1,)


def test_delete_unknown_board(monkeypatch):
    conn = db(monkeypatch)
    assert client.delete("/admin/boards/9", headers=BEARER).status_code == 404
    assert not conn.ran("DELETE")


def test_disable_all_boards(monkeypatch):
    def handler(sql, params):
        if sql.startswith("SELECT board_session_id FROM board_sessions"):
            return [(77,), (78,)]
        return None

    conn = db(monkeypatch, handler=handler)
    r = client.post("/admin/boards/disable-all", headers=BEARER)
    assert r.status_code == 200 and r.json()["sessions_ended"] == 2
    assert conn.ran("UPDATE boards SET is_enabled = false")
    assert reasons(conn) == [("board_disabled", "5")] * 2
    assert conn.ran("SELECT board_session_id FROM board_sessions")[0][1] == {"board": None}  # все платы


def test_enable_all_boards(monkeypatch):
    conn = db(monkeypatch)
    assert client.post("/admin/boards/enable-all", headers=BEARER).status_code == 200
    assert conn.ran("UPDATE boards SET is_enabled = true")


def _agent(monkeypatch, handler):
    real = httpx.Client
    monkeypatch.setattr(admin.httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))


def test_check_board_ok_restores_availability(monkeypatch):
    conn = db(monkeypatch, handler=lambda sql, p: [BOARD_ROW] if "FROM boards b" in sql else None)
    seen = []

    def agent(request):
        seen.append((str(request.url), request.headers["authorization"]))
        return httpx.Response(200, json={"ok": True, "cables": ["USB-Blaster [USB-0]"], "camera": True, "output": ""})

    _agent(monkeypatch, agent)
    r = client.post("/admin/boards/1/check", headers=BEARER).json()
    assert r["ok"] and r["cables"] == ["USB-Blaster [USB-0]"] and r["camera"] is True
    assert seen == [("http://agent:9000/check", "Bearer t")]
    assert conn.ran("UPDATE boards SET last_checked_at = now()")[0][1] == (True, True, 1)


def test_check_board_unreachable(monkeypatch):
    conn = db(monkeypatch, handler=lambda sql, p: [BOARD_ROW] if "FROM boards b" in sql else None)

    def agent(request):
        raise httpx.ConnectError("refused")

    _agent(monkeypatch, agent)
    r = client.post("/admin/boards/1/check", headers=BEARER).json()
    assert r == {"ok": False, "error": "Компьютер стенда недоступен"}
    assert not conn.ran("UPDATE boards")


def test_abort_nothing_running(monkeypatch):
    db(monkeypatch, handler=lambda sql, p: [BOARD_ROW] if "FROM boards b" in sql else None)
    _agent(monkeypatch, lambda request: httpx.Response(409, json={"ok": False}))
    assert client.post("/admin/boards/1/abort", headers=BEARER).status_code == 409


def test_accounts_are_read_only(monkeypatch):
    conn = db(monkeypatch)
    assert client.post("/admin/users", headers=BEARER, json={"login": "x"}).status_code == 405
    assert client.patch("/admin/users/1", headers=BEARER, json={"is_active": False}).status_code in (404, 405)
    assert client.post("/admin/users/1/password", headers=BEARER).status_code == 404
    assert not conn.ran("INSERT INTO users") and not conn.ran("UPDATE users") and not conn.ran("DELETE")


def test_accounts_list(monkeypatch):
    rows = [(5, "admin", "admin", "Администратор", True, NOW, NOW, True, None),
            (1, "student", "student", "Иванов Иван Иванович", True, NOW, None, False, "board-1")]
    db(monkeypatch, handler=lambda sql, p: rows if "FROM users u" in sql else None)
    r = client.get("/admin/users", headers=BEARER).json()
    assert [u["role"] for u in r] == ["admin", "student"] and r[1]["board_code"] == "board-1"
    assert "group_name" not in r[0]


def test_sessions_filter_and_escape(monkeypatch):
    row = (3, 1, "board-1", 1, "student", "Иванов", "student", NOW, NOW, None, None, None, True, 600, 2, 1)
    conn = db(monkeypatch, handler=lambda sql, p: [row])
    r = client.get("/admin/sessions?q=50%_&active=true&board_id=1", headers=BEARER).json()
    item = r["items"][0]
    assert r["total"] == 1 and item["seconds"] == 600 and item["active"] and item["flashes"] == 2
    params = conn.queries[0][1]
    assert params["q"] == "%50\\%\\_%" and params["active"] is True and params["board_id"] == 1


def test_login_journal(monkeypatch):
    rows = [(9, NOW, "login", "student", "10.0.0.5", "Firefox", 1, "student", "Иванов Иван Иванович", 2),
            (8, NOW, "failed", "nobody", None, "", None, None, None, 2)]
    conn = db(monkeypatch, handler=lambda sql, p: rows)
    r = client.get("/admin/logins?event=failed&q=ivan", headers=BEARER).json()
    assert r["total"] == 2
    assert r["items"][0]["user"] == {"user_id": 1, "login": "student", "full_name": "Иванов Иван Иванович"}
    assert r["items"][1]["user"] is None and r["items"][1]["login"] == "nobody"
    params = conn.queries[0][1]
    assert params["event"] == "failed" and params["q"] == "%ivan%"


def test_login_journal_rejects_unknown_event(monkeypatch):
    db(monkeypatch)
    assert client.get("/admin/logins?event=hack", headers=BEARER).status_code == 422
