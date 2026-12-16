import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool

from app import hosts
from app.routes import admin, auth, board_dialog, job_events

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # hosts.json прошлой версии (с адресами агентов) → база; в файле остаются только ключи
    try:
        await run_in_threadpool(hosts.import_legacy)
    except hosts.READ_ERRORS:
        log.exception("Не удалось перенести платы из %s в базу", hosts.HOSTS_FILE)
    yield


app = FastAPI(title="BoardCast", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(board_dialog.router)
app.include_router(job_events.router)
app.include_router(admin.router)
