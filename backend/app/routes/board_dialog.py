"""Работа с платами: список, сеанс подключения, прошивка, камера, прерывание.

Сеанс подключения (board_sessions):
  - ends_at = подключение + BOARD_SESSION_MINUTES (90): дольше плату держать нельзя;
  - last_activity_at — последняя прошивка или подтверждение «я здесь»;
  - expires_at = min(ends_at, last_activity_at + BOARD_IDLE_MINUTES + BOARD_IDLE_GRACE_MINUTES)
    — фактический конец сеанса.
  Через BOARD_IDLE_MINUTES (30) без прошивок сайт показывает окно «Вы были долго неактивны…».
  Если за BOARD_IDLE_GRACE_MINUTES (5) не подтвердить, сеанс истекает (в журнале — idle).

Одна плата — один человек, один человек — одна плата (ограничения board_sessions_unique
и board_sessions_unique_user из 0001). Повторное подключение к своей же плате (например,
с другого устройства) отклоняется. Подключение к другой плате завершает текущий сеанс
(в журнале — switched) и начинает новый.

Порядок в POST /board/jobs важен: сначала проверки (get_target), потом приём файла.
Файл намеренно не объявлен как параметр File(...): иначе FastAPI разбирает всё тело
запроса (и пишет его на диск) ДО выполнения Depends.
"""

import asyncio
import json
import logging
import os
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Annotated

import httpx
import psycopg
from fastapi import APIRouter, Depends, Header, HTTPException, Path as PathParam, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from starlette.datastructures import UploadFile

from app.celery_app import celery_app
from app.db import connect
from app.deps import CurrentUser, get_current_user
from app.storage import delete_firmware, save_firmware

router = APIRouter(prefix="/board", tags=["board"])
log = logging.getLogger(__name__)

HOSTS_FILE = Path(os.environ.get("HOSTS_FILE", "hosts.json"))
SESSION_MINUTES = int(os.environ.get("BOARD_SESSION_MINUTES", "90"))
IDLE_MINUTES = int(os.environ.get("BOARD_IDLE_MINUTES", "30"))
IDLE_GRACE_MINUTES = int(os.environ.get("BOARD_IDLE_GRACE_MINUTES", "5"))
BOARD_HEALTH_FAILURE_LIMIT = int(os.environ.get("BOARD_HEALTH_FAILURE_LIMIT", "3"))
BOARD_HEALTH_TIMEOUT = 5.0
ABORT_TIMEOUT = float(os.environ.get("ABORT_TIMEOUT", "10"))   # abort должен отвечать быстро
CAMERA_TIMEOUT = 5.0
MAX_FILE_SIZE = 50 * 1024 * 1024
MULTIPART_OVERHEAD = 64 * 1024
MAX_DB_INT = 2_147_483_647

# statuses из миграции 0001
QUEUED, PROCESSING, DONE, FAILED = 0, 1, 2, 3
ACTIVE_STATUSES = (QUEUED, PROCESSING)

END_REASONS = ("released", "switched", "expired", "idle", "board_offline", "board_disabled",
               "board_deleted", "admin")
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


@contextmanager
def db():
    try:
        with connect() as conn:
            yield conn
    except psycopg.Error:
        log.exception("Ошибка БД")
        raise HTTPException(503, "База данных недоступна")


# ---------- hosts.json ----------

@lru_cache(maxsize=1)
def load_hosts() -> dict[str, dict]:
    """Адреса и токены агентов. Читается один раз. Формат: список объектов
    {"board_code", "board_url", "board_token"}. Файл с токенами не должен попадать в git.

    Включена ли плата, решает администратор (boards.is_enabled), а не этот файл.
    """
    items = json.loads(HOSTS_FILE.read_text(encoding="utf-8"))
    return {item["board_code"]: item for item in items}


def configured_hosts() -> dict[str, dict]:
    try:
        return load_hosts()
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, KeyError, TypeError):
        log.exception("Ошибка чтения %s", HOSTS_FILE)
        raise HTTPException(503, "Конфигурация плат недоступна")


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
    conn.execute("DELETE FROM board_sessions WHERE board_session_id = %s", (session_id,))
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
    }


@router.get("/boards")
def list_boards(user: CurrentUser = Depends(get_current_user)) -> list[dict]:
    """Платы для страницы выбора. Студент видит включённые, администратор — все.

    status: free — можно подключиться; busy — занята другим; mine — занята мной;
    unavailable — агент не отвечает или плата не описана в hosts.json (серая);
    disabled — отключена администратором (видит только администратор).
    """
    with db() as conn:
        rows = conn.execute(
            "SELECT b.board_id, b.board_code, b.is_enabled, b.is_available, s.user_id, "
            "GREATEST(0, EXTRACT(EPOCH FROM s.expires_at - now()))::int "
            "FROM boards b "
            "LEFT JOIN board_sessions s ON s.board_id = b.board_id AND s.expires_at > now() "
            "WHERE b.is_enabled OR %s ORDER BY b.board_code",
            (user.is_admin,),
        ).fetchall()
    hosts = configured_hosts()
    result = []
    for board_id, code, enabled, available, holder, seconds_left in rows:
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
        board = conn.execute(
            "SELECT board_id, is_enabled, is_available FROM boards WHERE board_code = %s FOR UPDATE",
            (board_code,),
        ).fetchone()
        if board is None or (not board[1] and not user.is_admin):
            raise HTTPException(404, "Плата не найдена")
        board_id, enabled, available = board
        if not enabled:
            raise HTTPException(409, "Плата отключена администратором")
        if not available or board_code not in configured_hosts():
            raise HTTPException(503, "Плата сейчас недоступна")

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
            raise HTTPException(409, "Вы уже подключаетесь к другой плате. Обновите страницу")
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
            "SELECT b.board_id, b.board_code, b.is_enabled, b.is_available FROM board_sessions s "
            "JOIN boards b ON b.board_id = s.board_id "
            "WHERE s.board_session_id = %s AND s.user_id = %s AND s.expires_at > now()",
            (session_id, user.user_id),
        ).fetchone()
    if row is None:
        raise HTTPException(401, "Сеанс подключения недействителен или истёк")
    board_id, board_code, enabled, available = row
    host = configured_hosts().get(board_code)
    if host is None or not enabled:
        raise HTTPException(404, "Плата не найдена")
    if not available:
        raise HTTPException(503, "Плата сейчас недоступна")
    return {
        "board_id": board_id,
        "board_session_id": session_id,
        "board_code": board_code,
        "url": host["board_url"].rstrip("/"),
        "token": host["board_token"],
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
            raise HTTPException(409, "На этой плате уже идёт прошивка")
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
        raise HTTPException(413, "Файл больше 50 МБ")
    try:
        form = await request.form(max_files=1, max_fields=2)
    except Exception:
        raise HTTPException(400, "Ожидается multipart/form-data")
    try:
        file = form.get("file")
        if not isinstance(file, UploadFile):
            raise HTTPException(400, "Нужен файл в поле file")
        filename = os.path.basename(file.filename or "")
        if not filename.lower().endswith(".sof"):
            raise HTTPException(400, "Неверный формат файла. Требуется .sof")
        content = await file.read(MAX_FILE_SIZE + 1)
        if not content:
            raise HTTPException(400, "Пустой файл")
        if len(content) > MAX_FILE_SIZE:
            raise HTTPException(413, "Файл больше 50 МБ")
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
        raise HTTPException(503, "Очередь прошивки недоступна, попробуйте позже")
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
        raise HTTPException(504, "Компьютер стенда не ответил вовремя")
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


@router.get("/camera.jpg")
async def camera_frame(target: dict = Depends(get_target)):
    """Последний кадр с камеры стенда. 503 — камеры нет или она не отдаёт кадры."""
    try:
        resp = await _agent_call("GET", target, "/snapshot", CAMERA_TIMEOUT)
    except httpx.HTTPError:
        raise HTTPException(503, "Камера недоступна")
    if resp.status_code != 200 or not resp.headers.get("content-type", "").startswith("image/"):
        raise HTTPException(503, "Камера недоступна")
    return Response(resp.content, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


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


async def probe_board(client: httpx.AsyncClient, host: dict) -> tuple[str, bool]:
    board_code = host["board_code"]
    try:
        response = await client.get(
            f"{host['board_url'].rstrip('/')}/check",
            headers={"Authorization": f"Bearer {host['board_token']}"},
        )
        response.raise_for_status()
        result = response.json()
        return board_code, isinstance(result, dict) and result.get("ok") is True
    except (httpx.HTTPError, ValueError):
        return board_code, False


async def probe_boards(hosts: dict[str, dict]) -> list[tuple[str, bool]]:
    async with httpx.AsyncClient(timeout=BOARD_HEALTH_TIMEOUT) as client:
        return await asyncio.gather(*(probe_board(client, host) for host in hosts.values()))


@celery_app.task(name="board_dialog.check_boards")
def check_boards():
    """Опрос агентов (GET /check). После BOARD_HEALTH_FAILURE_LIMIT неудач подряд плата
    становится недоступной, а сеанс на ней завершается."""
    try:
        hosts = load_hosts()
    except FileNotFoundError:
        log.warning("Файл адресов плат отсутствует: %s", HOSTS_FILE)
        return
    for board_code, available in asyncio.run(probe_boards(hosts)):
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
