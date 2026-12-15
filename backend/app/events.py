"""События прошивки в Redis: строки лога и смена статуса, для WebSocket.

Каждое событие дописывается в список job:<job_id>:events (чтобы подключившийся
позже получил всё с начала) и публикуется в канал job:<job_id>.
У события есть номер i — по нему WebSocket отбрасывает повторы.
"""
import json
import os

import redis

REDIS_URL = os.environ.get("REDIS_URL") or os.environ.get("CELERY_BROKER_URL", "redis://redis:6379/0")
EVENTS_TTL = 3600
FINAL_STATUSES = ("done", "failed", "aborted")


def events_key(job_id: str) -> str:
    return f"job:{job_id}:events"


def channel(job_id: str) -> str:
    return f"job:{job_id}"


class EventPublisher:
    """Публикация событий одной прошивки (вызывается из Celery-задачи)."""

    def __init__(self, job_id: str, client: redis.Redis | None = None):
        self.id = job_id
        self.redis = client or redis.Redis.from_url(REDIS_URL)

    def publish(self, event: dict) -> None:
        key = events_key(self.id)
        try:
            index = self.redis.rpush(key, "")  # номер события = длина списка
            payload = json.dumps({"i": index, **event}, ensure_ascii=False, default=str)
            pipe = self.redis.pipeline()
            pipe.lset(key, index - 1, payload)
            pipe.expire(key, EVENTS_TTL)
            pipe.publish(channel(self.id), payload)
            pipe.execute()
        except redis.RedisError:
            # Лог всё равно попадёт в БД в конце прошивки; потеряется только «живой» поток
            pass
