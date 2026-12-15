"""Живой лог прошивки по WebSocket: /ws/jobs/{job_id}.

Видна только своя прошивка текущего сеанса. Когда сеанс завершается, запись jobs
удаляется (каскад от board_sessions), и подключиться к её логу уже нельзя.
"""
import asyncio
import json
import uuid

import psycopg
import redis.asyncio as aioredis
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool

from app.db import connect
from app.deps import user_from_token
from app.events import FINAL_STATUSES, REDIS_URL, channel, events_key
from app.routes.board_dialog import ACTIVE_STATUSES, JOB_SELECT, job_out

router = APIRouter(tags=["board"])


def _fetch(job_id: str) -> tuple[dict, int] | None:
    """(job, user_id владельца сеанса) или None."""
    with connect() as conn:
        row = conn.execute(
            JOB_SELECT.replace("SELECT ", "SELECT s.user_id, ", 1)
            + "JOIN board_sessions s ON s.board_session_id = j.board_session_id WHERE j.job_id = %s",
            (job_id,),
        ).fetchone()
    if row is None:
        return None
    return job_out(row[1:]), row[0]


def _final_status(job: dict) -> str | None:
    if job["status_id"] in ACTIVE_STATUSES:
        return None
    if job["aborted"]:
        return "aborted"
    return job["status"]


def _snapshot_events(job: dict) -> list[dict]:
    """События законченной прошивки из БД — если в Redis их уже нет."""
    events = [{"type": "line", "text": t} for t in (job["log"] or "").split("\n") if t]
    events.append({"type": "done", "status": _final_status(job), "flash_ok": job["flash_ok"],
                   "error_message": job["error_message"]})
    return events


@router.websocket("/ws/jobs/{job_id}")
async def job_events(ws: WebSocket, job_id: str):
    """Поток событий прошивки: {"type": "line"|"status"|"done", ...}.

    Первое сообщение клиента — {"token": "<токен входа>"}: браузер не умеет передавать
    заголовок Authorization при открытии WebSocket, а токен в адресе попал бы в логи.
    """
    await ws.accept()
    try:
        job_id = str(uuid.UUID(job_id))
    except ValueError:
        await _close(ws, 4404)
        return
    try:
        hello = await asyncio.wait_for(ws.receive_json(), timeout=10)
        user = await run_in_threadpool(user_from_token, hello.get("token") if isinstance(hello, dict) else None)
        found = await run_in_threadpool(_fetch, job_id) if user else None
    except (asyncio.TimeoutError, WebSocketDisconnect, ValueError, psycopg.Error):
        await _close(ws, 4400)
        return
    if user is None:
        await _close(ws, 4401)
        return
    if found is None or found[1] != user.user_id:
        await _close(ws, 4404)
        return

    try:
        await _stream(ws, job_id, found[0])
    except WebSocketDisconnect:
        return
    await _close(ws, 1000)


async def _stream(ws: WebSocket, job_id: str, job: dict) -> None:
    client = aioredis.from_url(REDIS_URL)
    pubsub = client.pubsub()
    try:
        # Сначала подписка, потом история: иначе событие между ними потеряется
        await pubsub.subscribe(channel(job_id))
        history = [json.loads(e) for e in await client.lrange(events_key(job_id), 0, -1) if e]
        if not history and _final_status(job) in FINAL_STATUSES:
            for event in _snapshot_events(job):
                await ws.send_json(event)
            return
        last = 0
        for event in history:
            await ws.send_json(event)
            last = event["i"]
            if event["type"] == "done":
                return
        while True:
            message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=30)
            if message is None:
                # тишина: прошивка могла закончиться без события (Redis моргнул) — сверяемся с БД
                fresh = await run_in_threadpool(_fetch, job_id)
                if fresh is None:
                    return  # сеанс завершён, записи больше нет
                if _final_status(fresh[0]) in FINAL_STATUSES:
                    await ws.send_json(_snapshot_events(fresh[0])[-1])
                    return
                continue
            event = json.loads(message["data"])
            if event["i"] <= last:
                continue
            last = event["i"]
            await ws.send_json(event)
            if event["type"] == "done":
                return
    except aioredis.RedisError:
        await _poll_database(ws, job_id)
    finally:
        try:
            await pubsub.aclose()
            await client.aclose()
        except aioredis.RedisError:
            pass


async def _poll_database(ws: WebSocket, job_id: str) -> None:
    """Redis недоступен: без живого лога, ждём итог по БД."""
    while True:
        found = await run_in_threadpool(_fetch, job_id)
        if found is None:
            return
        if _final_status(found[0]) in FINAL_STATUSES:
            for event in _snapshot_events(found[0]):
                await ws.send_json(event)
            return
        await asyncio.sleep(2)


async def _close(ws: WebSocket, code: int) -> None:
    try:
        await ws.close(code)
    except RuntimeError:
        pass
