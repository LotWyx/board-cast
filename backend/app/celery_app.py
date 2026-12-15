"""Celery: опрос стендов, очистка сессий (board-worker/board-beat) и прошивка (flash-worker).

Задачи прошивки идут в отдельную очередь flash: они долгие (до пары минут)
и не должны задерживать проверку доступности стендов.
"""
import os

from celery import Celery

BOARD_HEALTH_INTERVAL = int(os.environ.get("BOARD_HEALTH_INTERVAL", "30"))
SESSION_CLEANUP_INTERVAL = 30

celery_app = Celery(
    "board_dialog",
    broker=os.environ.get("CELERY_BROKER_URL", "redis://redis:6379/0"),
    include=["app.routes.board_dialog", "app.flash"],
)
celery_app.conf.update(
    task_ignore_result=True,
    task_routes={"flash.run": {"queue": "flash"}},
    beat_schedule={
        "check-boards": {
            "task": "board_dialog.check_boards",
            "schedule": BOARD_HEALTH_INTERVAL,
            "options": {"expires": BOARD_HEALTH_INTERVAL},
        },
        "expire-board-sessions": {
            "task": "board_dialog.expire_board_sessions",
            "schedule": SESSION_CLEANUP_INTERVAL,
            "options": {"expires": SESSION_CLEANUP_INTERVAL},
        },
        "fail-stuck-jobs": {
            "task": "flash.fail_stuck",
            "schedule": 60,
            "options": {"expires": 60},
        },
    },
)
