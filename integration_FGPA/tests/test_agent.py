"""Тесты агента без Quartus: quartus_pgm подменяется shell-скриптом (нужен Linux/macOS).

Запуск из integration_FGPA: python -m pytest tests
"""
import json
import stat
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import main  # noqa: E402

AUTH = {"Authorization": "Bearer test-token"}

FAKE_PGM = """#!/bin/sh
if [ "$1" = "-l" ]; then echo "1) USB-Blaster [USB-0]"; exit 0; fi
f=$(echo "$6" | sed 's/^p;//')
echo "Info: Running Quartus Prime Programmer"
if grep -q FAIL "$f"; then echo "Error (209053): Unexpected JTAG ID code"; exit 2; fi
echo "Info (209011): Successfully performed operation(s)"
"""


def executable(path: Path, text: str) -> Path:
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "AGENT_TOKEN", "test-token")
    monkeypatch.setattr(main, "QUARTUS", str(executable(tmp_path / "quartus_pgm", FAKE_PGM)))
    return TestClient(main.app)


def upload(client, content=b"design", stream=False, name="lab1.sof"):
    return client.post(
        "/upload" + ("?stream=1" if stream else ""),
        headers=AUTH,
        files={"file": (name, content)},
        data={"board_id": "7"},
    )


def test_requires_token(client):
    assert client.post("/upload", files={"file": ("a.sof", b"x")}).status_code == 401
    assert client.get("/check").status_code == 401


def test_no_auto_checks(client):
    assert client.get("/checks", headers=AUTH).status_code == 404


def test_flash_success(client):
    r = upload(client)
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True and "check" not in body
    assert "Successfully performed" in body["output"]
    assert client.get("/status", headers=AUTH).json()["busy"] is False


def test_flash_failure(client):
    r = upload(client, content=b"FAIL")
    assert r.status_code == 500 and r.json()["ok"] is False


def test_stream_sends_lines_then_result(client):
    r = upload(client, stream=True)
    events = [json.loads(line) for line in r.text.splitlines()]
    assert [e["type"] for e in events] == ["line", "line", "result"]
    assert [e["text"] for e in events[:2]] == ["Info: Running Quartus Prime Programmer", "Info (209011): Successfully performed operation(s)"]
    assert events[-1]["ok"] is True


def test_rejects_wrong_file(client):
    assert upload(client, name="lab1.exe").status_code == 400
    assert upload(client, content=b"").status_code == 400


def test_snapshot_without_camera(client):
    assert client.get("/snapshot", headers=AUTH).status_code == 404
