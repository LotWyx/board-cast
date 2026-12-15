"""Фоновая прошивка: поток NDJSON агента → события и итог в jobs. Агент подменяется MockTransport."""
import json

import httpx
import pytest

from app import flash, storage

PAYLOAD = {"filename": "lab1.sof", "file": "abc.sof", "board_id": 1}
JOB = "4f6f7a2e-0000-4000-8000-000000000001"


class Recorder:
    def __init__(self):
        self.events = []

    def publish(self, event):
        self.events.append(event)


@pytest.fixture
def run(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "FIRMWARE_DIR", tmp_path)
    (tmp_path / "abc.sof").write_bytes(b"SOF")
    monkeypatch.setattr(flash, "load_hosts", lambda: {
        "board-1": {"board_url": "http://agent.test", "board_token": "t"}})
    finished, statuses = {}, []
    monkeypatch.setattr(flash, "_finish", lambda jid, **kw: finished.update(kw))
    monkeypatch.setattr(flash, "_set_processing", lambda jid: statuses.append(flash.PROCESSING))

    def go(handler, enabled=True):
        real_client = httpx.Client
        monkeypatch.setattr(flash.httpx, "Client",
                            lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw))
        recorder = Recorder()
        flash.FlashRun(JOB, publisher=recorder).run(PAYLOAD, "board-1", enabled)
        return finished, statuses, recorder.events

    return go


def ndjson(*events):
    return "".join(json.dumps(e) + "\n" for e in events)


def test_success(run):
    seen = {}

    def agent(request):
        seen["url"] = str(request.url)
        seen["body"] = request.read()
        return httpx.Response(200, text=ndjson(
            {"type": "line", "text": "Info: ok"},
            {"type": "result", "ok": True, "aborted": False, "seconds": 3.2},
        ))

    finished, statuses, events = run(agent)
    assert seen["url"] == "http://agent.test/upload?stream=1"
    assert b"SOF" in seen["body"] and b'name="check"' not in seen["body"]
    assert statuses == [flash.PROCESSING]
    assert finished == {"status_id": flash.DONE, "error_message": None, "payload": {
        "flash_ok": True, "aborted": False, "seconds": 3.2, "log": "Info: ok"}}
    assert [e["type"] for e in events] == ["status", "line", "done"]
    assert events[-1] == {"type": "done", "status": "done", "flash_ok": True, "error_message": None}


def test_quartus_error(run):
    finished, _, events = run(lambda r: httpx.Response(200, text=ndjson(
        {"type": "line", "text": "Error (209053): Unexpected JTAG ID code"},
        {"type": "result", "ok": False, "aborted": False},
    )))
    assert finished["status_id"] == flash.FAILED and finished["payload"]["flash_ok"] is False
    assert finished["error_message"] == "Error (209053): Unexpected JTAG ID code"
    assert events[-1]["type"] == "done" and events[-1]["status"] == "failed"


def test_aborted(run):
    finished, _, events = run(lambda r: httpx.Response(200, text=ndjson({"type": "result", "ok": False, "aborted": True})))
    assert finished["status_id"] == flash.FAILED and finished["payload"]["aborted"] is True
    assert finished["error_message"] == "Прошивка прервана" and events[-1]["status"] == "aborted"


def test_board_busy(run):
    finished, _, events = run(lambda r: httpx.Response(409, json={"ok": False, "output": "Плата занята"}))
    assert finished["status_id"] == flash.FAILED and finished["error_message"] == "Плата занята"
    assert events[-2] == {"type": "line", "text": "Error: Плата занята"}


def test_agent_unreachable(run):
    def down(request):
        raise httpx.ConnectError("refused")

    finished, _, _ = run(down)
    assert finished["error_message"] == "Компьютер стенда недоступен"


def test_stream_cut_off(run):
    finished, _, _ = run(lambda r: httpx.Response(200, text=ndjson({"type": "line", "text": "Info"})))
    assert finished["status_id"] == flash.FAILED and "оборвалась" in finished["error_message"]


def test_disabled_board_is_not_flashed(run):
    called = []
    finished, statuses, _ = run(lambda r: called.append(r) or httpx.Response(200), enabled=False)
    assert called == [] and statuses == [] and finished["error_message"] == "Плата отключена"


def test_task_deletes_file_after_flash(monkeypatch, tmp_path):
    monkeypatch.setattr(storage, "FIRMWARE_DIR", tmp_path)
    (tmp_path / "abc.sof").write_bytes(b"SOF")
    monkeypatch.setattr(flash, "_load", lambda jid: (PAYLOAD, "board-1", True))
    monkeypatch.setattr(flash.FlashRun, "run", lambda self, *a: None)
    flash.run_flash(JOB)
    assert not (tmp_path / "abc.sof").exists()


def test_task_skips_replaced_job(monkeypatch):
    monkeypatch.setattr(flash, "_load", lambda jid: None)
    monkeypatch.setattr(flash.FlashRun, "run", lambda self, *a: pytest.fail("не должна запускаться"))
    flash.run_flash(JOB)


# ---------- перезапуск сервера прошивки ----------

class RestartConn:
    def __init__(self, rows):
        self.rows, self.queries = rows, []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.queries.append((sql, params))
        return self

    def fetchall(self):
        return self.rows


def test_restart_fails_interrupted_flashes(monkeypatch):
    """После перезапуска незавершённые прошивки сразу становятся ошибкой, файлы удаляются,
    браузер получает итог — студент может прошить заново."""
    conn = RestartConn([(JOB, "abc.sof")])
    published, deleted = {}, []
    monkeypatch.setattr(flash, "connect", lambda: conn)
    monkeypatch.setattr(flash, "delete_firmware", deleted.append)
    monkeypatch.setattr(flash, "EventPublisher", lambda job_id: published.setdefault(job_id, Recorder()))
    started = flash.STARTED_AT
    assert flash.fail_interrupted(started) == 1
    sql, params = conn.queries[0]
    assert "UPDATE jobs" in sql and params == (flash.FAILED, flash.RESTART_MESSAGE, flash.QUEUED, flash.PROCESSING, started)
    assert deleted == ["abc.sof"]
    done = published[JOB].events[-1]
    assert done["type"] == "done" and done["status"] == "failed" and done["error_message"] == flash.RESTART_MESSAGE


def test_restart_cleanup_only_on_flash_worker(monkeypatch):
    """board-worker тоже загружает модуль прошивки, но чужие прошивки при своём запуске не трогает."""
    calls = []
    monkeypatch.setattr(flash, "fail_interrupted", lambda before: calls.append(before) or 0)

    class Queue:
        def __init__(self, name):
            self.name = name

    def consumer(*names):
        return type("C", (), {"task_consumer": type("T", (), {"queues": [Queue(n) for n in names]})()})()

    flash._on_worker_ready(consumer("celery"))
    assert calls == []
    flash._on_worker_ready(consumer("flash"))
    assert calls == [flash.STARTED_AT]
    flash._on_worker_ready(object())  # непонятный отправитель — ничего не делать
    assert len(calls) == 1

