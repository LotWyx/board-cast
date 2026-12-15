import pytest

from app.routes import board_dialog


@pytest.fixture(autouse=True)
def camera_commands(monkeypatch):
    """Команды камере (/camera/start и /camera/stop) не уходят в сеть, а записываются."""
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(board_dialog, "send_camera_commands", lambda commands: sent.extend(commands))
    return sent
