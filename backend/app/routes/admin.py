"""Администратор: платы (состояние, управление), журнал подключений.

Входы на сайт пишутся в login_log (см. routes/auth.py), но на сайте не показываются.

Всё доступно только роли admin (require_admin). Учётных записей на сайте нет ни в каком виде:
их создают и меняют командой python -m app.manage на сервере.
"""
import logging
import time
from datetime import datetime
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Path, Query
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator

from app import hosts as hosts_file
from app.chips import DEFAULT_CHIP, board_chip, family, normalize_chip
from app.deps import CurrentUser, require_admin
from app.emails import search_login
from app.pairing import PairError, normalize_code, pair_agent
from app.routes.board_dialog import (
    ACTIVE_STATUSES,
    HOSTS_FILE,
    READ_ERRORS,
    agent_address,
    all_hosts,
    configured_hosts,
    db,
    delete_board_session,
    ensure_boards,
    host_errors,
    relay_video,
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
    q = search_login(q.strip()) if q else ""
    if not q:
        return None
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


# ---------- Платы ----------

BOARDS_SQL = """
SELECT b.board_id, b.board_code, b.is_available, b.failed_checks, b.last_checked_at,
       s.board_session_id, s.created_at, s.ends_at, s.expires_at, s.last_activity_at,
       u.user_id, u.login, u.full_name,
       j.job_id, j.status_id, j.payload_json->>'filename', j.payload_json->>'created_at'
FROM boards b
LEFT JOIN board_sessions s ON s.board_id = b.board_id AND s.expires_at > now()
LEFT JOIN users u ON u.user_id = s.user_id
LEFT JOIN jobs j ON j.board_session_id = s.board_session_id AND j.status_id = ANY(%(active)s)
WHERE b.board_code = ANY(%(codes)s) AND (%(board_id)s::int IS NULL OR b.board_id = %(board_id)s)
ORDER BY b.board_code
"""


def _boards(conn, board_id: int | None = None) -> list[dict]:
    """Платы из hosts.json (и с ошибками — их видно администратору) с состоянием из базы."""
    listed = all_hosts()
    hosts = configured_hosts()
    errors = host_errors()
    ensure_boards(conn, listed)
    params = {"board_id": board_id, "codes": list(listed), "active": list(ACTIVE_STATUSES)}
    result = []
    for r in conn.execute(BOARDS_SQL, params).fetchall():
        host = hosts.get(r[1])
        entry = listed.get(r[1])
        session = None
        if r[5] is not None:
            session = {
                "board_session_id": r[5],
                "started_at": r[6],
                "ends_at": r[7],
                "expires_at": r[8],
                "last_activity_at": r[9],
                "user": _person(r[10], r[11], r[12]),
            }
        flash = None
        if r[13] is not None:
            flash = {"job_id": str(r[13]), "status": "queued" if r[14] == 0 else "processing",
                     "filename": r[15], "created_at": r[16]}
        result.append({
            "board_id": r[0],
            "board_code": r[1],
            "is_enabled": bool(entry and entry["is_enabled"]),
            "is_available": r[2],
            "configured": host is not None,
            # повторяющийся код или адрес агента в hosts.json — плата не используется
            "config_error": errors.get(r[1]),
            "agent_url": entry["board_url"] if entry else None,
            "chip": board_chip(entry),
            "family": family(board_chip(entry)),
            "failed_checks": r[3],
            "last_checked_at": r[4],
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


def _code_of(conn, board_id: int) -> str:
    row = conn.execute("SELECT board_code FROM boards WHERE board_id = %s", (board_id,)).fetchone()
    if row is None or row[0] not in all_hosts():
        raise HTTPException(404, "Плата не найдена")
    return row[0]


def _write_hosts(change) -> None:
    try:
        with hosts_file.editing() as data:
            change(data)
    except HTTPException:
        raise
    except READ_ERRORS:
        log.exception("Не удалось изменить %s", HOSTS_FILE)
        raise HTTPException(503, f"Не удалось изменить {HOSTS_FILE.name}")


class BoardUpdate(BaseModel):
    is_enabled: bool


@router.patch("/boards/{board_id}")
def update_board(board_id: Pk, data: BoardUpdate, admin: CurrentUser = Depends(require_admin)) -> dict:
    """Включить или отключить плату — в hosts.json. Отключение завершает текущий сеанс."""
    with db() as conn:
        code = _code_of(conn, board_id)

        def change(hosts: dict) -> None:
            hosts[code]["enabled"] = data.is_enabled

        _write_hosts(change)
        if not data.is_enabled:
            _end_sessions(conn, "board_disabled", admin.user_id, board_id)
        return _board(conn, board_id)


@router.delete("/boards/{board_id}", status_code=204)
def delete_board(board_id: Pk, admin: CurrentUser = Depends(require_admin)) -> None:
    """Удалить плату из hosts.json. Текущий сеанс завершается; журнал подключений сохраняется."""
    with db() as conn:
        code = _code_of(conn, board_id)
        _write_hosts(lambda hosts: hosts.pop(code, None))
        _end_sessions(conn, "board_deleted", admin.user_id, board_id)
        conn.execute("DELETE FROM boards WHERE board_id = %s", (board_id,))


@router.post("/boards/disable-all")
def disable_all_boards(admin: CurrentUser = Depends(require_admin)) -> dict:
    """Отключить все платы разом (в hosts.json); все текущие сеансы завершаются."""
    changed: list[str] = []

    def change(hosts: dict) -> None:
        for code, entry in hosts.items():
            if entry["enabled"]:
                entry["enabled"] = False
                changed.append(code)

    _write_hosts(change)
    with db() as conn:
        ended = _end_sessions(conn, "board_disabled", admin.user_id)
    return {"disabled": len(changed), "sessions_ended": ended}


@router.post("/boards/enable-all")
def enable_all_boards(admin: CurrentUser = Depends(require_admin)) -> dict:
    """Включить все платы (в hosts.json)."""
    changed: list[str] = []

    def change(hosts: dict) -> None:
        for code, entry in hosts.items():
            if not entry["enabled"]:
                entry["enabled"] = True
                changed.append(code)

    _write_hosts(change)
    return {"enabled": len(changed)}


class BoardCreate(BaseModel):
    board_code: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    board_url: str = Field(min_length=8, max_length=200)
    pair_code: str = Field(min_length=6, max_length=16)
    #: маркировка ПЛИС; пусто — чип по умолчанию (BOARD_DEFAULT_CHIP)
    chip: str | None = Field(default=None, max_length=32)

    @field_validator("chip")
    @classmethod
    def _chip(cls, chip: str | None) -> str | None:
        return normalize_chip(chip) if chip and chip.strip() else None

    @field_validator("pair_code")
    @classmethod
    def _pair_code(cls, code: str) -> str:
        return normalize_code(code)

    @field_validator("board_url")
    @classmethod
    def _http(cls, url: str) -> str:
        url = url.strip().rstrip("/")
        if not url.startswith(("http://", "https://")) or not hosts_file.agent_address(url).split(":")[0]:
            raise ValueError("Адрес агента — вида http://10.0.0.11:9000")
        return url


@router.post("/boards", status_code=201)
def add_board(data: BoardCreate, admin: CurrentUser = Depends(require_admin)) -> dict:
    """Добавить плату: привязать агента по коду с экрана стенда и записать в hosts.json.

    Сервер создаёт ключ и передаёт его агенту; в файл плата попадает, только если агент
    ключ принял. Файл заблокирован на время привязки — две записи не разойдутся.
    """
    address = agent_address(data.board_url)

    def change(hosts: dict) -> None:
        if data.board_code in hosts:
            raise HTTPException(409, f"Плата {data.board_code} уже есть.")
        same = sorted(code for code, entry in hosts.items() if agent_address(entry["url"]) == address)
        if same:
            raise HTTPException(409, f"Этот адрес агента уже у {', '.join(same)}.")
        try:
            token = pair_agent(data.board_url, data.pair_code)
        except PairError as e:
            raise HTTPException(e.status, e.message) from None
        hosts[data.board_code] = {"url": data.board_url, "token": token, "enabled": True, "chip": data.chip or DEFAULT_CHIP}

    _write_hosts(change)
    log.info("Администратор %s добавил плату %s (%s)", admin.user_id, data.board_code, data.board_url)
    with db() as conn:
        ensure_boards(conn, [data.board_code])
        board_id = conn.execute("SELECT board_id FROM boards WHERE board_code = %s", (data.board_code,)).fetchone()[0]
        return _board(conn, board_id)


@router.post("/boards/{board_id}/release")
def release_board(board_id: Pk, admin: CurrentUser = Depends(require_admin)) -> dict:
    """Освободить плату: завершить сеанс того, кто её занимает."""
    with db() as conn:
        if not _end_sessions(conn, "admin", admin.user_id, board_id):
            raise HTTPException(404, "Плата не занята.")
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
        raise HTTPException(409, "Прошивка на плате не выполняется.")
    if resp.status_code >= 400:
        raise HTTPException(502, "Агент не смог прервать прошивку")
    return {"ok": True}


@router.get("/boards/{board_id}/video")
async def board_video(board_id: Pk,
                      fps: float = Query(30, gt=0, le=30),
                      width: int | None = Query(None, ge=160, le=3840),
                      quality: int | None = Query(None, ge=20, le=95),
                      admin: CurrentUser = Depends(require_admin)) -> StreamingResponse:
    """Видео с камеры стенда для администратора — тот же MJPEG-поток, что у студента
    (/board/video), но без сеанса: идёт, пока панель стенда открыта."""
    url, token = await run_in_threadpool(_agent_of, board_id)
    return await relay_video(url, token, {"fps": fps, "width": width, "quality": quality})


def _agent_of(board_id: int) -> tuple[str, str]:
    """Адрес и ключ агента платы (из hosts.json)."""
    with db() as conn:
        code = _code_of(conn, board_id)
    host = configured_hosts().get(code)
    if host is None:
        raise HTTPException(409, "Плата не описана в hosts.json")
    return host["board_url"], host["board_token"]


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
