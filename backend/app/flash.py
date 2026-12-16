"""Прошивка в фоне (Celery, очередь flash): файл → агент стенда → лог и итог в jobs.

Агент отвечает потоком NDJSON (POST /upload?stream=1): строки quartus_pgm по мере
выполнения, последней — итог. Каждая строка сразу публикуется в Redis (app/events.py),
откуда её забирает WebSocket браузера (/ws/jobs/{job_id}).

Статусы — таблица statuses: 0 queued, 1 processing, 2 done, 3 failed. Прерванная прошивка —
failed с payload_json.aborted = true. После прошивки файл удаляется.
"""
import json
import logging
import os
from datetime import datetime, timezone

import httpx
import psycopg
from celery.signals import worker_ready

from app.celery_app import celery_app
from app.db import connect
from app.events import EventPublisher
from app.routes.board_dialog import DONE, FAILED, PROCESSING, QUEUED, load_hosts
from app.storage import delete_firmware, firmware_path

log = logging.getLogger(__name__)

# Больше таймаута прошивки на агенте (120 с): агент молчит, пока идёт quartus_pgm
COMPUTER_TIMEOUT = float(os.environ.get("COMPUTER_TIMEOUT", "150"))
# Прошивка, зависшая дольше этого (упал воркер), помечается неудачной и освобождает плату
STUCK_MINUTES = int(os.environ.get("FLASH_STUCK_MINUTES", "10"))
# Когда запущен этот процесс: прошивки, созданные раньше, после перезапуска уже никто не выполняет
STARTED_AT = datetime.now(timezone.utc)
RESTART_MESSAGE = "Прошивка прервана: сервер прошивки перезапускался. Загрузите файл ещё раз."


def _load(job_id: str):
    """(payload_json, board_code, включена ли плата) ожидающей прошивки или None."""
    with connect() as conn:
        row = conn.execute(
            "SELECT j.payload_json, b.board_code FROM jobs j "
            "JOIN board_sessions s ON s.board_session_id = j.board_session_id "
            "JOIN boards b ON b.board_id = s.board_id "
            "WHERE j.job_id = %s AND j.status_id = %s",
            (job_id, QUEUED),
        ).fetchone()
    if row is None:
        return None
    payload, board_code = row
    # включена ли плата и привязан ли агент — база и ключи (app/hosts.py)
    return payload, board_code, bool(load_hosts().get(board_code, {}).get("is_enabled"))


def _set_processing(job_id: str) -> None:
    with connect() as conn:
        conn.execute("UPDATE jobs SET status_id = %s WHERE job_id = %s", (PROCESSING, job_id))


def _finish(job_id: str, *, status_id: int, error_message: str | None, payload: dict) -> None:
    payload = {**payload, "finished_at": datetime.now(timezone.utc).isoformat()}
    with connect() as conn:
        # если сеанс уже завершён, строки jobs нет (удалена каскадом) — обновлять нечего
        conn.execute(
            "UPDATE jobs SET status_id = %s, error_message = %s, payload_json = payload_json || %s::jsonb "
            "WHERE job_id = %s",
            (status_id, error_message, json.dumps(payload, ensure_ascii=False), job_id),
        )


def _agent_error(resp: httpx.Response) -> str:
    """Текст ошибки агента: он отвечает {"ok": false, "output": "..."}."""
    try:
        body = json.loads(resp.read())
        return str(body.get("output") or body.get("detail") or "")
    except (ValueError, AttributeError):
        return ""


def _first_error(lines: list[str]) -> str | None:
    for text in lines:
        if text.lstrip().lower().startswith("error"):
            return text.strip()
    return None


class FlashRun:
    """Одна прошивка: копит строки лога, публикует события, пишет итог в jobs."""

    def __init__(self, job_id: str, publisher: EventPublisher | None = None):
        self.id = job_id
        self.events = publisher or EventPublisher(job_id)
        self.lines: list[str] = []

    def processing(self) -> None:
        _set_processing(self.id)
        self.events.publish({"type": "status", "status": "processing"})

    def line(self, text: str) -> None:
        self.lines.append(text)
        self.events.publish({"type": "line", "text": text})

    def fail(self, message: str) -> None:
        if not any(message in line for line in self.lines):
            self.line(f"Error: {message}")
        self.finish({"ok": False, "output": message}, error_message=message)

    def finish(self, result: dict, error_message: str | None = None) -> None:
        aborted = bool(result.get("aborted"))
        ok = bool(result.get("ok")) and not aborted
        if aborted:
            status, error_message = "aborted", "Прошивка прервана"
        elif ok:
            status, error_message = "done", None
        else:
            status = "failed"
            error_message = error_message or _first_error(self.lines) or "Ошибка прошивки"
        _finish(
            self.id,
            status_id=DONE if ok else FAILED,
            error_message=error_message,
            payload={
                "flash_ok": ok,
                "aborted": aborted,
                "seconds": result.get("seconds"),
                "log": "\n".join(self.lines) or str(result.get("output", "")),
            },
        )
        self.events.publish({"type": "done", "status": status, "flash_ok": ok, "error_message": error_message})

    def run(self, payload: dict, board_code: str, enabled: bool) -> None:
        host = load_hosts().get(board_code)
        if host is None or not enabled:
            self.fail("Плата отключена")
            return
        self.processing()
        url = host["board_url"].rstrip("/")
        timeout = httpx.Timeout(COMPUTER_TIMEOUT, connect=5.0)
        try:
            with open(firmware_path(payload["file"]), "rb") as f, httpx.Client(timeout=timeout) as client:
                with client.stream(
                    "POST", f"{url}/upload", params={"stream": "1"},
                    headers={"Authorization": f"Bearer {host['board_token']}"},
                    files={"file": (payload["filename"], f, "application/octet-stream")},
                    data={"board_id": str(payload.get("board_id", ""))},
                ) as resp:
                    if resp.status_code in (401, 403):
                        self.fail("Компьютер стенда отклонил запрос сервера")
                        return
                    if resp.status_code != 200:
                        self.fail(_agent_error(resp) or f"Компьютер стенда вернул ошибку {resp.status_code}")
                        return
                    for raw in resp.iter_lines():
                        if not raw.strip():
                            continue
                        event = json.loads(raw)
                        if event["type"] == "line":
                            self.line(event["text"])
                        elif event["type"] == "result":
                            self.finish(event)
                            return
            self.fail("Связь с компьютером стенда оборвалась")
        except httpx.TimeoutException:
            self.fail("Компьютер стенда не ответил за отведённое время.")
        except httpx.HTTPError:
            self.fail("Компьютер стенда недоступен")
        except OSError:
            log.exception("Файл прошивки %s не прочитан", payload.get("file"))
            self.fail("Файл прошивки не найден на сервере")
        except (ValueError, KeyError):
            self.fail("Непонятный ответ компьютера стенда")


@celery_app.task(name="flash.run")
def run_flash(job_id: str) -> None:
    row = _load(job_id)
    if row is None:  # уже обработана, заменена новой прошивкой или сеанс завершён
        return
    payload, board_code, enabled = row
    try:
        FlashRun(job_id).run(payload, board_code, enabled)
    except psycopg.Error:
        log.exception("Ошибка БД во время прошивки %s", job_id)
        raise
    finally:
        delete_firmware(payload.get("file"))


@celery_app.task(name="flash.fail_stuck")
def fail_stuck() -> None:
    """Прошивки, которые не закончились за STUCK_MINUTES (упал воркер), — в «ошибку»."""
    with connect() as conn:
        rows = conn.execute(
            "UPDATE jobs SET status_id = %s, "
            "error_message = 'Прошивка не завершилась: сервер прошивки перезапускался', "
            "payload_json = payload_json || jsonb_build_object('finished_at', now()) "
            "WHERE status_id IN (%s, %s) "
            "AND (payload_json->>'created_at')::timestamptz < now() - make_interval(mins => %s::int) "
            "RETURNING payload_json->>'file'",
            (FAILED, QUEUED, PROCESSING, STUCK_MINUTES),
        ).fetchall()
    for (name,) in rows:
        delete_firmware(name)


def fail_interrupted(before: datetime) -> int:
    """Прошивки «в очереди» и «выполняется», созданные до запуска, — в «ошибку»: их процесс
    остановлен вместе с сервером. Студент сразу видит итог и может прошить заново,
    не дожидаясь fail_stuck. Возвращает, сколько прошивок прервано."""
    with connect() as conn:
        rows = conn.execute(
            "UPDATE jobs SET status_id = %s, error_message = %s, "
            "payload_json = payload_json || jsonb_build_object('finished_at', now()) "
            "WHERE status_id IN (%s, %s) AND (payload_json->>'created_at')::timestamptz < %s "
            "RETURNING job_id, payload_json->>'file'",
            (FAILED, RESTART_MESSAGE, QUEUED, PROCESSING, before),
        ).fetchall()
    for job_id, name in rows:
        delete_firmware(name)
        events = EventPublisher(str(job_id))
        events.publish({"type": "line", "text": f"Error: {RESTART_MESSAGE}"})
        events.publish({"type": "done", "status": "failed", "flash_ok": False, "error_message": RESTART_MESSAGE})
    return len(rows)


def _consumes_flash(consumer) -> bool:
    """Запущен ли сервер прошивки (очередь flash), а не board-worker: тот тоже загружает этот модуль."""
    try:
        return any(q.name == "flash" for q in consumer.task_consumer.queues)
    except AttributeError:
        return False


@worker_ready.connect
def _on_worker_ready(sender=None, **_) -> None:
    if not _consumes_flash(sender):
        return
    try:
        count = fail_interrupted(STARTED_AT)
    except psycopg.Error:
        log.exception("Не удалось завершить прошивки, прерванные перезапуском")
        return
    if count:
        log.warning("Прошивок, прерванных перезапуском: %s", count)
    else:
        log.info("Прошивок, прерванных перезапуском, нет")
