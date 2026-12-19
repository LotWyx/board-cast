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
import psycopg
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app import hosts as hosts_file
from app.chips import DEFAULT_CHIP, family, normalize_chip
from app.deps import CurrentUser, require_admin
from app.emails import search_login
from app.pairing import PairError, normalize_code
from app.pairing import add_board as pair_and_add
from app.routes.board_dialog import (
    ACTIVE_STATUSES,
    HOSTS_FILE,
    READ_ERRORS,
    agent_tokens,
    db,
    delete_board_session,
    relay_video,
)

router = APIRouter(prefix="/admin", tags=["admin"])
log = logging.getLogger(__name__)

AGENT_TIMEOUT = 5.0
# проверка дольше остальных запросов: агент запускает quartus_pgm дважды (кабели и опрос ПЛИС)
CHECK_TIMEOUT = 15.0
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
       b.agent_url, b.is_enabled, b.chip,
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
    """Все платы из базы с состоянием: связь, сеанс, прошивка; ошибка настройки — если
    плату нельзя использовать (например, нет ключа агента в hosts.json)."""
    keys = agent_tokens()
    params = {"board_id": board_id, "active": list(ACTIVE_STATUSES)}
    result = []
    for r in conn.execute(BOARDS_SQL, params).fetchall():
        (bid, code, available, failed_checks, checked_at, url, enabled, chip,
         session_id, started, ends, expires, activity, user_id, login, full_name,
         job_id, job_status, filename, job_created) = r
        error = hosts_file.board_error(code, url, chip, keys)
        session = None
        if session_id is not None:
            session = {
                "board_session_id": session_id,
                "started_at": started,
                "ends_at": ends,
                "expires_at": expires,
                "last_activity_at": activity,
                "user": _person(user_id, login, full_name),
            }
        flash = None
        if job_id is not None:
            flash = {"job_id": str(job_id), "status": "queued" if job_status == 0 else "processing",
                     "filename": filename, "created_at": job_created}
        chip = chip or DEFAULT_CHIP
        result.append({
            "board_id": bid,
            "board_code": code,
            "is_enabled": enabled,
            "is_available": available,
            "configured": error is None,
            # почему плату нельзя использовать (агент не привязан и т. п.)
            "config_error": error,
            "agent_url": url,
            "chip": chip,
            "family": family(chip),
            "failed_checks": failed_checks,
            "last_checked_at": checked_at,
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
    url, token = _agent_url_token(board)
    return url, {"Authorization": f"Bearer {token}"}


def _agent_url_token(board: dict) -> tuple[str, str]:
    """Адрес и ключ агента платы; 409 — плату нельзя использовать (нет ключа и т. п.)."""
    if board["config_error"]:
        raise HTTPException(409, board["config_error"])
    return board["agent_url"].rstrip("/"), agent_tokens()[board["board_code"]]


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
    row = conn.execute("SELECT board_code FROM boards WHERE board_id = %s FOR UPDATE", (board_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Плата не найдена")
    return row[0]


def _agent_url(url: str) -> str:
    url = url.strip().rstrip("/")
    if not url.startswith(("http://", "https://")) or not hosts_file.agent_address(url).split(":")[0]:
        raise ValueError("Адрес агента — вида http://10.0.0.11:9000")
    return url


class BoardUpdate(BaseModel):
    """Что поменять у платы; не переданное остаётся как было. Код платы не меняется:
    он связывает плату в базе с её ключом в hosts.json."""
    model_config = ConfigDict(extra="forbid")

    is_enabled: bool | None = None
    #: маркировка ПЛИС, например EP3C25F324C6 — по ней выбирается программатор
    chip: str | None = Field(default=None, min_length=1, max_length=32)
    #: новый адрес того же агента (например, у компьютера стенда сменился IP); ключ остаётся прежним
    board_url: str | None = Field(default=None, min_length=8, max_length=200)

    @field_validator("chip")
    @classmethod
    def _chip(cls, chip: str | None) -> str | None:
        return None if chip is None else normalize_chip(chip)

    @field_validator("board_url")
    @classmethod
    def _http(cls, url: str | None) -> str | None:
        return None if url is None else _agent_url(url)

    @model_validator(mode="after")
    def _something(self):
        if self.is_enabled is None and self.chip is None and self.board_url is None:
            raise ValueError("Нечего менять")
        return self


@router.patch("/boards/{board_id}")
def update_board(board_id: Pk, data: BoardUpdate, admin: CurrentUser = Depends(require_admin)) -> dict:
    """Включить или отключить плату, поменять модель ПЛИС или адрес агента.
    Отключение завершает текущий сеанс."""
    with db() as conn:
        code = _code_of(conn, board_id)
        if data.chip is not None:
            conn.execute("UPDATE boards SET chip = %s WHERE board_id = %s", (data.chip, board_id))
        if data.board_url is not None:
            address = hosts_file.agent_address(data.board_url)
            same = conn.execute(
                "SELECT board_code FROM boards WHERE agent_address = %s AND board_id <> %s", (address, board_id),
            ).fetchone()
            if same:
                raise HTTPException(409, f"Этот адрес агента уже у {same[0]}.")
            try:
                conn.execute(
                    "UPDATE boards SET agent_url = %s, agent_address = %s WHERE board_id = %s",
                    (data.board_url, address, board_id),
                )
            except psycopg.errors.UniqueViolation:
                raise HTTPException(409, "Этот адрес агента уже у другой платы.") from None
        if data.is_enabled is not None:
            conn.execute("UPDATE boards SET is_enabled = %s WHERE board_id = %s", (data.is_enabled, board_id))
            if not data.is_enabled:
                _end_sessions(conn, "board_disabled", admin.user_id, board_id)
        if data.chip is not None or data.board_url is not None:
            log.info("Администратор %s изменил плату %s: %s", admin.user_id, code,
                     data.model_dump(exclude_none=True, exclude={"is_enabled"}))
        return _board(conn, board_id)


@router.delete("/boards/{board_id}", status_code=204)
def delete_board(board_id: Pk, admin: CurrentUser = Depends(require_admin)) -> None:
    """Удалить плату и её ключ. Текущий сеанс завершается; журнал подключений сохраняется."""
    with db() as conn:
        code = _code_of(conn, board_id)
        _end_sessions(conn, "board_deleted", admin.user_id, board_id)
        conn.execute("DELETE FROM boards WHERE board_id = %s", (board_id,))
    # ключ — после удаления из базы: не удалится — останется лишний ключ, он не используется
    try:
        hosts_file.drop_token(code)
    except READ_ERRORS:
        log.exception("Плата %s удалена, но ключ из %s не удалён", code, HOSTS_FILE)


@router.post("/boards/disable-all")
def disable_all_boards(admin: CurrentUser = Depends(require_admin)) -> dict:
    """Отключить все платы разом; все текущие сеансы завершаются."""
    with db() as conn:
        changed = conn.execute("UPDATE boards SET is_enabled = false WHERE is_enabled").rowcount
        ended = _end_sessions(conn, "board_disabled", admin.user_id)
    return {"disabled": changed, "sessions_ended": ended}


@router.post("/boards/enable-all")
def enable_all_boards(admin: CurrentUser = Depends(require_admin)) -> dict:
    """Включить все платы."""
    with db() as conn:
        changed = conn.execute("UPDATE boards SET is_enabled = true WHERE NOT is_enabled").rowcount
    return {"enabled": changed}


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
        return _agent_url(url)


@router.post("/boards", status_code=201)
def add_board(data: BoardCreate, admin: CurrentUser = Depends(require_admin)) -> dict:
    """Добавить плату: привязать агента по коду с экрана стенда. Плата — в базу, ключ,
    который создал сервер, — в hosts.json; плата появляется, только если агент ключ принял."""
    with db() as conn:
        try:
            board_id = pair_and_add(conn, data.board_code, data.board_url, data.pair_code, data.chip or DEFAULT_CHIP)
        except PairError as e:
            raise HTTPException(e.status, e.message) from None
        except READ_ERRORS:
            log.exception("Не удалось записать ключ в %s", HOSTS_FILE)
            raise HTTPException(503, f"Не удалось записать ключ в {HOSTS_FILE.name}") from None
        log.info("Администратор %s добавил плату %s (%s)", admin.user_id, data.board_code, data.board_url)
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
    """Проверить связь с компьютером стенда сейчас: кабель USB-Blaster, отвечает ли ПЛИС, камера, задержка.

    Удачная проверка сразу возвращает плату в работу, не дожидаясь board-worker.
    """
    with db() as conn:
        board = _board(conn, board_id)
    url, headers = _agent(board)
    started = time.monotonic()
    try:
        with httpx.Client(timeout=CHECK_TIMEOUT) as client:
            resp = client.get(f"{url}/check", headers=headers)
    except httpx.TimeoutException:
        return {"ok": False, "error": f"Компьютер стенда не ответил за {CHECK_TIMEOUT:.0f} секунд"}
    except httpx.HTTPError:
        return {"ok": False, "error": "Компьютер стенда недоступен"}
    latency_ms = round((time.monotonic() - started) * 1000)
    if resp.status_code in (401, 403):
        return {"ok": False, "latency_ms": latency_ms, "error": "Агент отклонил ключ из hosts.json"}
    try:
        data = resp.json()
    except ValueError:
        return {"ok": False, "latency_ms": latency_ms, "error": f"Непонятный ответ агента (HTTP {resp.status_code})"}
    if not isinstance(data, dict):
        data = {}
    ok = data.get("ok") is True
    output = str(data.get("output", ""))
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
        "cables": data.get("cables", []),
        # ПЛИС, ответившие на опрос цепочки JTAG; None — агент не опрашивал (старая версия, идёт прошивка)
        "devices": data.get("devices"),
        "camera": data.get("camera"),
        "output": output[-2000:],
        # агент кладёт причину первым абзацем вывода
        "error": None if ok else (output.split("\n\n")[0].strip() or "Программатор не видит кабель USB-Blaster"),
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
    """Адрес и ключ агента платы."""
    with db() as conn:
        row = conn.execute("SELECT board_code, agent_url, chip FROM boards WHERE board_id = %s", (board_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Плата не найдена")
    code, url, chip = row
    keys = agent_tokens()
    error = hosts_file.board_error(code, url, chip, keys)
    if error:
        raise HTTPException(409, error)
    return url.rstrip("/"), keys[code]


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
