"""Платы для пользователя: список, сеанс (занята / с другого устройства / переключение /
продление), прошивка через jobs, живой лог по WebSocket."""
import asyncio
from datetime import timedelta

import httpx
import pytest
from _fakedb import (
    ADMIN_ROW,
    BEARER,
    NOW,
    OTHER_USER,
    USER,
    FakeConn,
    use_db,
    use_hosts,
)
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import deps, storage
from app.main import app
from app.routes import board_dialog, job_events

client = TestClient(app)
# hosts.json: код → адрес агента, ключ, включена ли
HOSTS = {"board-1": {"url": "http://agent:9000", "token": "t", "enabled": True},
         "board-2": {"url": "http://agent2:9000", "token": "t", "enabled": True}}
SESSION = {**BEARER, "B-Session-Id": "10"}
JOB_ID = "4f6f7a2e-0000-4000-8000-000000000001"
# 6 колонок TIMING_COLUMNS: ends_at, expires_at, idle_warning_at, до конца, до истечения, до окна
TIMING = (NOW + timedelta(minutes=90), NOW + timedelta(minutes=35), NOW + timedelta(minutes=30), 5400, 2100, 1800)


def db(monkeypatch, user=USER, handler=None, hosts=HOSTS):
    conn = FakeConn(user, handler)
    use_db(monkeypatch, conn, deps, board_dialog, job_events)
    conn.hosts_file = use_hosts(monkeypatch, hosts)
    return conn


def reasons(conn):
    """Причины завершения сеансов, переданные триггеру журнала."""
    return [p[0] for s, p in conn.ran("SELECT set_config('boardcast.end_reason', %s")]


# ---------- список плат ----------

def test_board_list_statuses_without_holder_ids(monkeypatch):
    hosts = {**HOSTS,
             "board-3": {"url": "http://pc3:9000", "token": "t", "enabled": True},
             "board-4": {"url": "http://pc4:9000", "token": "t", "enabled": False},   # отключена
             "board-5": {"url": "http://pc5:9000", "token": "t", "enabled": True},
             "board-6": {"url": "http://PC5:9000/", "token": "t", "enabled": True}}  # тот же адрес, что у board-5
    rows = [
        (1, "board-1", True, None, None),   # свободна
        (2, "board-2", True, 2, 600),       # занята другим
        (3, "board-3", False, None, None),  # агент не отвечает
        (5, "board-5", True, None, None),   # ошибка в hosts.json
    ]
    conn = db(monkeypatch, handler=lambda sql, p: rows if sql.startswith("SELECT b.board_id") else None, hosts=hosts)
    boards = client.get("/board/boards", headers=BEARER).json()
    assert [b["status"] for b in boards] == ["free", "busy", "unavailable", "unavailable"]
    assert boards[1]["seconds_left"] == 600 and "user_id" not in str(boards)
    # студенту — только включённые из hosts.json; строки boards для них создаются сами
    shown = ["board-1", "board-2", "board-3", "board-5", "board-6"]
    assert conn.ran("SELECT b.board_id")[0][1] == (shown,)
    assert conn.ran("INSERT INTO boards (board_code)")[0][1] == (shown,)
    assert "is_enabled" not in str(conn.queries)


def test_admin_sees_disabled_boards(monkeypatch):
    rows = [(1, "board-1", True, None, None), (2, "board-2", True, 5, 300)]
    conn = db(monkeypatch, ADMIN_ROW, lambda sql, p: rows if sql.startswith("SELECT b.board_id") else None,
              hosts={**HOSTS, "board-1": {**HOSTS["board-1"], "enabled": False}})
    boards = client.get("/board/boards", headers=BEARER).json()
    assert [b["status"] for b in boards] == ["disabled", "mine"]
    assert conn.ran("SELECT b.board_id")[0][1] == (["board-1", "board-2"],)
    assert not conn.has("board_session_log")  # на администратора ограничение не действует


def test_board_list_shows_reconnect_cooldown(monkeypatch):
    rows = [(1, "board-1", True, None, None), (2, "board-2", True, None, None)]

    def handler(sql, params):
        if sql.startswith("SELECT b.board_id"):
            return rows
        if "board_session_log" in sql:
            return [(1, 700)]   # своя плата 1: снова можно через 700 с
        return None

    conn = db(monkeypatch, handler=handler)
    boards = client.get("/board/boards", headers=BEARER).json()
    assert [b["cooldown_seconds"] for b in boards] == [700, None]
    params = conn.has("board_session_log")[0][1]
    assert params["minutes"] == 20 and set(params["reasons"]) == {"released", "switched", "expired", "idle"}


# ---------- подключение ----------

def connect_handler(holder=None, mine=None, board=(1, True), inserted=(10, *TIMING)):
    def handler(sql, params):
        if sql.startswith("DELETE FROM board_sessions WHERE board_session_id") and mine:
            return (mine[1],)   # код платы завершённого сеанса
        if sql.startswith("SELECT board_id, is_available FROM boards"):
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


def cooldown_handler(seconds):
    base = connect_handler()

    def handler(sql, params):
        if "board_session_log" in sql:
            return [(1, seconds)]
        return base(sql, params)
    return handler


def test_connect_refused_during_reconnect_cooldown(monkeypatch, camera_commands):
    conn = db(monkeypatch, handler=cooldown_handler(610))
    r = client.post("/board/sessions/board-1", headers=BEARER)
    assert r.status_code == 409
    assert "через 20 минут" in r.json()["detail"] and "Осталось: 11 мин." in r.json()["detail"]
    assert not conn.ran("WITH s AS ( INSERT") and not camera_commands


def test_admin_ignores_reconnect_cooldown(monkeypatch):
    conn = db(monkeypatch, ADMIN_ROW, cooldown_handler(610))
    assert client.post("/board/sessions/board-1", headers=BEARER).status_code == 201
    assert not conn.has("board_session_log")


def test_connect_other_board_switches_session(monkeypatch):
    conn = db(monkeypatch, handler=connect_handler(mine=(7, "board-2")))
    r = client.post("/board/sessions/board-1", headers=BEARER)
    assert r.status_code == 201 and r.json()["switched_from"] == "board-2"
    assert reasons(conn) == ["switched"]
    assert conn.ran("DELETE FROM board_sessions")[0][1] == (7,)


def test_connect_race_with_own_other_connect(monkeypatch, camera_commands):
    db(monkeypatch, handler=connect_handler(inserted=None, mine=(7, "board-2")))
    assert client.post("/board/sessions/board-1", headers=BEARER).status_code == 409
    assert camera_commands == []   # транзакция откатилась — камеру старого сеанса не трогаем


# ---------- камера включается и выключается вместе с сеансом ----------

def test_connect_turns_camera_on(monkeypatch, camera_commands):
    db(monkeypatch, handler=connect_handler())
    assert client.post("/board/sessions/board-1", headers=BEARER).status_code == 201
    assert camera_commands == [("board-1", "start")]


def test_switch_moves_camera_to_new_board(monkeypatch, camera_commands):
    db(monkeypatch, handler=connect_handler(mine=(7, "board-2")))
    assert client.post("/board/sessions/board-1", headers=BEARER).status_code == 201
    assert camera_commands == [("board-2", "stop"), ("board-1", "start")]


def test_busy_board_does_not_touch_camera(monkeypatch, camera_commands):
    db(monkeypatch, handler=connect_handler(holder=(OTHER_USER[0],)))
    assert client.post("/board/sessions/board-1", headers=BEARER).status_code == 409
    assert camera_commands == []


def test_release_turns_camera_off(monkeypatch, camera_commands):
    def handler(sql, p):
        if sql.startswith("SELECT s.board_session_id"):
            return (10,)
        if sql.startswith("DELETE FROM board_sessions"):
            return ("board-1",)
        return None
    db(monkeypatch, handler=handler)
    assert client.delete("/board/sessions/board-1", headers=BEARER).status_code == 204
    assert camera_commands == [("board-1", "stop")]


def test_expired_sessions_turn_camera_off(monkeypatch, camera_commands):
    def handler(sql, p):
        if sql.startswith("SELECT board_session_id FROM board_sessions WHERE expires_at"):
            return [(10,), (11,)]
        if sql.startswith("DELETE FROM board_sessions"):
            return ({10: "board-1", 11: "board-2"}[p[0]],)
        return None
    db(monkeypatch, handler=handler)
    board_dialog.expire_board_sessions()
    assert camera_commands == [("board-1", "stop"), ("board-2", "stop")]


def _agent(handler):
    return lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.mark.parametrize("session, camera_session, expected", [
    (True, False, "/camera/start"),    # агент перезапускался — камеру надо снова включить
    (False, True, "/camera/stop"),     # сеанс закончился, а stop не дошёл
    (True, True, None),
])
def test_check_boards_reconciles_camera(session, camera_session, expected):
    calls = []

    def agent(request):
        calls.append(request.url.path)
        if request.url.path == "/check":
            return httpx.Response(200, json={"ok": True, "camera_state": {"enabled": True, "session": camera_session}})
        return httpx.Response(200, json={})

    async def probe():
        async with httpx.AsyncClient(transport=httpx.MockTransport(agent)) as c:
            host = {"board_code": "board-1", "board_url": "http://agent:9000", "board_token": "t"}
            return await board_dialog.probe_board(c, host, session)

    assert asyncio.run(probe()) == ("board-1", True)
    assert calls == ["/check"] + ([expected] if expected else [])


@pytest.mark.parametrize("user,code,enabled,available,status", [
    (USER, "board-9", True, True, 404),        # нет в hosts.json
    (USER, "board-1", False, True, 404),       # студент не видит отключённую
    (ADMIN_ROW, "board-1", False, True, 409),  # администратор видит, но подключиться нельзя
    (USER, "board-1", True, False, 503),       # агент не отвечает
])
def test_connect_refused(monkeypatch, user, code, enabled, available, status):
    conn = db(monkeypatch, user, connect_handler(board=(1, available)),
              hosts={**HOSTS, "board-1": {**HOSTS["board-1"], "enabled": enabled}})
    assert client.post(f"/board/sessions/{code}", headers=BEARER).status_code == status
    assert not conn.ran("WITH s AS ( INSERT")


def test_connect_board_with_hosts_conflict(monkeypatch):
    """Тот же адрес агента у двух плат — ни к одной подключиться нельзя."""
    db(monkeypatch, handler=connect_handler(),
       hosts={**HOSTS, "board-3": {"url": "http://AGENT:9000/", "token": "x", "enabled": True}})
    assert client.post("/board/sessions/board-1", headers=BEARER).status_code == 503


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

TARGET = (1, "board-1", True)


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


def test_flash_rejects_sof_for_other_chip(monkeypatch, firmware):
    tmp_path, queued = firmware
    conn = db(monkeypatch, handler=jobs_handler())
    # плата по умолчанию — Cyclone V; файл собран под Cyclone III
    r = upload(body=b"SOF\x00Quartus II 13.1\x00EP3C25F324C8\x00top\x00")
    assert r.status_code == 400 and "Cyclone III" in r.json()["detail"]
    assert queued == [] and not conn.ran("INSERT INTO jobs") and list(tmp_path.glob("*.sof")) == []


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


# ---------- видео ----------

VIDEO = (b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: 4\r\nX-Timestamp: 1\r\n\r\nJPEG\r\n"
         b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: 4\r\nX-Timestamp: 2\r\n\r\nJPEG\r\n")


async def once(data):
    yield data


def video_agent(monkeypatch, response):
    seen = []

    def handler(request):
        seen.append(request)
        return response(request) if callable(response) else response
    monkeypatch.setattr(board_dialog, "video_client", _agent(handler))
    return seen


def test_video_relays_agent_stream(monkeypatch):
    db(monkeypatch, handler=jobs_handler())
    seen = video_agent(monkeypatch, lambda request: httpx.Response(
        200, content=once(VIDEO), headers={"content-type": "multipart/x-mixed-replace; boundary=frame"}))
    r = client.get("/board/video?fps=10&width=960&quality=60", headers=SESSION)
    assert r.status_code == 200 and r.content == VIDEO
    assert r.headers["content-type"] == "multipart/x-mixed-replace; boundary=frame"
    assert r.headers["x-accel-buffering"] == "no" and r.headers["cache-control"] == "no-store"
    assert str(seen[0].url) == "http://agent:9000/video?fps=10.0&width=960&quality=60"
    assert seen[0].headers["authorization"] == "Bearer t"


def test_video_requires_own_session(monkeypatch):
    db(monkeypatch)   # сеанс не найден
    seen = video_agent(monkeypatch, httpx.Response(200, content=VIDEO))
    assert client.get("/board/video", headers=SESSION).status_code == 401
    assert client.get("/board/video", headers=BEARER).status_code == 401
    assert seen == []


@pytest.mark.parametrize("agent_response, status, detail", [
    (httpx.Response(503, json={"detail": "Камера 0 не открылась"}), 503, "Камера 0 не открылась"),
    (httpx.Response(404, json={"detail": "Камера не настроена"}), 404, "На стенде нет камеры"),
    (httpx.Response(401, json={"detail": "Неверный токен"}), 502, "Компьютер стенда отклонил запрос сервера"),
])
def test_video_camera_errors(monkeypatch, agent_response, status, detail):
    db(monkeypatch, handler=jobs_handler())
    video_agent(monkeypatch, agent_response)
    r = client.get("/board/video", headers=SESSION)
    assert r.status_code == status and r.json()["detail"] == detail


def test_video_agent_unreachable(monkeypatch):
    db(monkeypatch, handler=jobs_handler())

    def down(request):
        raise httpx.ConnectError("refused")
    video_agent(monkeypatch, down)
    r = client.get("/board/video", headers=SESSION)
    assert r.status_code == 502 and r.json()["detail"] == "Компьютер стенда недоступен"


def test_video_stops_when_session_ends(monkeypatch):
    db(monkeypatch, handler=jobs_handler())

    async def endless():
        while True:
            yield VIDEO
            await asyncio.sleep(0.01)
    video_agent(monkeypatch, httpx.Response(200, content=endless()))
    monkeypatch.setattr(board_dialog, "VIDEO_SESSION_CHECK_SECONDS", 0)
    monkeypatch.setattr(board_dialog, "_session_alive", lambda session_id: False)
    r = client.get("/board/video", headers=SESSION)
    assert r.status_code == 200 and r.content == VIDEO   # один кусок — и поток закрыт


def test_video_param_limits(monkeypatch):
    db(monkeypatch, handler=jobs_handler())
    video_agent(monkeypatch, httpx.Response(200, content=VIDEO))
    assert client.get("/board/video?fps=0", headers=SESSION).status_code == 422
    assert client.get("/board/video?fps=31", headers=SESSION).status_code == 422
    assert client.get("/board/video?width=100", headers=SESSION).status_code == 422
    assert client.get("/board/video?quality=99", headers=SESSION).status_code == 422


# ---------- чего на сайте нет ----------

@pytest.mark.parametrize("method,url", [
    ("get", "/boards"), ("post", "/boards/1/connect"), ("post", "/send_file"), ("get", "/results"),
    ("get", "/submissions"), ("get", "/labs"), ("post", "/me/password"), ("post", "/register"),
    ("patch", "/admin/users/1"), ("post", "/admin/users"), ("get", "/admin/users"),
])
def test_removed_endpoints(monkeypatch, method, url):
    db(monkeypatch, ADMIN_ROW)
    assert getattr(client, method)(url, headers=BEARER).status_code in (404, 405)


# ---------- hosts.json: повторяющиеся коды и адреса агентов ----------

def test_agent_address_normalized():
    same = ["http://PC1:80/", "http://pc1", "http://pc1/"]
    assert len({board_dialog.agent_address(u) for u in same}) == 1
    assert board_dialog.agent_address("http://localhost:9000") == board_dialog.agent_address("http://127.0.0.1:9000/")
    assert board_dialog.agent_address("http://pc1:9000") != board_dialog.agent_address("http://pc1:9001")


def test_host_conflicts():
    items = [
        {"board_code": "board-1", "board_url": "http://10.0.0.11:9000"},
        {"board_code": "board-2", "board_url": "http://10.0.0.11:9000/"},  # тот же компьютер
        {"board_code": "board-3", "board_url": "http://10.0.0.13:9000"},
        {"board_code": "board-4", "board_url": "http://10.0.0.14:9000"},
        {"board_code": "board-4", "board_url": "http://10.0.0.15:9000"},  # код повторяется
    ]
    errors = board_dialog.host_conflicts(items)
    assert errors == {
        "board-1": "Тот же адрес агента у board-2",
        "board-2": "Тот же адрес агента у board-1",
        "board-4": "Код платы повторяется в hosts.json",
    }


def test_conflicting_boards_are_not_used(monkeypatch):
    use_hosts(monkeypatch, {
        "board-1": {"url": "http://pc1:9000", "token": "a", "enabled": True},
        "board-2": {"url": "http://PC1:9000/", "token": "b", "enabled": True},
        "board-3": {"url": "http://pc3:9000", "token": "c", "enabled": True},
    })
    assert set(board_dialog.load_hosts()) == {"board-3"}
    assert set(board_dialog.host_errors()) == {"board-1", "board-2"}


def test_duplicate_code_in_hosts_object(monkeypatch):
    """Повтор ключа в JSON-объекте json.loads молча затёр бы — его тоже ловим."""
    path = use_hosts(monkeypatch, {})
    path.write_text('{"board-1": {"url": "http://pc1:9000", "token": "a"},'
                    ' "board-1": {"url": "http://pc2:9000", "token": "b"}}')
    assert board_dialog.load_hosts() == {}
    assert board_dialog.host_errors() == {"board-1": "Код платы повторяется в hosts.json"}


def test_hosts_reread_after_change(monkeypatch):
    """Файл правят руками и с сайта — изменения видны без перезапуска."""
    path = use_hosts(monkeypatch, {"board-1": {"url": "http://pc1:9000", "token": "a", "enabled": True}})
    assert board_dialog.load_hosts()["board-1"]["is_enabled"] is True
    path.write_text('{"board-1": {"url": "http://pc1:9000", "token": "a", "enabled": false}, '
                    '"board-2": {"url": "http://pc2:9000", "token": "b"}}')
    hosts = board_dialog.load_hosts()
    assert hosts["board-1"]["is_enabled"] is False and hosts["board-2"]["is_enabled"] is True
