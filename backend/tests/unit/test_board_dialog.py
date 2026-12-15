"""Платы для пользователя: список, сеанс (занята / с другого устройства / переключение /
продление), прошивка через jobs, живой лог по WebSocket."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from _fakedb import ADMIN_ROW, BEARER, NOW, OTHER_USER, USER, FakeConn, use_db
from app import deps, storage
from app.main import app
from app.routes import board_dialog, job_events

client = TestClient(app)
HOSTS = {"board-1": {"board_code": "board-1", "board_url": "http://agent:9000", "board_token": "t"},
         "board-2": {"board_code": "board-2", "board_url": "http://agent2:9000", "board_token": "t"}}
SESSION = {**BEARER, "B-Session-Id": "10"}
JOB_ID = "4f6f7a2e-0000-4000-8000-000000000001"
# 6 колонок TIMING_COLUMNS: ends_at, expires_at, idle_warning_at, до конца, до истечения, до окна
TIMING = (NOW + timedelta(minutes=90), NOW + timedelta(minutes=35), NOW + timedelta(minutes=30), 5400, 2100, 1800)


def db(monkeypatch, user=USER, handler=None):
    conn = FakeConn(user, handler)
    use_db(monkeypatch, conn, deps, board_dialog, job_events)
    monkeypatch.setattr(board_dialog, "load_hosts", lambda: HOSTS)
    return conn


def reasons(conn):
    """Причины завершения сеансов, переданные триггеру журнала."""
    return [p[0] for s, p in conn.ran("SELECT set_config('boardcast.end_reason', %s")]


# ---------- список плат ----------

def test_board_list_statuses_without_holder_ids(monkeypatch):
    rows = [
        (1, "board-1", True, True, None, None),   # свободна
        (2, "board-2", True, True, 2, 600),       # занята другим
        (3, "board-3", True, True, None, None),   # нет в hosts.json
        (4, "board-1x", True, False, None, None),  # агент не отвечает
    ]
    conn = db(monkeypatch, handler=lambda sql, p: rows)
    boards = client.get("/board/boards", headers=BEARER).json()
    assert [b["status"] for b in boards] == ["free", "busy", "unavailable", "unavailable"]
    assert boards[1]["seconds_left"] == 600 and "user_id" not in str(boards)
    assert conn.queries[0][1] == (False,)  # студенту — только включённые


def test_admin_sees_disabled_boards(monkeypatch):
    rows = [(1, "board-1", False, True, None, None), (2, "board-2", True, True, 5, 300)]
    conn = db(monkeypatch, ADMIN_ROW, lambda sql, p: rows)
    boards = client.get("/board/boards", headers=BEARER).json()
    assert [b["status"] for b in boards] == ["disabled", "mine"]
    assert conn.queries[0][1] == (True,)


# ---------- подключение ----------

def connect_handler(holder=None, mine=None, board=(1, True, True), inserted=(10, *TIMING)):
    def handler(sql, params):
        if sql.startswith("SELECT board_id, is_enabled, is_available FROM boards"):
            return board
        if sql.startswith("SELECT user_id FROM board_sessions"):
            return holder
        if sql.startswith("SELECT s.board_session_id, b.board_code FROM board_sessions"):
            return mine
        if sql.startswith("WITH s AS ( INSERT INTO board_sessions"):
            return inserted
        return None
    return handler


def test_connect_free_board(monkeypatch):
    conn = db(monkeypatch, handler=connect_handler())
    r = client.post("/board/sessions/board-1", headers=BEARER)
    assert r.status_code == 201
    body = r.json()
    assert body["board_session_id"] == 10 and body["switched_from"] is None
    assert body["seconds_to_end"] == 5400 and body["seconds_to_idle_warning"] == 1800
    params = conn.ran("WITH s AS ( INSERT INTO board_sessions")[0][1]
    assert params["total"] == 90 and params["idle_total"] == 35 and params["idle"] == 30


def test_connect_busy_board(monkeypatch):
    conn = db(monkeypatch, handler=connect_handler(holder=(2,)))
    r = client.post("/board/sessions/board-1", headers=BEARER)
    assert r.status_code == 409 and r.json()["detail"] == "Плата уже занята"
    assert not conn.ran("WITH s AS ( INSERT")


def test_connect_same_board_from_another_device(monkeypatch):
    conn = db(monkeypatch, handler=connect_handler(holder=(1,)))
    r = client.post("/board/sessions/board-1", headers=BEARER)
    assert r.status_code == 409 and "другого устройства" in r.json()["detail"]
    assert not conn.ran("DELETE FROM board_sessions")


def test_connect_other_board_switches_session(monkeypatch):
    conn = db(monkeypatch, handler=connect_handler(mine=(7, "board-2")))
    r = client.post("/board/sessions/board-1", headers=BEARER)
    assert r.status_code == 201 and r.json()["switched_from"] == "board-2"
    assert reasons(conn) == ["switched"]
    assert conn.ran("DELETE FROM board_sessions")[0][1] == (7,)


def test_connect_race_with_own_other_connect(monkeypatch):
    db(monkeypatch, handler=connect_handler(inserted=None))
    assert client.post("/board/sessions/board-1", headers=BEARER).status_code == 409


@pytest.mark.parametrize("user,board,status", [
    (USER, None, 404),
    (USER, (1, False, True), 404),        # студент не видит отключённую
    (ADMIN_ROW, (1, False, True), 409),   # администратор видит, но подключиться нельзя
    (USER, (1, True, False), 503),
])
def test_connect_refused(monkeypatch, user, board, status):
    conn = db(monkeypatch, user, connect_handler(board=board))
    assert client.post("/board/sessions/board-1", headers=BEARER).status_code == status
    assert not conn.ran("WITH s AS ( INSERT")


def test_connect_board_missing_from_hosts(monkeypatch):
    db(monkeypatch, handler=connect_handler())
    assert client.post("/board/sessions/board-9", headers=BEARER).status_code == 503


# ---------- сеанс: текущий, продление, выход ----------

def test_current_session_hides_session_id(monkeypatch):
    db(monkeypatch, handler=lambda sql, p: (1, "board-1", *TIMING))
    body = client.get("/board/sessions/current", headers=BEARER).json()
    assert body["board_code"] == "board-1" and "board_session_id" not in body


def test_current_session_none(monkeypatch):
    db(monkeypatch)
    r = client.get("/board/sessions/current", headers=BEARER)
    assert r.status_code == 404 and r.json()["detail"] == "Вы не подключены к плате"


def test_current_session_explains_why_it_ended(monkeypatch):
    conn = db(monkeypatch, handler=lambda sql, p: ("idle",) if "FROM board_session_log" in sql else None)
    r = client.get("/board/sessions/current", headers=BEARER)
    assert r.status_code == 404 and r.json()["detail"] == "Сеанс завершён из-за неактивности"
    # истёкший сеанс завершается сразу — причину пишет триггер журнала
    assert conn.queries[0][0].startswith("DELETE FROM board_sessions") and "expires_at <= now()" in conn.queries[0][0]


def test_extend_needs_session_id_of_this_device(monkeypatch):
    conn = db(monkeypatch)
    assert client.post("/board/sessions/board-1/extend", headers=BEARER).status_code == 401
    assert conn.queries == []


def test_extend_restarts_idle_countdown(monkeypatch):
    conn = db(monkeypatch, handler=lambda sql, p: TIMING)
    r = client.post("/board/sessions/board-1/extend", headers=SESSION)
    assert r.status_code == 200 and r.json()["seconds_left"] == 2100
    sql, params = conn.queries[0]
    assert "last_activity_at = now()" in sql and "LEAST(ends_at" in sql
    assert params["session"] == 10 and params["user"] == 1


def test_extend_after_end(monkeypatch):
    db(monkeypatch)
    assert client.post("/board/sessions/board-1/extend", headers=SESSION).status_code == 410


def test_idle_warning_hidden_when_time_limit_comes_first(monkeypatch):
    late = (NOW + timedelta(minutes=10), NOW + timedelta(minutes=10), NOW + timedelta(minutes=30), 600, 600, 1800)
    db(monkeypatch, handler=lambda sql, p: late)
    body = client.post("/board/sessions/board-1/extend", headers=SESSION).json()
    assert body["idle_warning_at"] is None and body["seconds_to_idle_warning"] is None


def test_release_own_session(monkeypatch):
    conn = db(monkeypatch, handler=lambda sql, p: (10,) if sql.startswith("SELECT s.board_session_id") else None)
    assert client.delete("/board/sessions/board-1", headers=BEARER).status_code == 204
    assert reasons(conn) == ["released"]
    assert conn.ran("SELECT s.board_session_id")[0][1] == ("board-1", 1)  # только свой сеанс


# ---------- прошивка ----------

TARGET = (1, "board-1", True, True)


def jobs_handler(current=None):
    def handler(sql, params):
        if "FROM board_sessions s JOIN boards b" in sql and "s.board_session_id = %s AND s.user_id" in sql:
            return TARGET
        if sql.startswith("SELECT 1 FROM board_sessions"):
            return (1,)
        if sql.startswith("SELECT status_id FROM jobs"):
            return current
        return None
    return handler


@pytest.fixture
def firmware(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "FIRMWARE_DIR", tmp_path)
    queued = []
    from app import flash
    monkeypatch.setattr(flash.run_flash, "delay", lambda job_id: queued.append(job_id))
    return tmp_path, queued


def upload(name="lab1.sof", body=b"SOF", headers=SESSION):
    return client.post("/board/jobs", headers=headers, files={"file": (name, body)})


def test_flash_requires_session_id(monkeypatch, firmware):
    db(monkeypatch, handler=jobs_handler())
    assert upload(headers=BEARER).status_code == 401


def test_flash_queues_job(monkeypatch, firmware):
    tmp_path, queued = firmware
    conn = db(monkeypatch, handler=jobs_handler())
    r = upload()
    assert r.status_code == 202
    job_id = r.json()["job_id"]
    assert queued == [job_id]
    sql, params = conn.ran("INSERT INTO jobs")[0]
    assert "ON CONFLICT (board_session_id) DO UPDATE" in sql and params[2] == board_dialog.QUEUED
    assert '"filename": "lab1.sof"' in params[1] and params[3] == 10
    assert conn.ran("UPDATE board_sessions SET last_activity_at = now()")  # прошивка = активность
    assert conn.ran("UPDATE board_session_log SET flashes = flashes + 1")
    assert len(list(tmp_path.glob("*.sof"))) == 1


def test_flash_refused_while_flashing(monkeypatch, firmware):
    tmp_path, queued = firmware
    conn = db(monkeypatch, handler=jobs_handler(current=(board_dialog.PROCESSING,)))
    r = upload()
    assert r.status_code == 409 and queued == []
    assert not conn.ran("INSERT INTO jobs")
    assert list(tmp_path.glob("*.sof")) == []  # файл не остаётся


@pytest.mark.parametrize("name,body,status", [("lab1.pof", b"SOF", 400), ("lab1.sof", b"", 400)])
def test_flash_rejects_bad_file(monkeypatch, firmware, name, body, status):
    db(monkeypatch, handler=jobs_handler())
    assert upload(name, body).status_code == status


def test_job_status(monkeypatch):
    payload = {"filename": "lab1.sof", "flash_ok": True, "log": "Info: ok", "aborted": False}

    def handler(sql, params):
        if sql.startswith("SELECT j.job_id"):
            return (JOB_ID, 2, "done", None, payload)
        return jobs_handler()(sql, params)

    db(monkeypatch, handler=handler)
    body = client.get("/board/jobs/status", headers=SESSION).json()
    assert body["job_id"] == JOB_ID and body["status"] == "done" and body["log"] == "Info: ok"


# ---------- WebSocket ----------

def job_row(user_id=1, status_id=2, status="done", aborted=False):
    payload = {"filename": "lab1.sof", "flash_ok": status_id == 2, "log": "Info: a\nInfo: b", "aborted": aborted}
    return (user_id, JOB_ID, status_id, status, None, payload)


def test_websocket_requires_token(monkeypatch):
    db(monkeypatch, None)
    with client.websocket_connect(f"/ws/jobs/{JOB_ID}") as ws:
        ws.send_json({"token": "bad"})
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_json()
    assert e.value.code == 4401


def test_websocket_hides_other_users_job(monkeypatch):
    db(monkeypatch, OTHER_USER, lambda sql, p: job_row(user_id=1))
    with client.websocket_connect(f"/ws/jobs/{JOB_ID}") as ws:
        ws.send_json({"token": "sometoken"})
        with pytest.raises(WebSocketDisconnect) as e:
            ws.receive_json()
    assert e.value.code == 4404


def test_websocket_replays_finished_job(monkeypatch):
    db(monkeypatch, USER, lambda sql, p: job_row(status_id=3, status="failed", aborted=True))

    class NoRedis:
        def pubsub(self):
            return self

        async def subscribe(self, *a):
            pass

        async def lrange(self, *a):
            return []

        async def aclose(self):
            pass

    monkeypatch.setattr(job_events.aioredis, "from_url", lambda url: NoRedis())
    with client.websocket_connect(f"/ws/jobs/{JOB_ID}") as ws:
        ws.send_json({"token": "sometoken"})
        events = [ws.receive_json() for _ in range(3)]
    assert [e["type"] for e in events] == ["line", "line", "done"]
    assert events[-1]["status"] == "aborted"


# ---------- чего на сайте нет ----------

@pytest.mark.parametrize("method,url", [
    ("get", "/boards"), ("post", "/boards/1/connect"), ("post", "/send_file"), ("get", "/results"),
    ("get", "/submissions"), ("get", "/labs"), ("post", "/me/password"), ("post", "/register"),
    ("patch", "/admin/users/1"), ("post", "/admin/users"),
])
def test_removed_endpoints(monkeypatch, method, url):
    db(monkeypatch, ADMIN_ROW)
    assert getattr(client, method)(url, headers=BEARER).status_code in (404, 405)
