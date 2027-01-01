"""Администратор: доступ, платы (вкл./откл., все сразу, добавление, удаление — в базе, ключи
агентов — в hosts.json), журнал подключений; аккаунтов и журнала входов на сайте нет."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app import deps
from app.main import app
from app.routes import admin, board_dialog
from tests.unit._fakedb import (
    ADMIN_ROW,
    BEARER,
    NOW,
    USER,
    FakeConn,
    hosts_on_disk,
    use_db,
    use_hosts,
)

client = TestClient(app)
HOSTS = {"board-1": {"url": "http://agent:9000/", "token": "t", "enabled": True}}
JOB_ID = "4f6f7a2e-0000-4000-8000-000000000001"
# строка admin.BOARDS_SQL: плата занята студентом, идёт прошивка
BOARD_ROW = (1, "board-1", True, 0, NOW,
             "http://agent:9000/", True, None,
             77, NOW, NOW, NOW, NOW, 1, "student", "Иванов Иван Иванович",
             JOB_ID, 1, "lab1.sof", NOW.isoformat())


def db(monkeypatch, user=ADMIN_ROW, handler=None, hosts=HOSTS):
    conn = FakeConn(user, handler)
    use_db(monkeypatch, conn, deps, board_dialog)
    conn.hosts_file = use_hosts(monkeypatch, hosts)
    return conn


def reasons(conn):
    return [p for s, p in conn.ran("SELECT set_config('boardcast.end_reason', %s")]


@pytest.mark.parametrize("method,url", [
    ("get", "/admin/boards"), ("get", "/admin/sessions"),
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
    if sql.startswith("SELECT board_code FROM boards"):
        return ("board-1",)
    return None


def test_release_board_logs_admin_reason(monkeypatch, camera_commands):
    def handler(sql, params):
        if sql.startswith("DELETE FROM board_sessions"):
            return ("board-1",)
        return _session_handler(sql, params)
    conn = db(monkeypatch, handler=handler)
    assert client.post("/admin/boards/1/release", headers=BEARER).status_code == 200
    assert reasons(conn) == [("admin", "5")]
    assert conn.ran("DELETE FROM board_sessions")[0][1] == (77,)
    assert camera_commands == [("board-1", "stop")]   # камера выключается вместе с сеансом


def test_release_free_board(monkeypatch):
    db(monkeypatch)
    assert client.post("/admin/boards/1/release", headers=BEARER).status_code == 404


def test_disable_board_ends_session(monkeypatch):
    conn = db(monkeypatch, handler=_session_handler)
    r = client.patch("/admin/boards/1", headers=BEARER, json={"is_enabled": False})
    assert r.status_code == 200
    assert conn.ran("UPDATE boards SET is_enabled")[0][1] == (False, 1)
    assert reasons(conn) == [("board_disabled", "5")]
    assert hosts_on_disk(conn.hosts_file) == {"board-1": "t"}   # в файле только ключ


def test_enable_board_keeps_session(monkeypatch):
    conn = db(monkeypatch, handler=_session_handler)
    assert client.patch("/admin/boards/1", headers=BEARER, json={"is_enabled": True}).status_code == 200
    assert conn.ran("UPDATE boards SET is_enabled")[0][1] == (True, 1)
    assert reasons(conn) == []


def test_rename_is_gone(monkeypatch):
    """Код платы связывает базу с ключом в hosts.json; переименования на сайте нет."""
    conn = db(monkeypatch, handler=_session_handler)
    assert client.patch("/admin/boards/1", headers=BEARER, json={"board_code": "board-7"}).status_code == 422
    assert not conn.ran("UPDATE") and hosts_on_disk(conn.hosts_file) == {"board-1": "t"}


def test_maintenance_is_gone(monkeypatch):
    conn = db(monkeypatch, handler=_session_handler)
    client.patch("/admin/boards/1", headers=BEARER, json={"is_enabled": True, "maintenance": True})
    assert "maintenance" not in str(conn.queries) and "maintenance" not in conn.hosts_file.read_text()


def test_delete_board(monkeypatch):
    conn = db(monkeypatch, handler=_session_handler)
    assert client.delete("/admin/boards/1", headers=BEARER).status_code == 204
    assert reasons(conn) == [("board_deleted", "5")]
    assert conn.ran("DELETE FROM boards WHERE board_id")[0][1] == (1,)
    assert hosts_on_disk(conn.hosts_file) == {}


def test_delete_unknown_board(monkeypatch):
    conn = db(monkeypatch)
    assert client.delete("/admin/boards/9", headers=BEARER).status_code == 404
    assert not conn.ran("DELETE")


def test_disable_all_boards(monkeypatch):
    def handler(sql, params):
        if sql.startswith("SELECT board_session_id FROM board_sessions"):
            return [(77,), (78,)]
        return None

    conn = db(monkeypatch, handler=lambda sql, p: 1 if sql.startswith("UPDATE boards") else handler(sql, p))
    r = client.post("/admin/boards/disable-all", headers=BEARER)
    assert r.status_code == 200 and r.json() == {"disabled": 1, "sessions_ended": 2}
    assert conn.ran("UPDATE boards SET is_enabled = false WHERE is_enabled")
    assert reasons(conn) == [("board_disabled", "5")] * 2
    assert conn.ran("SELECT board_session_id FROM board_sessions")[0][1] == {"board": None}  # все платы


def test_enable_all_boards(monkeypatch):
    conn = db(monkeypatch, handler=lambda sql, p: 1 if sql.startswith("UPDATE boards") else None)
    r = client.post("/admin/boards/enable-all", headers=BEARER)
    assert r.status_code == 200 and r.json() == {"enabled": 1}
    assert conn.ran("UPDATE boards SET is_enabled = true WHERE NOT is_enabled")
    assert reasons(conn) == []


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


def test_check_board_without_power(monkeypatch):
    """Кабель виден, а ПЛИС не отвечает: проверка неудачна, причина — от агента."""
    conn = db(monkeypatch, handler=lambda sql, p: [BOARD_ROW] if "FROM boards b" in sql else None)
    problem = "Программатор подключён, но плата не отвечает. Проверьте, что у неё включено питание."
    _agent(monkeypatch, lambda request: httpx.Response(200, json={
        "ok": False, "cables": ["USB-Blaster [USB-0]"], "devices": [], "camera": None,
        "output": f"{problem}\n\n1) USB-Blaster [USB-0]\nError (213019): Can't scan JTAG chain."}))
    r = client.post("/admin/boards/1/check", headers=BEARER).json()
    assert not r["ok"] and r["devices"] == [] and r["error"] == problem
    assert conn.ran("UPDATE boards SET last_checked_at = now()")[0][1] == (False, False, 1)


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
    # раздела «Пользователи» на сайте нет: ни списка, ни изменения учётных записей
    assert client.get("/admin/users", headers=BEARER).status_code == 404
    assert client.post("/admin/users", headers=BEARER, json={"login": "x"}).status_code in (404, 405)
    assert client.patch("/admin/users/1", headers=BEARER, json={"is_active": False}).status_code in (404, 405)
    assert client.post("/admin/users/1/password", headers=BEARER).status_code == 404
    assert not conn.ran("INSERT INTO users") and not conn.ran("UPDATE users") and not conn.ran("DELETE")


def test_sessions_filter_and_escape(monkeypatch):
    row = (3, 1, "board-1", 1, "student", "Иванов", "student", NOW, NOW, None, None, None, True, 600, 2, 1)
    conn = db(monkeypatch, handler=lambda sql, p: [row])
    r = client.get("/admin/sessions?q=50%_&active=true&board_id=1", headers=BEARER).json()
    item = r["items"][0]
    assert r["total"] == 1 and item["seconds"] == 600 and item["active"] and item["flashes"] == 2
    params = conn.queries[0][1]
    assert params["q"] == "%50\\%\\_%" and params["active"] is True and params["board_id"] == 1


@pytest.mark.parametrize("q, like", [("ivanov@tpu.ru", "%ivanov%"), ("ivanov@tp", "%ivanov%"),
                                     ("ivanov@gmail", "%ivanov@gmail%")])
def test_search_by_email(monkeypatch, q, like):
    """Поиск по почте ищет по логину (часть до @)."""
    conn = db(monkeypatch, handler=lambda sql, p: [])
    client.get(f"/admin/sessions?q={q}", headers=BEARER)
    assert conn.queries[0][1]["q"] == like


def test_login_journal_is_not_served(monkeypatch):
    """Журнал входов пишется в БД, но на сайте его нет."""
    db(monkeypatch)
    assert client.get("/admin/logins", headers=BEARER).status_code == 404


def test_board_without_key_shows_reason(monkeypatch):
    """Плата в базе, а ключа в hosts.json нет: не используется, причина видна администратору."""
    row2 = (2, "board-2") + BOARD_ROW[2:5] + ("http://pc2:9000", True, None) + (None,) * 12
    db(monkeypatch, handler=lambda sql, p: [BOARD_ROW, row2] if "FROM boards b" in sql else None)
    b1, b2 = client.get("/admin/boards", headers=BEARER).json()
    assert b1["configured"] is True and b1["config_error"] is None
    assert b2["configured"] is False and "не привязан" in b2["config_error"]


# ---------- добавление платы ----------

def _added_handler(sql, params):
    """Пустая база, кроме board-1 (код и адрес http://agent:9000)."""
    if sql.startswith("SELECT 1 FROM boards WHERE board_code"):
        return (1,) if params[0] == "board-1" else None
    if sql.startswith("SELECT board_code FROM boards WHERE agent_address"):
        return ("board-1",) if params[0] == "agent:9000" else None
    if sql.startswith("INSERT INTO boards"):
        return (3,)
    if "FROM boards b" in sql:
        return [(3, "board-3", False, 0, None, "http://10.0.0.13:9000", True, "5CGXFC5C6F27C7") + (None,) * 12]
    return None


def _pairing_agent(monkeypatch, status=200, output="Стенд привязан"):
    """Поддельный агент: запоминает, что прислал сервер в POST /pair."""
    seen = []

    def handler(request):
        seen.append((str(request.url), json.loads(request.content)))
        return httpx.Response(status, json={"ok": status == 200, "output": output})
    _agent(monkeypatch, handler)
    return seen


NEW_BOARD = {"board_code": "board-3", "board_url": "http://10.0.0.13:9000/", "pair_code": "482 913"}


def test_add_board_saves_chip(monkeypatch):
    conn = db(monkeypatch, handler=_added_handler)
    _pairing_agent(monkeypatch)
    r = client.post("/admin/boards", headers=BEARER, json={**NEW_BOARD, "chip": " ep3c25f324c8 "})
    assert r.status_code == 201
    assert conn.ran("INSERT INTO boards")[0][1][-1] == "EP3C25F324C8"


def test_add_board_rejects_bad_chip(monkeypatch):
    db(monkeypatch, handler=_added_handler)
    seen = _pairing_agent(monkeypatch)
    r = client.post("/admin/boards", headers=BEARER, json={**NEW_BOARD, "chip": "Cyclone III"})
    assert r.status_code == 422 and seen == []


def test_add_board_pairs_agent(monkeypatch):
    conn = db(monkeypatch, handler=_added_handler)
    seen = _pairing_agent(monkeypatch)
    r = client.post("/admin/boards", headers=BEARER, json=NEW_BOARD)
    assert r.status_code == 201 and r.json()["board_code"] == "board-3"
    assert "token" not in r.text   # ключ знают только сервер и агент
    [(url, sent)] = seen
    assert url == "http://10.0.0.13:9000/pair" and sent["code"] == "482913" and len(sent["token"]) >= 40
    # в базе — адрес и модель (не указана — чип по умолчанию, записывается явно), в файле — ключ
    assert conn.ran("INSERT INTO boards")[0][1] == ("board-3", "http://10.0.0.13:9000", "10.0.0.13:9000", "5CGXFC5C6F27C7")
    assert hosts_on_disk(conn.hosts_file) == {"board-1": "t", "board-3": sent["token"]}
    assert oct(conn.hosts_file.stat().st_mode & 0o777) == "0o600"  # в файле ключи агентов
    assert conn.ran("SELECT pg_advisory_xact_lock")   # добавления идут по очереди


@pytest.mark.parametrize("status, output, expected, message", [
    (403, "Неверный код привязки", 400, "Неверный код привязки."),
    (403, "Неверный код привязки. На стенде показан новый код", 400, "На стенде показан новый код."),
    (409, "Стенд уже привязан к серверу", 409, "--unpair"),
    (404, "Not Found", 502, "обновите"),
])
def test_add_board_agent_refuses(monkeypatch, status, output, expected, message):
    conn = db(monkeypatch, handler=_added_handler)
    _pairing_agent(monkeypatch, status, output)
    r = client.post("/admin/boards", headers=BEARER, json=NEW_BOARD)
    assert r.status_code == expected and message in r.json()["detail"]
    assert set(hosts_on_disk(conn.hosts_file)) == {"board-1"}   # в файл не попало
    assert not conn.ran("INSERT INTO boards")


def test_add_board_wrong_stand_number(monkeypatch):
    """Адрес …:9000/3, а у агента два стенда — подсказываем, что номер в адресе неверный."""
    conn = db(monkeypatch, handler=_added_handler)
    _agent(monkeypatch, lambda request: httpx.Response(404, json={"detail": "Стенда с таким номером нет"}))
    r = client.post("/admin/boards", headers=BEARER, json={**NEW_BOARD, "board_url": "http://10.0.0.13:9000/3"})
    assert r.status_code == 400 and "нет стенда с таким номером" in r.json()["detail"]
    assert not conn.ran("INSERT INTO boards")


def test_add_second_stand_of_agent(monkeypatch):
    """Второй стенд того же компьютера — адрес с номером: запрос привязки идёт на …/2/pair."""
    conn = db(monkeypatch, handler=_added_handler)
    seen = _pairing_agent(monkeypatch)
    r = client.post("/admin/boards", headers=BEARER, json={**NEW_BOARD, "board_url": "http://10.0.0.13:9000/2"})
    assert r.status_code == 201
    assert seen[0][0] == "http://10.0.0.13:9000/2/pair"
    assert conn.ran("INSERT INTO boards")[0][1][1:3] == ("http://10.0.0.13:9000/2", "10.0.0.13:9000/2")


def test_add_board_agent_unreachable(monkeypatch):
    conn = db(monkeypatch, handler=_added_handler)

    def handler(request):
        raise httpx.ConnectError("refused")
    _agent(monkeypatch, handler)
    r = client.post("/admin/boards", headers=BEARER, json=NEW_BOARD)
    assert r.status_code == 502 and "не отвечает" in r.json()["detail"]
    assert set(hosts_on_disk(conn.hosts_file)) == {"board-1"} and not conn.ran("INSERT INTO boards")


@pytest.mark.parametrize("body, status", [
    ({**NEW_BOARD, "board_code": "board-1"}, 409),               # код занят
    ({**NEW_BOARD, "board_url": "http://AGENT:9000"}, 409),      # адрес занят
    ({**NEW_BOARD, "board_code": "board 9"}, 422),
    ({**NEW_BOARD, "board_url": "ftp://10.0.0.99"}, 422),
    ({**NEW_BOARD, "pair_code": "48291"}, 422),
    ({k: v for k, v in NEW_BOARD.items() if k != "pair_code"}, 422),
])
def test_add_board_rejects(monkeypatch, body, status):
    conn = db(monkeypatch, handler=_added_handler)
    seen = _pairing_agent(monkeypatch)
    assert client.post("/admin/boards", headers=BEARER, json=body).status_code == status
    assert seen == []   # к агенту не ходили
    assert set(hosts_on_disk(conn.hosts_file)) == {"board-1"} and not conn.ran("INSERT INTO boards")


# ---------- видео для администратора ----------

VIDEO = b"--frame\r\nContent-Type: image/jpeg\r\nX-Timestamp: 1\r\n\r\n\xff\xd8\xff\xd9\r\n"


def _video_agent(monkeypatch, response):
    seen = []

    def handler(request):
        seen.append(request)
        return response() if callable(response) else response
    real = httpx.AsyncClient
    monkeypatch.setattr(board_dialog, "video_client", lambda: real(transport=httpx.MockTransport(handler)))
    return seen


def _code_handler(sql, params):
    return ("board-1", "http://agent:9000/", None) if sql.startswith("SELECT board_code, agent_url, chip FROM boards") else None


def test_admin_video_streams_without_session(monkeypatch):
    """Тот же MJPEG-поток, что у студента, а не кадры по одному; сеанс не нужен."""
    conn = db(monkeypatch, handler=_code_handler)
    async def stream():   # поток, как у агента, — не готовое тело
        yield VIDEO
    seen = _video_agent(monkeypatch, lambda: httpx.Response(
        200, content=stream(), headers={"content-type": "multipart/x-mixed-replace; boundary=frame"}))
    r = client.get("/admin/boards/1/video?fps=15&width=640&quality=50", headers=BEARER)
    assert r.status_code == 200 and r.content == VIDEO
    assert r.headers["content-type"].startswith("multipart/x-mixed-replace") and r.headers["x-accel-buffering"] == "no"
    assert str(seen[0].url) == "http://agent:9000/video?fps=15.0&width=640&quality=50"
    assert seen[0].headers["authorization"] == "Bearer t"
    assert not conn.has("board_sessions")


def test_admin_video_only_for_admin(monkeypatch):
    db(monkeypatch, USER, handler=_code_handler)
    seen = _video_agent(monkeypatch, httpx.Response(200, content=VIDEO))
    assert client.get("/admin/boards/1/video", headers=BEARER).status_code == 403
    assert seen == []


def test_admin_video_camera_missing(monkeypatch):
    db(monkeypatch, handler=_code_handler)
    _video_agent(monkeypatch, httpx.Response(404, json={"detail": "Камера не настроена"}))
    r = client.get("/admin/boards/1/video", headers=BEARER)
    assert r.status_code == 404 and r.json()["detail"] == "На стенде нет камеры"


def test_admin_snapshot_polling_is_gone(monkeypatch):
    db(monkeypatch, handler=_code_handler)
    assert client.get("/admin/boards/1/camera.jpg", headers=BEARER).status_code == 404


def _edit_handler(sql, params):
    if sql.startswith("SELECT board_code FROM boards WHERE agent_address"):
        return ("board-2",) if params[0] == "10.0.0.2:9000" else None
    return _session_handler(sql, params)


def test_edit_chip_and_agent_url(monkeypatch):
    """Админ исправляет модель ПЛИС и адрес агента; ключ и сеанс не трогаются."""
    conn = db(monkeypatch, handler=_edit_handler)
    r = client.patch("/admin/boards/1", headers=BEARER,
                     json={"chip": " ep3c25f324c6 ", "board_url": "http://10.0.0.7:9000/"})
    assert r.status_code == 200
    assert conn.ran("UPDATE boards SET chip")[0][1] == ("EP3C25F324C6", 1)
    assert conn.ran("UPDATE boards SET agent_url")[0][1] == ("http://10.0.0.7:9000", "10.0.0.7:9000", 1)
    assert not conn.ran("UPDATE boards SET is_enabled") and reasons(conn) == []
    assert hosts_on_disk(conn.hosts_file) == {"board-1": "t"}


def test_edit_agent_url_taken(monkeypatch):
    conn = db(monkeypatch, handler=_edit_handler)
    r = client.patch("/admin/boards/1", headers=BEARER, json={"board_url": "http://10.0.0.2:9000"})
    assert r.status_code == 409 and "board-2" in r.json()["detail"]
    assert not conn.ran("UPDATE")


@pytest.mark.parametrize("body", [{}, {"chip": "Cyclone V"}, {"board_url": "10.0.0.7:9000"}, {"chip": ""}])
def test_edit_rejects_bad_values(monkeypatch, body):
    conn = db(monkeypatch, handler=_edit_handler)
    assert client.patch("/admin/boards/1", headers=BEARER, json=body).status_code == 422
    assert not conn.ran("UPDATE")
