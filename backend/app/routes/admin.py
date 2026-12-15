"""Админ-панель: платы (состояние, управление), журнал подключений, журнал входов, аккаунты.

Всё доступно только роли admin (require_admin). Аккаунты в панели только просматриваются:
создавать и менять их на сайте нельзя (python -m app.manage на сервере).
"""
import logging
import time
from datetime import datetime
from typing import Annotated, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from psycopg import errors
from pydantic import BaseModel, Field

from app.accounts import sync_boards
from app.deps import CurrentUser, require_admin
from app.routes.board_dialog import (
    ACTIVE_STATUSES, HOSTS_FILE, configured_hosts, db, delete_board_session, load_hosts,
)

router = APIRouter(prefix="/admin", tags=["admin"])
log = logging.getLogger(__name__)

AGENT_TIMEOUT = 5.0
MAX_DB_INT = 2_147_483_647
Pk = Annotated[int, Path(ge=1, le=MAX_DB_INT)]
PkFilter = Annotated[int | None, Query(ge=1, le=MAX_DB_INT)]
Search = Annotated[str | None, Query(max_length=100)]


def _person(user_id, login, full_name) -> dict | None:
    if user_id is None:
        return None
    return {"user_id": user_id, "login": login, "full_name": full_name}


def _like(q: str | None) -> str | None:
    q = q.strip() if q else ""
    if not q:
        return None
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


# ---------- Платы ----------

BOARDS_SQL = """
SELECT b.board_id, b.board_code, b.is_enabled, b.is_available, b.failed_checks, b.last_checked_at,
       s.board_session_id, s.created_at, s.ends_at, s.expires_at, s.last_activity_at,
       u.user_id, u.login, u.full_name,
       j.job_id, j.status_id, j.payload_json->>'filename', j.payload_json->>'created_at'
FROM boards b
LEFT JOIN board_sessions s ON s.board_id = b.board_id AND s.expires_at > now()
LEFT JOIN users u ON u.user_id = s.user_id
LEFT JOIN jobs j ON j.board_session_id = s.board_session_id AND j.status_id = ANY(%(active)s)
WHERE %(board_id)s::int IS NULL OR b.board_id = %(board_id)s
ORDER BY b.board_code
"""


def _boards(conn, board_id: int | None = None) -> list[dict]:
    hosts = configured_hosts()
    result = []
    rows = conn.execute(BOARDS_SQL, {"board_id": board_id, "active": list(ACTIVE_STATUSES)}).fetchall()
    for r in rows:
        host = hosts.get(r[1])
        session = None
        if r[6] is not None:
            session = {
                "board_session_id": r[6],
                "started_at": r[7],
                "ends_at": r[8],
                "expires_at": r[9],
                "last_activity_at": r[10],
                "user": _person(r[11], r[12], r[13]),
            }
        flash = None
        if r[14] is not None:
            flash = {"job_id": str(r[14]), "status": "queued" if r[15] == 0 else "processing",
                     "filename": r[16], "created_at": r[17]}
        result.append({
            "board_id": r[0],
            "board_code": r[1],
            "is_enabled": r[2],
            "is_available": r[3],
            "configured": host is not None,
            "agent_url": host["board_url"] if host else None,
            "failed_checks": r[4],
            "last_checked_at": r[5],
            "session": session,
            "flash": flash,
        })
    return result


def _board(conn, board_id: int) -> dict:
    found = _boards(conn, board_id)
    if not found:
        raise HTTPException(404, "Плата не найдена")
    return found[0]


def _agent(board: dict) -> tuple[str, dict]:
    host = configured_hosts().get(board["board_code"])
    if host is None:
        raise HTTPException(409, "Плата не описана в hosts.json")
    return host["board_url"].rstrip("/"), {"Authorization": f"Bearer {host['board_token']}"}


def _end_sessions(conn, reason: str, admin_id: int, board_id: int | None = None) -> int:
    """Завершить сеансы на плате (или на всех платах). Возвращает, сколько завершено."""
    sessions = conn.execute(
        "SELECT board_session_id FROM board_sessions WHERE %(board)s::int IS NULL OR board_id = %(board)s "
        "ORDER BY board_session_id FOR UPDATE",
        {"board": board_id},
    ).fetchall()
    for (session_id,) in sessions:
        delete_board_session(conn, session_id, reason, admin_id)
    return len(sessions)


@router.get("/boards")
def admin_boards(admin: CurrentUser = Depends(require_admin)) -> list[dict]:
    """Все платы, включая отключённые: связь, кто подключён и с какого времени, идёт ли прошивка."""
    with db() as conn:
        return _boards(conn)


class BoardUpdate(BaseModel):
    board_code: str | None = Field(None, min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    is_enabled: bool | None = None


@router.patch("/boards/{board_id}")
def update_board(board_id: Pk, data: BoardUpdate, admin: CurrentUser = Depends(require_admin)) -> dict:
    """Переименовать или включить/отключить плату. Отключение завершает текущий сеанс.

    Адрес и токен агента берутся из hosts.json по коду платы: после переименования
    запись в hosts.json тоже должна называться по-новому.
    """
    with db() as conn:
        try:
            row = conn.execute(
                "UPDATE boards SET board_code = COALESCE(%s, board_code), is_enabled = COALESCE(%s, is_enabled) "
                "WHERE board_id = %s RETURNING is_enabled",
                (data.board_code, data.is_enabled, board_id),
            ).fetchone()
        except errors.UniqueViolation:
            raise HTTPException(409, "Плата с таким кодом уже есть")
        if row is None:
            raise HTTPException(404, "Плата не найдена")
        if not row[0]:
            _end_sessions(conn, "board_disabled", admin.user_id, board_id)
        return _board(conn, board_id)


@router.delete("/boards/{board_id}", status_code=204)
def delete_board(board_id: Pk, admin: CurrentUser = Depends(require_admin)) -> None:
    """Удалить плату. Текущий сеанс завершается; журнал подключений сохраняется.

    Если плата описана в hosts.json, кнопка «Добавить из hosts.json» вернёт её снова.
    """
    with db() as conn:
        found = conn.execute("SELECT 1 FROM boards WHERE board_id = %s FOR UPDATE", (board_id,)).fetchone()
        if found is None:
            raise HTTPException(404, "Плата не найдена")
        _end_sessions(conn, "board_deleted", admin.user_id, board_id)
        conn.execute("DELETE FROM boards WHERE board_id = %s", (board_id,))


@router.post("/boards/disable-all")
def disable_all_boards(admin: CurrentUser = Depends(require_admin)) -> dict:
    """Отключить все платы разом; все текущие сеансы завершаются."""
    with db() as conn:
        disabled = conn.execute("UPDATE boards SET is_enabled = false WHERE is_enabled").rowcount
        ended = _end_sessions(conn, "board_disabled", admin.user_id)
    return {"disabled": disabled, "sessions_ended": ended}


@router.post("/boards/enable-all")
def enable_all_boards(admin: CurrentUser = Depends(require_admin)) -> dict:
    """Включить все платы."""
    with db() as conn:
        enabled = conn.execute("UPDATE boards SET is_enabled = true WHERE NOT is_enabled").rowcount
    return {"enabled": enabled}


@router.post("/boards/{board_id}/release")
def release_board(board_id: Pk, admin: CurrentUser = Depends(require_admin)) -> dict:
    """Освободить плату: завершить сеанс того, кто её занимает."""
    with db() as conn:
        if not _end_sessions(conn, "admin", admin.user_id, board_id):
            raise HTTPException(404, "Плату никто не занимает")
        return _board(conn, board_id)


@router.post("/boards/{board_id}/check")
def check_board(board_id: Pk, admin: CurrentUser = Depends(require_admin)) -> dict:
    """Проверить связь с компьютером стенда сейчас: кабель USB-Blaster, камера, задержка.

    Удачная проверка сразу возвращает плату в работу, не дожидаясь board-worker.
    """
    with db() as conn:
        board = _board(conn, board_id)
    url, headers = _agent(board)
    started = time.monotonic()
    try:
        with httpx.Client(timeout=AGENT_TIMEOUT) as client:
            resp = client.get(f"{url}/check", headers=headers)
    except httpx.TimeoutException:
        return {"ok": False, "error": "Компьютер стенда не ответил за 5 секунд"}
    except httpx.HTTPError:
        return {"ok": False, "error": "Компьютер стенда недоступен"}
    latency_ms = round((time.monotonic() - started) * 1000)
    if resp.status_code in (401, 403):
        return {"ok": False, "latency_ms": latency_ms, "error": "Агент отклонил токен из hosts.json"}
    try:
        data = resp.json()
    except ValueError:
        return {"ok": False, "latency_ms": latency_ms, "error": f"Непонятный ответ агента (HTTP {resp.status_code})"}
    ok = isinstance(data, dict) and data.get("ok") is True
    with db() as conn:
        conn.execute(
            "UPDATE boards SET last_checked_at = now(), "
            "failed_checks = CASE WHEN %s THEN 0 ELSE failed_checks END, "
            "is_available = is_available OR %s WHERE board_id = %s",
            (ok, ok, board_id),
        )
    return {
        "ok": ok,
        "latency_ms": latency_ms,
        "cables": data.get("cables", []) if isinstance(data, dict) else [],
        "camera": data.get("camera") if isinstance(data, dict) else None,
        "output": str(data.get("output", ""))[-2000:] if isinstance(data, dict) else "",
        "error": None if ok else "Программатор не видит кабель USB-Blaster",
    }


@router.post("/boards/{board_id}/abort")
def abort_board(board_id: Pk, admin: CurrentUser = Depends(require_admin)) -> dict:
    """Прервать идущую на плате прошивку."""
    with db() as conn:
        board = _board(conn, board_id)
    url, headers = _agent(board)
    try:
        with httpx.Client(timeout=AGENT_TIMEOUT) as client:
            resp = client.post(f"{url}/abort", headers=headers)
    except httpx.HTTPError:
        raise HTTPException(502, "Компьютер стенда недоступен")
    if resp.status_code == 409:
        raise HTTPException(409, "На плате сейчас ничего не прошивается")
    if resp.status_code >= 400:
        raise HTTPException(502, "Агент не смог прервать прошивку")
    return {"ok": True}


@router.get("/boards/{board_id}/camera.jpg")
def board_camera(board_id: Pk, admin: CurrentUser = Depends(require_admin)) -> Response:
    with db() as conn:
        board = _board(conn, board_id)
    url, headers = _agent(board)
    try:
        with httpx.Client(timeout=AGENT_TIMEOUT) as client:
            resp = client.get(f"{url}/snapshot", headers=headers)
    except httpx.HTTPError:
        raise HTTPException(503, "Камера недоступна")
    if resp.status_code != 200 or not resp.headers.get("content-type", "").startswith("image/"):
        raise HTTPException(503, "Камера недоступна")
    return Response(resp.content, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.post("/boards/sync")
def sync_boards_from_hosts(admin: CurrentUser = Depends(require_admin)) -> dict:
    """Добавить в БД платы, которые описаны в hosts.json, но ещё не заведены."""
    try:
        load_hosts()
    except FileNotFoundError:
        raise HTTPException(409, f"Нет файла {HOSTS_FILE.name}")
    with db() as conn:
        codes, added = sync_boards(conn)
    return {"configured": codes, "added": added}


# ---------- Журнал подключений ----------

SESSIONS_CTE = """
WITH counted AS (
    SELECT l.log_id, l.board_id, l.board_code, u.user_id, u.login, u.full_name, r.role_name,
           l.started_at, l.last_activity_at, l.ended_at, l.end_reason, eb.login AS ended_by,
           l.ended_at IS NULL AS active, l.flashes,
           GREATEST(0, EXTRACT(EPOCH FROM
               COALESCE(l.ended_at, LEAST(now(), bs.expires_at), l.last_activity_at) - l.started_at))::int AS seconds
    FROM board_session_log l
    JOIN users u ON u.user_id = l.user_id
    JOIN roles r ON r.role_id = u.role_id
    LEFT JOIN users eb ON eb.user_id = l.ended_by
    LEFT JOIN board_sessions bs ON bs.board_session_id = l.board_session_id
    WHERE (%(user_id)s::int IS NULL OR l.user_id = %(user_id)s)
      AND (%(board_id)s::int IS NULL OR l.board_id = %(board_id)s)
      AND (%(date_from)s::timestamptz IS NULL OR COALESCE(l.ended_at, now()) >= %(date_from)s)
      AND (%(date_to)s::timestamptz IS NULL OR l.started_at < %(date_to)s)
      AND (%(active)s::boolean IS NULL OR (l.ended_at IS NULL) = %(active)s)
      AND (%(q)s::text IS NULL OR u.login ILIKE %(q)s OR u.full_name ILIKE %(q)s OR l.board_code ILIKE %(q)s)
)
"""


def _session_filter(user_id, board_id, date_from, date_to, active, q) -> dict:
    return {"user_id": user_id, "board_id": board_id, "date_from": date_from, "date_to": date_to,
            "active": active, "q": _like(q)}


@router.get("/sessions")
def session_log(
    user_id: PkFilter = None,
    board_id: PkFilter = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    active: bool | None = None,
    q: Search = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0, le=MAX_DB_INT)] = 0,
    admin: CurrentUser = Depends(require_admin),
) -> dict:
    """Кто, к какой плате, во сколько подключился, сколько работал и чем закончилось.

    Период [date_from, date_to) отбирает сеансы, которые в него попадают хотя бы частью.
    """
    params = _session_filter(user_id, board_id, date_from, date_to, active, q) | {"limit": limit, "offset": offset}
    with db() as conn:
        rows = conn.execute(
            SESSIONS_CTE + """
            SELECT log_id, board_id, board_code, user_id, login, full_name, role_name,
                   started_at, last_activity_at, ended_at, end_reason, ended_by,
                   active, seconds, flashes, count(*) OVER () AS total
            FROM counted ORDER BY started_at DESC, log_id DESC LIMIT %(limit)s OFFSET %(offset)s
            """,
            params,
        ).fetchall()
    items = [
        {
            "log_id": r[0], "board_id": r[1], "board_code": r[2],
            "user": _person(r[3], r[4], r[5]) | {"role": r[6]},
            "started_at": r[7], "last_activity_at": r[8], "ended_at": r[9], "end_reason": r[10],
            "ended_by": r[11], "active": r[12], "seconds": r[13], "flashes": r[14],
        }
        for r in rows
    ]
    return {"items": items, "total": rows[0][15] if rows else 0}


@router.get("/sessions/stats")
def session_stats(
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    board_id: PkFilter = None,
    q: Search = None,
    admin: CurrentUser = Depends(require_admin),
) -> list[dict]:
    """Итоги за период по людям: сколько подключений, сколько времени за платами, сколько прошивок."""
    params = _session_filter(None, board_id, date_from, date_to, None, q)
    with db() as conn:
        rows = conn.execute(
            SESSIONS_CTE + """
            SELECT user_id, login, full_name, role_name, count(*)::int, sum(seconds)::int,
                   sum(flashes)::int, max(started_at), bool_or(active)
            FROM counted GROUP BY user_id, login, full_name, role_name
            ORDER BY sum(seconds) DESC, login
            """,
            params,
        ).fetchall()
    return [
        {
            "user": _person(r[0], r[1], r[2]) | {"role": r[3]},
            "sessions": r[4], "seconds": r[5], "flashes": r[6], "last_started_at": r[7], "active": r[8],
        }
        for r in rows
    ]


# ---------- Журнал входов ----------

@router.get("/logins")
def login_log(
    user_id: PkFilter = None,
    event: Literal["login", "failed", "logout"] | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    q: Search = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0, le=MAX_DB_INT)] = 0,
    admin: CurrentUser = Depends(require_admin),
) -> dict:
    """Кто и когда входил на сайт и выходил; неудачные попытки входа (event = failed)."""
    params = {"user_id": user_id, "event": event, "date_from": date_from, "date_to": date_to,
              "q": _like(q), "limit": limit, "offset": offset}
    with db() as conn:
        rows = conn.execute(
            """
            SELECT l.log_id, l.created_at, l.event, l.login, host(l.ip), l.user_agent,
                   u.user_id, u.login, u.full_name, count(*) OVER () AS total
            FROM login_log l LEFT JOIN users u ON u.user_id = l.user_id
            WHERE (%(user_id)s::int IS NULL OR l.user_id = %(user_id)s)
              AND (%(event)s::text IS NULL OR l.event = %(event)s)
              AND (%(date_from)s::timestamptz IS NULL OR l.created_at >= %(date_from)s)
              AND (%(date_to)s::timestamptz IS NULL OR l.created_at < %(date_to)s)
              AND (%(q)s::text IS NULL OR l.login ILIKE %(q)s OR u.full_name ILIKE %(q)s
                   OR host(l.ip) ILIKE %(q)s)
            ORDER BY l.created_at DESC, l.log_id DESC LIMIT %(limit)s OFFSET %(offset)s
            """,
            params,
        ).fetchall()
    items = [
        {
            "log_id": r[0], "created_at": r[1], "event": r[2], "login": r[3], "ip": r[4],
            "user_agent": r[5], "user": _person(r[6], r[7], r[8]),
        }
        for r in rows
    ]
    return {"items": items, "total": rows[0][9] if rows else 0}


# ---------- Аккаунты (только просмотр) ----------

USERS_SQL = """
SELECT u.user_id, u.login, r.role_name, u.full_name, u.is_active, u.created_at, u.last_login_at,
       EXISTS (SELECT 1 FROM user_sessions t WHERE t.user_id = u.user_id AND t.expires_at > now()) AS signed_in,
       b.board_code
FROM users u
JOIN roles r ON r.role_id = u.role_id
LEFT JOIN board_sessions s ON s.user_id = u.user_id AND s.expires_at > now()
LEFT JOIN boards b ON b.board_id = s.board_id
ORDER BY u.role_id DESC, u.full_name, u.login
"""


@router.get("/users")
def admin_users(admin: CurrentUser = Depends(require_admin)) -> list[dict]:
    """Учётные записи — только для просмотра: создавать и менять их на сайте нельзя."""
    keys = ("user_id", "login", "role", "full_name", "is_active", "created_at",
            "last_login_at", "signed_in", "board_code")
    with db() as conn:
        return [dict(zip(keys, r)) for r in conn.execute(USERS_SQL).fetchall()]
