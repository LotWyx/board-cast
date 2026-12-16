"""Работа с платами: список, сеанс подключения, прошивка, камера, прерывание.

Сеанс подключения (board_sessions):
  - ends_at = подключение + BOARD_SESSION_MINUTES (90): дольше плату держать нельзя;
  - last_activity_at — последняя прошивка или подтверждение «я здесь»;
  - expires_at = min(ends_at, last_activity_at + BOARD_IDLE_MINUTES + BOARD_IDLE_GRACE_MINUTES)
    — фактический конец сеанса.
  Через BOARD_IDLE_MINUTES (30) без прошивок сайт показывает окно «Вы были долго неактивны…».
  Если за BOARD_IDLE_GRACE_MINUTES (5) не подтвердить, сеанс истекает (в журнале — idle).

Повторное подключение: после завершения сеанса по действию или бездействию пользователя
(released, switched, expired, idle) снова занять ту же плату он может только через
BOARD_RECONNECT_COOLDOWN_MINUTES (20). Другие платы доступны сразу. Если сеанс оборвался
не по его вине (связь, администратор), ограничения нет. На администраторов не действует.

Одна плата — один человек, один человек — одна плата (ограничения board_sessions_unique
и board_sessions_unique_user из 0001). Повторное подключение к своей же плате (например,
с другого устройства) отклоняется. Подключение к другой плате завершает текущий сеанс
(в журнале — switched) и начинает новый.

Камера стенда снимает, только пока к плате кто-то подключён: при подключении агенту
уходит /camera/start, при любом завершении сеанса — /camera/stop (после commit).
check_boards сверяет это с агентом и исправляет расхождения. Видео — MJPEG-поток
/board/video с агента через сервер.

Порядок в POST /board/jobs важен: сначала проверки (get_target), потом приём файла.
Файл намеренно не объявлен как параметр File(...): иначе FastAPI разбирает всё тело
запроса (и пишет его на диск) ДО выполнения Depends.
"""

import asyncio
import json
import logging
import os
import queue
import threading
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Annotated

import httpx
import psycopg
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from fastapi import Path as PathParam
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.datastructures import UploadFile

from app.celery_app import celery_app
from app.chips import board_chip, family, sof_mismatch
from app.db import connect
from app.deps import CurrentUser, get_current_user
from app.hosts import (  # noqa: F401
    HOSTS_FILE,
    READ_ERRORS,
    agent_address,
    host_conflicts,
    host_errors,
    load_hosts,
)
from app.hosts import read as read_hosts
from app.storage import delete_firmware, save_firmware

router = APIRouter(prefix="/board", tags=["board"])
log = logging.getLogger(__name__)

SESSION_MINUTES = int(os.environ.get("BOARD_SESSION_MINUTES", "90"))
IDLE_MINUTES = int(os.environ.get("BOARD_IDLE_MINUTES", "30"))
IDLE_GRACE_MINUTES = int(os.environ.get("BOARD_IDLE_GRACE_MINUTES", "5"))
RECONNECT_COOLDOWN_MINUTES = int(os.environ.get("BOARD_RECONNECT_COOLDOWN_MINUTES", "20"))
BOARD_HEALTH_FAILURE_LIMIT = int(os.environ.get("BOARD_HEALTH_FAILURE_LIMIT", "3"))
BOARD_HEALTH_TIMEOUT = 5.0
ABORT_TIMEOUT = float(os.environ.get("ABORT_TIMEOUT", "10"))   # abort должен отвечать быстро
CAMERA_TIMEOUT = 10.0                 # /snapshot ждёт первый кадр, если камера только включилась
CAMERA_COMMAND_TIMEOUT = 3.0
VIDEO_SESSION_CHECK_SECONDS = 5.0     # как часто поток видео перепроверяет, что сеанс жив
MAX_FILE_SIZE = 50 * 1024 * 1024
MULTIPART_OVERHEAD = 64 * 1024
MAX_DB_INT = 2_147_483_647

# statuses из миграции 0001
QUEUED, PROCESSING, DONE, FAILED = 0, 1, 2, 3
ACTIVE_STATUSES = (QUEUED, PROCESSING)

END_REASONS = ("released", "switched", "expired", "idle", "board_offline", "board_disabled",
               "board_deleted", "admin")
# После каких завершений нельзя сразу занять ту же плату снова (см. RECONNECT_COOLDOWN_MINUTES)
COOLDOWN_REASONS = ("released", "switched", "expired", "idle")

# Что сказать пользователю, чей сеанс завершился не по его кнопке
END_MESSAGES = {
    "released": "Вы отключились от платы",
    "switched": "Вы подключились к другой плате",
    "expired": f"Время сеанса ({SESSION_MINUTES} минут) истекло",
    "idle": "Сеанс завершён из-за неактивности",
    "board_offline": "Плата потеряла связь с сервером",
    "board_disabled": "Администратор отключил плату",
    "board_deleted": "Администратор удалил плату",
    "admin": "Администратор освободил плату",
}

BoardCode = Annotated[str, PathParam(min_length=1, max_length=64)]
SessionIdHeader = Annotated[int | None, Header(alias="B-Session-Id", ge=1, le=MAX_DB_INT)]


# Команды камере, накопленные в транзакции db(): уходят агентам только после commit
_camera_pending: ContextVar[list | None] = ContextVar("camera_pending", default=None)


@contextmanager
def db():
    pending: list[tuple[str, str]] = []
    token = _camera_pending.set(pending)
    try:
        with connect() as conn:
            yield conn
    except psycopg.Error:
        log.exception("Ошибка БД")
        raise HTTPException(503, "База данных недоступна")
    finally:
        _camera_pending.reset(token)
    send_camera_commands(pending)


# ---------- Включение и выключение камеры ----------

_camera_queue: queue.Queue = queue.Queue()
_camera_sender: threading.Thread | None = None
_camera_sender_lock = threading.Lock()


def camera_command(board_code: str, action: str) -> None:
    """Включить (start) или выключить (stop) камеру стенда. Внутри db() — после commit."""
    assert action in ("start", "stop"), action
    pending = _camera_pending.get()
    if pending is not None:
        pending.append((board_code, action))
    else:
        send_camera_commands([(board_code, action)])


def send_camera_commands(commands: list[tuple[str, str]]) -> None:
    """В фоне и по порядку: ответа агента запрос пользователя не ждёт, а «stop» старого
    сеанса не обгонит «start» нового на той же плате."""
    global _camera_sender
    if not commands:
        return
    for command in commands:
        _camera_queue.put(command)
    with _camera_sender_lock:
        if _camera_sender is None or not _camera_sender.is_alive():
            _camera_sender = threading.Thread(target=_send_camera_loop, daemon=True)
            _camera_sender.start()


def _send_camera_loop() -> None:
    with httpx.Client(timeout=httpx.Timeout(CAMERA_COMMAND_TIMEOUT)) as client:
        while True:
            board_code, action = _camera_queue.get()
            try:
                host = load_hosts().get(board_code)
            except (OSError, ValueError, KeyError, TypeError):
                host = None
            if host is None:
                continue
            try:
                client.post(f"{host['board_url'].rstrip('/')}/camera/{action}",
                            headers={"Authorization": f"Bearer {host['board_token']}"}).raise_for_status()
            except httpx.HTTPError as e:
                # не страшно: check_boards сверит состояние камеры при следующем опросе
                log.warning("Камера %s: /camera/%s не прошёл: %s", board_code, action, e)


# ---------- hosts.json (app/hosts.py) ----------

def configured_hosts() -> dict[str, dict]:
    """Платы из hosts.json, которые можно использовать; 503, если файл испорчен."""
    try:
        return load_hosts()
    except FileNotFoundError:
        return {}
    except READ_ERRORS:
        log.exception("Ошибка чтения %s", HOSTS_FILE)
        raise HTTPException(503, "Конфигурация плат недоступна")


def all_hosts() -> dict[str, dict]:
    """Все платы из hosts.json, и с ошибками (их видно администратору); 503, если файл испорчен."""
    try:
        return read_hosts().boards
    except FileNotFoundError:
        return {}
    except READ_ERRORS:
        log.exception("Ошибка чтения %s", HOSTS_FILE)
        raise HTTPException(503, "Конфигурация плат недоступна")


def ensure_boards(conn, codes) -> None:
    """Строки boards для плат из hosts.json: в базе от платы хранится только код.

    Вставляются только недостающие: INSERT … ON CONFLICT DO NOTHING тратит номер из
    последовательности board_id даже без вставки, а вызывается при каждом списке плат —
    новый стенд получал бы номер вроде 788 (номер стенда на сайте — board_id)."""
    codes = list(codes)
    if codes:
        conn.execute(
            "INSERT INTO boards (board_code) SELECT c FROM unnest(%s::text[]) AS c "
            "WHERE NOT EXISTS (SELECT 1 FROM boards b WHERE b.board_code = c) "
            "ON CONFLICT (board_code) DO NOTHING",
            (codes,),
        )


# ---------- Сеанс подключения ----------

def delete_board_session(conn, session_id: int, reason: str | None = None, actor_id: int | None = None) -> None:
    """Удаляет сеанс в транзакции вызывающей стороны; jobs сеанса удаляются каскадом.

    Журнал подключений (board_session_log) закрывает триггер. Без reason причина
    определяется по срокам: «вышел сам», «закончилось время» или «неактивность».
    """
    if reason is not None:
        assert reason in END_REASONS, reason
        conn.execute(
            "SELECT set_config('boardcast.end_reason', %s, true), set_config('boardcast.actor', %s, true)",
            (reason, "" if actor_id is None else str(actor_id)),
        )
    row = conn.execute(
        "DELETE FROM board_sessions WHERE board_session_id = %s "
        "RETURNING (SELECT board_code FROM boards b WHERE b.board_id = board_sessions.board_id)",
        (session_id,),
    ).fetchone()
    if row is not None and row[0]:
        camera_command(row[0], "stop")
    if reason is not None:
        conn.execute(
            "SELECT set_config('boardcast.end_reason', '', true), set_config('boardcast.actor', '', true)"
        )


# Продление после действия пользователя: не дольше ends_at
TOUCH_SQL = (
    "last_activity_at = now(), "
    "expires_at = LEAST(ends_at, now() + make_interval(mins => %(idle_total)s::int))"
)
TIMING_COLUMNS = (
    "s.ends_at, s.expires_at, s.last_activity_at + make_interval(mins => %(idle)s::int), "
    "EXTRACT(EPOCH FROM s.ends_at - now())::int, EXTRACT(EPOCH FROM s.expires_at - now())::int, "
    "EXTRACT(EPOCH FROM s.last_activity_at + make_interval(mins => %(idle)s::int) - now())::int"
)


def _timing_params(**extra) -> dict:
    return {"idle": IDLE_MINUTES, "idle_total": IDLE_MINUTES + IDLE_GRACE_MINUTES, **extra}


def _timing(row) -> dict:
    """Сроки сеанса из 6 колонок TIMING_COLUMNS.

    idle_warning_at — когда показать окно «Вы были долго неактивны…». None, если сеанс
    раньше закончится по общему лимиту времени.
    """
    ends_at, expires_at, warning_at, to_end, to_expiry, to_warning = row
    idle_warning = warning_at < ends_at
    return {
        "ends_at": ends_at,
        "expires_at": expires_at,
        "idle_warning_at": warning_at if idle_warning else None,
        "seconds_to_end": max(0, to_end),
        "seconds_left": max(0, to_expiry),
        "seconds_to_idle_warning": max(0, to_warning) if idle_warning else None,
        # полная длительность сеанса: страница красит таймер по доле оставшегося времени
        "session_seconds": SESSION_MINUTES * 60,
    }


def cooldowns(conn, user_id: int, board_id: int | None = None) -> dict[int, int]:
    """Через сколько секунд пользователь снова сможет занять плату: {board_id: секунды}.

    Учитывает и сеансы, которые уже истекли, но ещё не убраны фоновой задачей: для них
    концом считается expires_at (так же журнал запишет ended_at).
    """
    if RECONNECT_COOLDOWN_MINUTES <= 0:
        return {}
    rows = conn.execute(
        "SELECT board_id, GREATEST(0, EXTRACT(EPOCH FROM max(ended) "
        "  + make_interval(mins => %(minutes)s::int) - now()))::int "
        "FROM ("
        "  SELECT board_id, ended_at AS ended FROM board_session_log "
        "  WHERE user_id = %(user)s AND end_reason = ANY(%(reasons)s) "
        "    AND ended_at > now() - make_interval(mins => %(minutes)s::int) "
        "  UNION ALL "
        "  SELECT board_id, expires_at FROM board_sessions "
        "  WHERE user_id = %(user)s AND expires_at <= now() "
        "    AND expires_at > now() - make_interval(mins => %(minutes)s::int)"
        ") recent "
        "WHERE board_id IS NOT NULL AND (%(board)s::int IS NULL OR board_id = %(board)s::int) "
        "GROUP BY board_id",
        {"user": user_id, "minutes": RECONNECT_COOLDOWN_MINUTES, "reasons": list(COOLDOWN_REASONS),
         "board": board_id},
    ).fetchall()
    return {board: seconds for board, seconds in rows if seconds > 0}


def cooldown_message(seconds: int) -> str:
    minutes = max(1, -(-seconds // 60))  # округление вверх: «через 1 мин», а не «через 0»
    return (f"Повторное подключение к плате возможно через {RECONNECT_COOLDOWN_MINUTES} минут "
            f"после завершения сеанса. Осталось: {minutes} мин.")


@router.get("/boards")
def list_boards(user: CurrentUser = Depends(get_current_user)) -> list[dict]:
    """Платы для страницы выбора — все из hosts.json. Студент видит включённые, администратор — все.

    status: free — можно подключиться; busy — занята другим; mine — занята мной;
    unavailable — агент не отвечает или плата не описана в hosts.json (серая);
    disabled — отключена администратором (видит только администратор).
    """
    hosts = configured_hosts()
    entries = all_hosts()
    listed = {code: e["is_enabled"] for code, e in entries.items()}
    shown = [code for code, enabled in listed.items() if enabled or user.is_admin]
    with db() as conn:
        ensure_boards(conn, shown)
        rows = conn.execute(
            "SELECT b.board_id, b.board_code, b.is_available, s.user_id, "
            "GREATEST(0, EXTRACT(EPOCH FROM s.expires_at - now()))::int "
            "FROM boards b "
            "LEFT JOIN board_sessions s ON s.board_id = b.board_id AND s.expires_at > now() "
            "WHERE b.board_code = ANY(%s) ORDER BY b.board_code",
            (shown,),
        ).fetchall()
        waits = {} if user.is_admin else cooldowns(conn, user.user_id)
    result = []
    for board_id, code, available, holder, seconds_left in rows:
        enabled = listed.get(code, False)
        if not enabled:
            state = "disabled"
        elif not available or code not in hosts:
            state = "unavailable"
        elif holder is None:
            state = "free"
        else:
            state = "mine" if holder == user.user_id else "busy"
        result.append({
            "board_id": board_id,
            "board_code": code,
            "is_enabled": enabled,
            "is_available": available,
            "status": state,
            # чей сеанс — наружу не отдаём; только сколько до освобождения
            "seconds_left": seconds_left if state in ("busy", "mine") else None,
            # через сколько секунд мне можно снова занять эту плату (после своего сеанса)
            "cooldown_seconds": waits.get(board_id),
            "chip": board_chip(entries.get(code)),
            "family": family(board_chip(entries.get(code))),
        })
    return result


@router.get("/sessions/current")
def current_session(user: CurrentUser = Depends(get_current_user)) -> dict:
    """К какой плате я подключён и сроки сеанса. id сеанса не отдаётся: им владеет только
    устройство, которое подключилось, — так второе устройство не перехватит сеанс.

    Нет сеанса — 404, в detail — почему завершился последний (из журнала подключений).
    Мой истёкший сеанс завершается тут же, не дожидаясь expire_board_sessions: страница
    спрашивает сразу, как вышло время, и должна узнать настоящую причину (idle или expired).
    """
    with db() as conn:
        conn.execute(
            "DELETE FROM board_sessions WHERE user_id = %s AND expires_at <= now()", (user.user_id,)
        )
        row = conn.execute(
            f"SELECT b.board_id, b.board_code, {TIMING_COLUMNS} FROM board_sessions s "
            "JOIN boards b ON b.board_id = s.board_id WHERE s.user_id = %(user)s AND s.expires_at > now()",
            _timing_params(user=user.user_id),
        ).fetchone()
        last = None if row else conn.execute(
            "SELECT end_reason FROM board_session_log WHERE user_id = %s AND ended_at IS NOT NULL "
            "ORDER BY ended_at DESC, log_id DESC LIMIT 1",
            (user.user_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(404, END_MESSAGES.get(last[0] if last else "", "Вы не подключены к плате"))
    return {"board_id": row[0], "board_code": row[1], **_timing(row[2:])}


@router.post("/sessions/{board_code}", status_code=201)
def open_board_session(board_code: BoardCode, user: CurrentUser = Depends(get_current_user)) -> dict:
    """Подключиться к плате.

    - плата занята другим → 409;
    - я уже подключён к этой плате (в том числе с другого устройства) → 409;
    - я подключён к другой плате → тот сеанс завершается, начинается новый (switched_from).
    """
    with db() as conn:
        # Блокировка строки платы: подключения к одной плате идут строго по очереди
        entry = all_hosts().get(board_code)
        enabled = bool(entry and entry["is_enabled"])
        if entry is None or (not enabled and not user.is_admin):
            raise HTTPException(404, "Плата не найдена")
        ensure_boards(conn, [board_code])
        board_id, available = conn.execute(
            "SELECT board_id, is_available FROM boards WHERE board_code = %s FOR UPDATE",
            (board_code,),
        ).fetchone()
        if not enabled:
            raise HTTPException(409, "Плата отключена администратором")
        if not available or board_code not in configured_hosts():
            raise HTTPException(503, "Плата временно недоступна.")

        expired = conn.execute(
            "SELECT board_session_id FROM board_sessions "
            "WHERE (board_id = %s OR user_id = %s) AND expires_at <= now() "
            "ORDER BY board_session_id FOR UPDATE",
            (board_id, user.user_id),
        ).fetchall()
        for (session_id,) in expired:
            delete_board_session(conn, session_id)

        holder = conn.execute(
            "SELECT user_id FROM board_sessions WHERE board_id = %s", (board_id,)
        ).fetchone()
        if holder is not None:
            if holder[0] == user.user_id:
                raise HTTPException(
                    409, "Вы уже подключены к этой плате — возможно, с другого устройства. "
                         "Продолжите работу там или завершите тот сеанс",
                )
            raise HTTPException(409, "Плата уже занята")

        if not user.is_admin:
            wait = cooldowns(conn, user.user_id, board_id).get(board_id)
            if wait:
                raise HTTPException(409, cooldown_message(wait))

        switched_from = None
        mine = conn.execute(
            "SELECT s.board_session_id, b.board_code FROM board_sessions s "
            "JOIN boards b ON b.board_id = s.board_id WHERE s.user_id = %s FOR UPDATE OF s",
            (user.user_id,),
        ).fetchone()
        if mine is not None:
            delete_board_session(conn, mine[0], "switched", user.user_id)
            switched_from = mine[1]

        row = conn.execute(
            f"""WITH s AS (
                    INSERT INTO board_sessions (board_id, user_id, ends_at, expires_at)
                    VALUES (%(board)s, %(user)s, now() + make_interval(mins => %(total)s::int),
                            LEAST(now() + make_interval(mins => %(total)s::int),
                                  now() + make_interval(mins => %(idle_total)s::int)))
                    ON CONFLICT DO NOTHING
                    RETURNING board_session_id, ends_at, expires_at, last_activity_at
                )
                SELECT s.board_session_id, {TIMING_COLUMNS} FROM s""",
            _timing_params(board=board_id, user=user.user_id, total=SESSION_MINUTES),
        ).fetchone()
        if row is None:
            # одновременно с этим запросом тот же пользователь занял другую плату
            raise HTTPException(409, "Выполняется подключение к другой плате. Обновите страницу.")
        camera_command(board_code, "start")
    return {
        "board_session_id": row[0],
        "board_id": board_id,
        "board_code": board_code,
        "switched_from": switched_from,
        **_timing(row[1:]),
    }


@router.post("/sessions/{board_code}/extend")
def extend_board_session(board_code: BoardCode, session_id: SessionIdHeader = None,
                         user: CurrentUser = Depends(get_current_user)) -> dict:
    """Кнопка «Продлить» в окне неактивности: отсчёт 30 минут начинается заново.

    Общий лимит сеанса (ends_at) не продлевается.
    """
    if session_id is None:
        raise HTTPException(401, "Нет id сеанса подключения")
    with db() as conn:
        row = conn.execute(
            f"""WITH s AS (
                    UPDATE board_sessions s SET {TOUCH_SQL} FROM boards b
                    WHERE b.board_id = s.board_id AND b.board_code = %(code)s
                      AND s.board_session_id = %(session)s AND s.user_id = %(user)s AND s.expires_at > now()
                    RETURNING s.ends_at, s.expires_at, s.last_activity_at
                )
                SELECT {TIMING_COLUMNS} FROM s""",
            _timing_params(code=board_code, session=session_id, user=user.user_id),
        ).fetchone()
    if row is None:
        raise HTTPException(410, "Сеанс уже завершён")
    return _timing(row)


@router.delete("/sessions/{board_code}", status_code=204)
def close_board_session(board_code: BoardCode, user: CurrentUser = Depends(get_current_user)) -> None:
    """Отключиться досрочно. Повторный вызов тоже 204: результат уже достигнут."""
    with db() as conn:
        row = conn.execute(
            "SELECT s.board_session_id FROM board_sessions s JOIN boards b USING (board_id) "
            "WHERE b.board_code = %s AND s.user_id = %s FOR UPDATE OF s",
            (board_code, user.user_id),
        ).fetchone()
        if row is not None:
            delete_board_session(conn, row[0], "released", user.user_id)


# ---------- Работа с подключённой платой ----------

def get_target(session_id: SessionIdHeader = None, user: CurrentUser = Depends(get_current_user)) -> dict:
    """Сеанс из заголовка B-Session-Id принадлежит пользователю и не истёк;
    плата включена, доступна и описана в hosts.json (url и токен агента)."""
    if session_id is None:
        raise HTTPException(401, "Нет id сеанса подключения")
    with db() as conn:
        row = conn.execute(
            "SELECT b.board_id, b.board_code, b.is_available FROM board_sessions s "
            "JOIN boards b ON b.board_id = s.board_id "
            "WHERE s.board_session_id = %s AND s.user_id = %s AND s.expires_at > now()",
            (session_id, user.user_id),
        ).fetchone()
    if row is None:
        raise HTTPException(401, "Сеанс подключения недействителен или истёк")
    board_id, board_code, available = row
    host = configured_hosts().get(board_code)
    if host is None or not host["is_enabled"]:
        raise HTTPException(404, "Плата не найдена")
    if not available:
        raise HTTPException(503, "Плата временно недоступна.")
    return {
        "board_id": board_id,
        "board_session_id": session_id,
        "board_code": board_code,
        "url": host["board_url"].rstrip("/"),
        "token": host["board_token"],
        "chip": board_chip(host),
    }


def _create_job(user: CurrentUser, target: dict, filename: str, size: int, file_name: str) -> str:
    """Запись jobs для сеанса (одна на сеанс, uq board_session_id): новая прошивка заменяет
    прошлую. Заодно отмечает активность и считает прошивки в журнале подключений."""
    job_id = uuid.uuid4()
    payload = {
        "filename": filename,
        "size_bytes": size,
        "file": file_name,
        "user_id": user.user_id,
        "board_id": target["board_id"],
        "board_code": target["board_code"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "log": "",
        "flash_ok": None,
        "aborted": False,
        "seconds": None,
        "finished_at": None,
    }
    session_id = target["board_session_id"]
    with connect() as conn:
        # блокировка сеанса: две прошивки одного сеанса не создаются одновременно
        alive = conn.execute(
            "SELECT 1 FROM board_sessions WHERE board_session_id = %s AND expires_at > now() FOR UPDATE",
            (session_id,),
        ).fetchone()
        if alive is None:
            raise HTTPException(401, "Сеанс подключения недействителен или истёк")
        current = conn.execute(
            "SELECT status_id FROM jobs WHERE board_session_id = %s", (session_id,)
        ).fetchone()
        if current is not None and current[0] in ACTIVE_STATUSES:
            raise HTTPException(409, "На плате уже выполняется прошивка.")
        conn.execute(
            "INSERT INTO jobs (job_id, payload_json, error_message, status_id, board_session_id) "
            "VALUES (%s, %s, NULL, %s, %s) "
            "ON CONFLICT (board_session_id) DO UPDATE SET job_id = EXCLUDED.job_id, "
            "payload_json = EXCLUDED.payload_json, error_message = NULL, status_id = EXCLUDED.status_id",
            (job_id, json.dumps(payload, ensure_ascii=False), QUEUED, session_id),
        )
        conn.execute(
            f"UPDATE board_sessions SET {TOUCH_SQL} WHERE board_session_id = %(session)s",
            _timing_params(session=session_id),
        )
        conn.execute(
            "UPDATE board_session_log SET flashes = flashes + 1 WHERE board_session_id = %s", (session_id,)
        )
    return str(job_id)


def mark_job_failed(job_id: str, message: str) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE jobs SET status_id = %s, error_message = %s, "
            "payload_json = payload_json || jsonb_build_object('finished_at', now()) WHERE job_id = %s",
            (FAILED, message, job_id),
        )


@router.post(
    "/jobs",
    status_code=202,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "properties": {"file": {"type": "string", "format": "binary"}},
                        "required": ["file"],
                    }
                }
            },
        }
    },
)
async def create_job(request: Request, user: CurrentUser = Depends(get_current_user),
                     target: dict = Depends(get_target)):
    """Прошить плату файлом .sof (поле file).

    Ответ сразу: {"job_id"}; ход прошивки — WebSocket /ws/jobs/{job_id}
    или GET /board/jobs/status.
    """
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > MAX_FILE_SIZE + MULTIPART_OVERHEAD:
        raise HTTPException(413, "Размер файла превышает 50 МБ.")
    try:
        form = await request.form(max_files=1, max_fields=2)
    except Exception:
        raise HTTPException(400, "Ожидается multipart/form-data")
    try:
        file = form.get("file")
        if not isinstance(file, UploadFile):
            raise HTTPException(400, "Необходимо выбрать файл прошивки.")
        filename = os.path.basename(file.filename or "")
        if not filename.lower().endswith(".sof"):
            raise HTTPException(400, "Недопустимый формат файла. Требуется файл .sof.")
        content = await file.read(MAX_FILE_SIZE + 1)
        if not content:
            raise HTTPException(400, "Файл не содержит данных.")
        if len(content) > MAX_FILE_SIZE:
            raise HTTPException(413, "Размер файла превышает 50 МБ.")
        mismatch = sof_mismatch(content, board_chip(target))
        if mismatch:
            raise HTTPException(400, mismatch)
    finally:
        await form.close()   # удаляет временные файлы загрузки

    try:
        file_name = await run_in_threadpool(save_firmware, content)
    except OSError:
        log.exception("Не удалось сохранить файл прошивки")
        raise HTTPException(503, "Не удалось сохранить файл")
    try:
        job_id = await run_in_threadpool(_create_job, user, target, filename, len(content), file_name)
    except BaseException as exc:
        await run_in_threadpool(delete_firmware, file_name)
        if isinstance(exc, psycopg.Error):
            log.exception("Ошибка БД при создании прошивки")
            raise HTTPException(503, "База данных недоступна")
        raise

    from app import flash  # здесь, а не наверху: flash импортирует этот модуль
    try:
        await run_in_threadpool(flash.run_flash.delay, job_id)
    except Exception:
        log.exception("Очередь прошивки недоступна")
        await run_in_threadpool(mark_job_failed, job_id, "Очередь прошивки недоступна")
        await run_in_threadpool(delete_firmware, file_name)
        raise HTTPException(503, "Очередь прошивки недоступна. Попробуйте позже.")
    return {"job_id": job_id}


def job_out(row) -> dict:
    """Строка (job_id, status_id, status_name, error_message, payload_json) → ответ API."""
    job_id, status_id, status_name, error_message, payload = row
    payload = payload or {}
    return {
        "job_id": str(job_id),
        "status_id": status_id,
        "status": status_name,
        "error_message": error_message,
        "aborted": bool(payload.get("aborted")),
        "flash_ok": payload.get("flash_ok"),
        "filename": payload.get("filename"),
        "size_bytes": payload.get("size_bytes"),
        "seconds": payload.get("seconds"),
        "created_at": payload.get("created_at"),
        "finished_at": payload.get("finished_at"),
        "log": payload.get("log", ""),
    }


JOB_SELECT = (
    "SELECT j.job_id, j.status_id, st.status_name, j.error_message, j.payload_json "
    "FROM jobs j LEFT JOIN statuses st ON st.status_id = j.status_id "
)


@router.get("/jobs/status")
def get_job_status(target: dict = Depends(get_target)) -> dict:
    """Последняя прошивка в текущем сеансе (или {"job_id": null}, если её ещё не было)."""
    with db() as conn:
        row = conn.execute(JOB_SELECT + "WHERE j.board_session_id = %s", (target["board_session_id"],)).fetchone()
    if row is None:
        return {"job_id": None, "status": None}
    return job_out(row)


async def _agent_call(method: str, target: dict, path: str, timeout: float) -> httpx.Response:
    async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=5.0)) as client:
        return await client.request(method, f"{target['url']}{path}",
                                    headers={"Authorization": f"Bearer {target['token']}"})


@router.post("/abort")
async def abort_job(target: dict = Depends(get_target)):
    try:
        resp = await _agent_call("POST", target, "/abort", ABORT_TIMEOUT)
    except httpx.TimeoutException:
        raise HTTPException(504, "Компьютер стенда не ответил за отведённое время.")
    except httpx.RequestError:
        raise HTTPException(502, "Компьютер стенда недоступен")
    if resp.status_code in (401, 403):
        # неверный токен или запрет на стороне агента: детали пользователю не нужны
        raise HTTPException(502, "Компьютер стенда отклонил запрос сервера")
    try:
        content = resp.json()
    except ValueError:
        content = {"ok": False, "output": resp.text[:500]}
    return JSONResponse(status_code=resp.status_code, content=content)


def _camera_error(resp: httpx.Response) -> HTTPException:
    """Ошибка агента для камеры → понятный ответ пользователю."""
    if resp.status_code in (401, 403):
        return HTTPException(502, "Компьютер стенда отклонил запрос сервера")
    if resp.status_code == 404:
        return HTTPException(404, "На стенде нет камеры")
    try:
        body = resp.json()
        message = body.get("detail") or body.get("output")
    except (ValueError, AttributeError):
        message = None
    return HTTPException(503, message if isinstance(message, str) and message else "Камера недоступна")


@router.get("/camera.jpg")
async def camera_frame(target: dict = Depends(get_target)):
    """Последний кадр с камеры стенда. 503 — камеры нет или она не отдаёт кадры."""
    try:
        resp = await _agent_call("GET", target, "/snapshot", CAMERA_TIMEOUT)
    except httpx.HTTPError:
        raise HTTPException(503, "Камера недоступна: компьютер стенда не отвечает")
    if resp.status_code != 200 or not resp.headers.get("content-type", "").startswith("image/"):
        raise _camera_error(resp)
    return Response(resp.content, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


def video_client() -> httpx.AsyncClient:
    # без таймаута чтения: поток идёт, пока его смотрят
    return httpx.AsyncClient(timeout=httpx.Timeout(None, connect=5.0))


def _session_alive(session_id: int) -> bool:
    with db() as conn:
        return conn.execute(
            "SELECT 1 FROM board_sessions WHERE board_session_id = %s AND expires_at > now()", (session_id,)
        ).fetchone() is not None


@router.get("/video")
async def board_video(fps: float = Query(30, gt=0, le=30),
                      width: int | None = Query(None, ge=160, le=3840),
                      quality: int | None = Query(None, ge=20, le=95),
                      target: dict = Depends(get_target)):
    """Видео с камеры стенда: MJPEG (multipart/x-mixed-replace) с агента через сервер.

    fps, width (ширина кадра, высота — по пропорциям) и quality (JPEG) выбирает страница,
    подстраиваясь под скорость сети; без них агент отдаёт кадры камеры как есть.

    У каждого кадра заголовок X-Timestamp — время съёмки, по нему страница замечает
    отставание. Ошибка камеры приходит последней частью (application/json {"error"}).
    Поток обрывается, когда сеанс завершился (проверка раз в VIDEO_SESSION_CHECK_SECONDS).
    """
    session_id = target["board_session_id"]
    return await relay_video(target["url"], target["token"], {"fps": fps, "width": width, "quality": quality},
                             alive=lambda: run_in_threadpool(_session_alive, session_id))


async def relay_video(url: str, token: str, params: dict, alive=None) -> StreamingResponse:
    """MJPEG-поток агента как есть (студенту и администратору). alive — async-проверка раз
    в VIDEO_SESSION_CHECK_SECONDS: вернула False — поток обрывается. Без неё поток идёт,
    пока его смотрят."""
    client = video_client()
    try:
        resp = await client.send(
            client.build_request("GET", f"{url.rstrip('/')}/video",
                                 params={k: v for k, v in params.items() if v is not None},
                                 headers={"Authorization": f"Bearer {token}"}),
            stream=True,
        )
    except httpx.RequestError:
        await client.aclose()
        raise HTTPException(502, "Компьютер стенда недоступен")
    if resp.status_code != 200:
        await resp.aread()
        await resp.aclose()
        await client.aclose()
        raise _camera_error(resp)

    async def relay():
        next_check = time.monotonic() + VIDEO_SESSION_CHECK_SECONDS
        try:
            async for chunk in resp.aiter_raw():
                yield chunk
                if alive is not None and time.monotonic() >= next_check:
                    next_check = time.monotonic() + VIDEO_SESSION_CHECK_SECONDS
                    if not await alive():
                        return
        except (httpx.HTTPError, HTTPException):
            return
        finally:
            await resp.aclose()
            await client.aclose()

    return StreamingResponse(
        relay(),
        media_type=resp.headers.get("content-type", "multipart/x-mixed-replace; boundary=frame"),
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


# ---------- Фоновые задачи (board-worker, board-beat) ----------

@celery_app.task(name="board_dialog.expire_board_sessions")
def expire_board_sessions():
    """Сеансы, у которых вышло время или не подтвердили активность, удаляются."""
    with connect() as conn:
        sessions = conn.execute(
            "SELECT board_session_id FROM board_sessions WHERE expires_at <= now() FOR UPDATE SKIP LOCKED"
        ).fetchall()
        for (session_id,) in sessions:
            delete_board_session(conn, session_id)


async def probe_board(client: httpx.AsyncClient, host: dict, in_session: bool = False) -> tuple[str, bool]:
    """GET /check агента. Заодно камера: включена, только если к плате подключены."""
    board_code = host["board_code"]
    url = host["board_url"].rstrip("/")
    headers = {"Authorization": f"Bearer {host['board_token']}"}
    try:
        response = await client.get(f"{url}/check", headers=headers)
        response.raise_for_status()
        result = response.json()
    except (httpx.HTTPError, ValueError):
        return board_code, False
    if not isinstance(result, dict):
        return board_code, False
    camera = result.get("camera_state")
    if isinstance(camera, dict) and camera.get("enabled") and camera.get("session") != in_session:
        try:
            await client.post(f"{url}/camera/{'start' if in_session else 'stop'}", headers=headers)
        except httpx.HTTPError:
            pass   # повторим при следующем опросе
    return board_code, result.get("ok") is True


async def probe_boards(hosts: dict[str, dict], in_session: set[str] = frozenset()) -> list[tuple[str, bool]]:
    async with httpx.AsyncClient(timeout=BOARD_HEALTH_TIMEOUT) as client:
        return await asyncio.gather(*(probe_board(client, host, code in in_session)
                                      for code, host in hosts.items()))


@celery_app.task(name="board_dialog.check_boards")
def check_boards():
    """Опрос агентов (GET /check). После BOARD_HEALTH_FAILURE_LIMIT неудач подряд плата
    становится недоступной, а сеанс на ней завершается."""
    try:
        hosts = load_hosts()
    except FileNotFoundError:
        log.warning("Файл адресов плат отсутствует: %s", HOSTS_FILE)
        return
    with connect() as conn:
        in_session = {code for (code,) in conn.execute(
            "SELECT b.board_code FROM board_sessions s JOIN boards b ON b.board_id = s.board_id "
            "WHERE s.expires_at > now()"
        ).fetchall()}
    for board_code, available in asyncio.run(probe_boards(hosts, in_session)):
        with connect() as conn:
            row = conn.execute(
                """UPDATE boards SET
                   failed_checks = CASE WHEN %s THEN 0 ELSE LEAST(failed_checks + 1, %s) END,
                   is_available = CASE
                       WHEN %s THEN true
                       WHEN failed_checks + 1 >= %s THEN false
                       ELSE is_available
                   END,
                   last_checked_at = now()
                   WHERE board_code = %s
                   RETURNING board_id, failed_checks""",
                (available, BOARD_HEALTH_FAILURE_LIMIT, available, BOARD_HEALTH_FAILURE_LIMIT, board_code),
            ).fetchone()
            if row is not None and row[1] >= BOARD_HEALTH_FAILURE_LIMIT:
                session = conn.execute(
                    "SELECT board_session_id FROM board_sessions WHERE board_id = %s FOR UPDATE",
                    (row[0],),
                ).fetchone()
                if session is not None:
                    delete_board_session(conn, session[0], "board_offline")
