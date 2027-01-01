"""Тесты агента без Quartus: quartus_pgm подменяется shell-скриптом (нужен Linux/macOS).

Запуск из integration_FGPA: python -m pytest tests
"""
import json
import os
import re
import stat
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import main  # noqa: E402

AUTH = {"Authorization": "Bearer test-token"}

FAKE_PGM = """#!/bin/sh
if [ "$1" = "-l" ]; then echo "1) USB-Blaster [USB-0]"; exit 0; fi
if [ "$3" = "-a" ]; then
  echo "Info: Command: quartus_pgm -c $2 -a"
  if [ -n "$BOARD_OFF" ]; then echo "Error (213019): Can't scan JTAG chain. Error code 89."; exit 3; fi
  echo "1) $2"; echo "  020F30DD   EP3C25/EP4CE22"; exit 0
fi
[ -n "$CABLE_LOG" ] && echo "$2" >> "$CABLE_LOG"
f=$(echo "$6" | sed 's/^p;//')
echo "Info: Running Quartus Prime Programmer"
if grep -q FAIL "$f"; then echo "Error (209053): Unexpected JTAG ID code"; exit 2; fi
echo "Info (209011): Successfully performed operation(s)"
"""

# два USB-Blaster на одном компьютере
TWO_CABLES = FAKE_PGM.replace('echo "1) USB-Blaster [USB-0]"', 'printf "1) USB-Blaster [1-1]\\n2) USB-Blaster [1-2]\\n"')


def executable(path: Path, text: str) -> Path:
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return path


def make_stand(no, token=None, cable="", camera=None):
    stand = main.Stand(no, cable, camera)
    stand.token = token
    return stand


@pytest.fixture
def stand(tmp_path, monkeypatch):
    """Один стенд (как после установки): ключ test-token, камеры нет, настройки — во временной папке."""
    monkeypatch.setattr(main, "QUARTUS", str(executable(tmp_path / "quartus_pgm", FAKE_PGM)))
    monkeypatch.setattr(main, "AGENT_TOKEN_FILE", tmp_path / "agent-token")
    monkeypatch.setattr(main, "STANDS_FILE", tmp_path / "stands.json")
    monkeypatch.setattr(main, "AGENT_CONFIG", "")
    monkeypatch.setattr(main, "list_cameras", lambda: [])
    one = make_stand(1, "test-token")
    monkeypatch.setattr(main, "stands", {1: one})
    return one


@pytest.fixture
def client(stand):
    return TestClient(main.app)


def local_client():
    """Браузер на этом компьютере: страница агента."""
    return TestClient(main.app, base_url="http://localhost:9000", client=("127.0.0.1", 50000))


PAGE = {"X-Agent-Page": "1"}


# ---------- Поддельная камера (OpenCV не нужен) ----------

JPEG = b"\xff\xd8fake-jpeg\xff\xd9"


class FakeDevice:
    """Что «видит» поддельный cv2: открывается ли камера и отдаёт ли кадры."""
    opens = True
    grabs = True
    opened = 0
    calls: list = []    # cap.set(свойство, значение) по порядку


class FakeImage:
    def __init__(self, h, w):
        self.shape = (h, w, 3)


encoded: list[tuple[tuple, int]] = []   # (shape, quality) каждого кодирования


def fake_imencode(ext, img, params):
    encoded.append((img.shape, params[1]))
    return True, SimpleNamespace(tobytes=lambda: JPEG)


class FakeCapture:
    def __init__(self, src, backend):
        FakeDevice.opened += 1
        self.props = {}

    def isOpened(self):
        return FakeDevice.opens

    def set(self, prop, value):
        self.props[prop] = value
        FakeDevice.calls.append((prop, value))
        return True

    def get(self, prop):
        return self.props.get(prop, 0.0)

    def grab(self):
        time.sleep(0.01)
        return FakeDevice.grabs

    def retrieve(self):
        return True, FakeImage(720, 1280)

    def release(self):
        pass


fake_cv2 = SimpleNamespace(
    CAP_DSHOW=700, CAP_ANY=0, CAP_PROP_FOURCC=6, CAP_PROP_FRAME_WIDTH=3, CAP_PROP_FRAME_HEIGHT=4,
    CAP_PROP_BUFFERSIZE=38, CAP_PROP_FPS=5, IMWRITE_JPEG_QUALITY=1,
    VideoCapture=FakeCapture, VideoWriter=SimpleNamespace(fourcc=lambda *c: int.from_bytes("".join(c).encode(), "little")),
    imencode=fake_imencode, INTER_AREA=3,
    resize=lambda img, size, interpolation=None: FakeImage(size[1], size[0]),
)


steady: list = []   # для каких камер агент выключал снижение частоты в темноте


@pytest.fixture
def cam(client, stand, monkeypatch):
    FakeDevice.opens, FakeDevice.grabs, FakeDevice.opened, FakeDevice.calls = True, True, 0, []
    monkeypatch.setattr(main, "cv2", fake_cv2)
    monkeypatch.setattr(main, "CAMERA_FPS", 50.0)
    monkeypatch.setattr(main, "CAMERA_STALL_SECONDS", 0.3)
    monkeypatch.setattr(main, "CAMERA_RETRY_SECONDS", 0.2)
    monkeypatch.setattr(main, "FIRST_FRAME_SECONDS", 1)
    steady.clear()
    monkeypatch.setattr(main, "keep_frame_rate", steady.append)   # настоящую камеру не трогаем
    camera = main.CameraStream(0)
    stand.camera = camera
    yield camera
    camera.stop()


def parts(body: bytes) -> list[tuple[dict, bytes]]:
    """Разбирает multipart/x-mixed-replace на (заголовки, тело)."""
    result = []
    for chunk in body.split(b"--frame\r\n")[1:]:
        head, _, rest = chunk.partition(b"\r\n\r\n")
        headers = dict(line.split(": ", 1) for line in head.decode().split("\r\n"))
        result.append((headers, rest[: int(headers["Content-Length"])]))
    return result


def stop_later(camera, seconds=0.4):
    threading.Timer(seconds, camera.stop).start()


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


def test_flash_refuses_when_several_cables(client, tmp_path, monkeypatch):
    # два USB-Blaster и программатор стенда не выбран — неизвестно, какая плата этого стенда
    monkeypatch.setattr(main, "QUARTUS", str(executable(tmp_path / "two_pgm", TWO_CABLES)))
    r = upload(client)
    assert r.status_code == 503 and "странице агента" in r.json()["output"] and "[1-2]" in r.json()["output"]


@pytest.mark.parametrize("cable,ok,says", [
    ("", False, "несколько программаторов"),      # кабелей два, свой не выбран — неизвестно, какой наш
    ("USB-Blaster [1-2]", True, None),
    ("2", True, None),                             # номер из quartus_pgm -l тоже годится
    ("USB-Blaster [9-9]", False, "не подключён"),  # плату с этим кабелем отключили
])
def test_check_requires_own_cable(client, stand, tmp_path, monkeypatch, cable, ok, says):
    monkeypatch.setattr(main, "QUARTUS", str(executable(tmp_path / "two_pgm", TWO_CABLES)))
    stand.cable = cable
    body = client.get("/check", headers=AUTH).json()
    assert body["ok"] is ok
    if says:
        assert says in body["output"]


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
    assert client.get("/video", headers=AUTH).status_code == 404
    assert client.get("/check", headers=AUTH).json()["camera"] is None


def test_video_requires_token(cam):
    assert TestClient(main.app).get("/video").status_code == 401
    assert not cam.running   # без токена камера не включается


def test_camera_asks_mjpeg_30fps_and_reports_mode(client, cam):
    """MJPG — и до, и после смены разрешения (DirectShow сбрасывает его на YUY2 ≈ 10 кадров/с), 30 кадров/с."""
    assert client.get("/snapshot", headers=AUTH).status_code == 200
    props = [p for p, _ in FakeDevice.calls]
    assert props.index(6) < props.index(3) < props.index(4) < len(props) - 1 - props[::-1].index(6)
    assert (5, 50.0) in FakeDevice.calls   # CAMERA_FPS в тесте — 50, просим не меньше 30
    assert cam.state()["mode"] == "1280×720 MJPG 50 кадр/с"


def test_local_page_watches_video_without_token(cam, monkeypatch):
    """Предпросмотр на странице агента — тот же MJPEG-поток, но только с этого компьютера."""
    monkeypatch.setattr(main, "LOCAL_UI", True)
    stop_later(cam)
    r = local_client().get("/video?fps=10")
    assert r.status_code == 200 and b"image/jpeg" in r.content
    assert TestClient(main.app, client=("10.0.0.5", 50000)).get("/video").status_code == 401


def test_video_streams_new_frames_with_timestamps(client, cam):
    stop_later(cam)   # «отключились от платы» — поток заканчивается
    r = client.get("/video?fps=20", headers=AUTH)
    assert r.status_code == 200 and r.headers["content-type"].startswith("multipart/x-mixed-replace")
    got = parts(r.content)
    frames, last = got[:-1], got[-1]
    assert len(frames) >= 2 and all(body == JPEG for _, body in frames)
    stamps = [int(h["X-Timestamp"]) for h, _ in frames]
    assert stamps == sorted(stamps) and abs(stamps[-1] / 1000 - time.time()) < 5
    # ограничение fps: 20 кадров/с за ~0.4 с — не больше ~10 кадров (камера даёт 50)
    assert len(frames) <= 12
    assert last[0]["Content-Type"] == "application/json"
    assert json.loads(last[1]) == {"error": "Камера выключена"}


def test_snapshot_turns_camera_on(client, cam):
    r = client.get("/snapshot", headers=AUTH)
    assert r.status_code == 200 and r.content == JPEG and cam.running
    assert client.get("/check", headers=AUTH).json()["camera"] is True
    assert steady == [0]   # при открытии камере запрещено снижать частоту в темноте


def test_camera_that_does_not_open(client, cam):
    FakeDevice.opens = False
    r = client.get("/snapshot", headers=AUTH)
    assert r.status_code == 503 and "Не удалось открыть камеру" in r.json()["output"]
    r = client.get("/video", headers=AUTH)
    assert r.status_code == 503 and "Не удалось открыть камеру" in r.json()["detail"]
    check = client.get("/check", headers=AUTH).json()
    assert check["camera"] is False and "Не удалось открыть камеру" in check["camera_state"]["error"]
    # камеру подключили — агент сам открывает её снова
    FakeDevice.opens = True
    deadline = time.monotonic() + 2
    while cam.image is None and time.monotonic() < deadline:
        time.sleep(0.05)
    assert client.get("/snapshot", headers=AUTH).status_code == 200


def test_camera_unplugged_during_stream(client, cam):
    threading.Timer(0.3, lambda: setattr(FakeDevice, "grabs", False)).start()
    r = client.get("/video", headers=AUTH)
    *frames, last = parts(r.content)
    assert frames and json.loads(last[1])["error"].startswith("Камера перестала передавать изображение")
    assert cam.running   # агент пытается открыть камеру заново
    FakeDevice.grabs = True
    time.sleep(0.4)
    assert client.get("/snapshot", headers=AUTH).status_code == 200


def test_camera_follows_board_session(client, cam, monkeypatch):
    r = client.post("/camera/start", headers=AUTH).json()
    assert r["session"] and r["running"] and cam.wanted()
    time.sleep(0.2)
    assert client.get("/check", headers=AUTH).json()["camera"] is True
    r = client.post("/camera/stop", headers=AUTH).json()
    assert not r["session"] and not r["running"] and not cam.wanted()
    assert client.post("/camera/start").status_code == 401


def test_encodes_every_second_frame_of_30fps_camera(cam, monkeypatch):
    """Камера 30 кадров/с с дрожанием, CAMERA_FPS=15 — кодируется каждый второй кадр, а не третий."""
    start = time.monotonic()
    ticks = iter(range(10_000))

    def grab(self):
        n = next(ticks)
        # кадры каждые 33.3 мс, чётные приходят на 0.5 мс раньше
        target = start + n / 30 - (0.0005 if n % 2 == 0 else 0)
        time.sleep(max(0.0, target - time.monotonic()))
        return True
    monkeypatch.setattr(FakeCapture, "grab", grab)
    monkeypatch.setattr(main, "CAMERA_FPS", 15.0)
    cam.start()
    time.sleep(0.3)
    first = cam.frame_id
    time.sleep(1.0)
    assert 13 <= cam.frame_id - first <= 16


def test_video_size_and_quality_chosen_by_viewer(cam):
    """width уменьшает кадр с сохранением пропорций, quality уходит в JPEG; одинаковые
    настройки кодируются один раз на кадр, кадры без зрителей не кодируются."""
    cam.start()
    deadline = time.monotonic() + 1
    while cam.image is None and time.monotonic() < deadline:
        time.sleep(0.01)
    encoded.clear()
    time.sleep(0.2)
    assert encoded == []        # никто не смотрит — кодировать нечего
    cam.stop()                  # дальше кадр не меняется
    cam.image, cam.frame_id = FakeImage(720, 1280), 99
    first, second = cam.jpeg(640, 50), cam.jpeg(640, 50)
    assert first == second and first[1] == 99
    assert encoded == [((360, 640, 3), 50)]   # закодирован один раз на двоих
    cam.jpeg(4000, None)        # шире кадра — не увеличиваем, качество по умолчанию
    assert encoded[-1] == ((720, 1280, 3), main.CAMERA_QUALITY)


def test_video_params_validated(client, cam):
    for query in ("width=100", "quality=10", "quality=99", "fps=0", "fps=61"):
        assert client.get(f"/video?{query}", headers=AUTH).status_code == 422, query


def test_camera_stops_when_nobody_watches(cam, monkeypatch):
    monkeypatch.setattr(main, "CAMERA_IDLE_SECONDS", 0.2)
    cam.touch()
    assert cam.wanted() and cam.running
    time.sleep(0.3)
    assert not cam.wanted()


# ---------- Привязка к серверу по коду ----------

TOKEN = "k" * 43


@pytest.fixture
def unpaired(stand, tmp_path, monkeypatch):
    """Стенд без ключа: показан код привязки."""
    monkeypatch.setattr(main, "PAIR_FAIL_DELAY", 0)
    stand.token_file = tmp_path / "data" / "agent-token"
    stand.token = None
    stand.load_token()
    return TestClient(main.app)


def test_unpaired_agent_shows_code_and_refuses_requests(capsys, stand, unpaired):
    assert re.fullmatch(r"\d{6}", stand.pair_code)
    assert f"{stand.pair_code[:3]} {stand.pair_code[3:]}" in capsys.readouterr().out
    assert unpaired.get("/check").status_code == 401


def test_pair_saves_token(stand, unpaired):
    r = unpaired.post("/pair", json={"code": f"{stand.pair_code[:3]} {stand.pair_code[3:]}", "token": TOKEN})
    assert r.status_code == 200 and r.json()["ok"]
    assert stand.token == TOKEN and stand.pair_code is None
    assert stand.token_file.read_text().strip() == TOKEN
    assert oct(stand.token_file.stat().st_mode & 0o777) == "0o600"
    assert unpaired.get("/status", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 200
    # второй раз — нельзя: ключ уже есть
    assert unpaired.post("/pair", json={"code": "000000", "token": "x" * 43}).status_code == 409
    assert stand.token == TOKEN


def test_saved_token_loaded_on_start(stand, unpaired):
    stand.token_file.parent.mkdir(parents=True, exist_ok=True)
    stand.token_file.write_text(TOKEN + "\n")
    stand.token = None
    stand.load_token()
    assert stand.token == TOKEN


def test_wrong_code_changes_after_attempts(stand, unpaired):
    first = stand.pair_code
    wrong = f"{(int(first) + 1) % 10**6:06d}"
    for _ in range(main.PAIR_ATTEMPTS - 1):
        r = unpaired.post("/pair", json={"code": wrong, "token": TOKEN})
        assert r.status_code == 403 and stand.pair_code == first
    r = unpaired.post("/pair", json={"code": wrong, "token": TOKEN})
    assert r.status_code == 403 and "новый код" in r.json()["output"]
    assert stand.pair_failures == 0 and stand.token is None
    assert not stand.token_file.exists()


def test_pair_rejects_bad_token(stand, unpaired):
    assert unpaired.post("/pair", json={"code": stand.pair_code, "token": "short"}).status_code == 422
    assert stand.token is None


def test_token_from_env_disables_pairing(client, stand):
    stand.fixed_token = "test-token"
    assert client.post("/pair", json={"code": "000000", "token": TOKEN}).status_code == 409
    assert stand.token == "test-token"


# ---------- Вывод quartus_pgm по строке ----------

SLOW_PGM = """#!/bin/sh
if [ -t 1 ]; then echo "stdout: терминал"; else echo "stdout: файл"; fi
echo "Info: первая строка"
sleep 0.6
printf '\\033[32mInfo (209011): Successfully performed operation(s)\\033[0m\\n'
"""


def _streamed(tmp_path, monkeypatch):
    """Строки в том порядке и в то время, когда их отдал run_streaming."""
    pgm = executable(tmp_path / "slow_pgm", SLOW_PGM)
    seen = []
    t0 = time.monotonic()
    code, out, timed_out = main.run_streaming(
        [str(pgm)], tmp_path, lambda line: seen.append((line, time.monotonic() - t0)), 10)
    return code, out, timed_out, seen


def test_pty_lines_arrive_while_running(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "QUARTUS_PTY", True)
    code, out, timed_out, seen = _streamed(tmp_path, monkeypatch)
    lines = [line for line, _ in seen]
    assert code == 0 and not timed_out
    assert lines == ["stdout: терминал", "Info: первая строка", "Info (209011): Successfully performed operation(s)"]
    assert seen[1][1] < 0.5 < seen[2][1]   # первая строка пришла до конца работы, а не пачкой в конце
    assert "\x1b" not in out and "\r" not in out


def test_file_fallback_still_works(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "QUARTUS_PTY", False)
    code, _, _, seen = _streamed(tmp_path, monkeypatch)
    assert code == 0 and seen[0][0] == "stdout: файл" and seen[-1][0].startswith("Info (209011)")


def test_pty_timeout_kills_process(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "QUARTUS_PTY", True)
    pgm = executable(tmp_path / "hang", "#!/bin/sh\necho start\nsleep 30\n")
    t0 = time.monotonic()
    _, out, timed_out = main.run_streaming([str(pgm)], tmp_path, lambda line: None, 0.5)
    assert timed_out and out == "start" and time.monotonic() - t0 < 5


def test_pty_child_keeping_terminal_does_not_hang(tmp_path, monkeypatch):
    """Дочерний процесс (как jtagd) унаследовал терминал и живёт дальше — не ждём его."""
    monkeypatch.setattr(main, "QUARTUS_PTY", True)
    pgm = executable(tmp_path / "spawner", "#!/bin/sh\n(sleep 5) &\necho done\n")
    t0 = time.monotonic()
    code, out, _ = main.run_streaming([str(pgm)], tmp_path, lambda line: None, 10)
    assert code == 0 and out == "done" and time.monotonic() - t0 < 2


@pytest.mark.parametrize("port,name", [("9000", "agent-token"), ("9001", "agent-token-9001")])
def test_token_file_per_port(tmp_path, port, name):
    """У каждого агента на компьютере свой файл ключа — по порту."""
    import subprocess
    env = {**os.environ, "AGENT_PORT": port, "AGENT_DATA_DIR": str(tmp_path)}
    env.pop("AGENT_TOKEN_FILE", None)
    out = subprocess.run(
        [sys.executable, "-c", "import main; print(main.AGENT_TOKEN_FILE)"],
        cwd=Path(main.__file__).parent, env=env, capture_output=True, text=True, check=True,
    ).stdout.strip()
    assert Path(out) == tmp_path / name


# ---------- Установщик для Windows: файл настроек, журнал, страница с кодом ----------

def test_env_file_settings(tmp_path, monkeypatch):
    """agent.env: KEY=VALUE, комментарии, кавычки, BOM; переменная окружения важнее файла."""
    cfg = tmp_path / "agent.env"
    cfg.write_text(
        "\ufeff# настройки\nAGENT_PORT=9001\nQUARTUS_PGM=C:\\intelFPGA\\21.1\\qprogrammer\\bin64\\quartus_pgm.exe\n"
        'CABLE="USB-Blaster [USB-0]"\n\nnot a setting\nCAMERA_INDEX=0\n',
        encoding="utf-8",
    )
    for key in ("AGENT_PORT", "QUARTUS_PGM", "CABLE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("CAMERA_INDEX", "off")
    main.load_env_file(cfg)
    main.load_env_file(tmp_path / "missing.env")   # файла нет — ничего не делает
    assert os.environ["AGENT_PORT"] == "9001"
    assert os.environ["QUARTUS_PGM"] == r"C:\intelFPGA\21.1\qprogrammer\bin64\quartus_pgm.exe"
    assert os.environ["CABLE"] == "USB-Blaster [USB-0]"
    assert os.environ["CAMERA_INDEX"] == "off"


def test_agent_reads_config_file(tmp_path):
    """AGENT_CONFIG читается до остальных настроек: от порта зависит имя файла ключа."""
    import subprocess
    (tmp_path / "agent.env").write_text("AGENT_PORT=9002\nCABLE=USB-Blaster [USB-1]\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in ("AGENT_PORT", "CABLE", "AGENT_TOKEN_FILE")}
    env |= {"AGENT_DATA_DIR": str(tmp_path), "AGENT_CONFIG": str(tmp_path / "agent.env")}
    out = subprocess.run(
        [sys.executable, "-c", "import main; print(main.PORT, main.CABLE, main.AGENT_TOKEN_FILE.name, sep='|')"],
        cwd=Path(main.__file__).parent, env=env, capture_output=True, text=True, check=True,
    ).stdout.strip()
    assert out == "9002|USB-Blaster [USB-1]|agent-token-9002"


def test_windowed_exe_logs_to_file(tmp_path, monkeypatch):
    """Без консоли вывод идёт в agent-<порт>.log; слишком большой журнал начинается заново."""
    monkeypatch.setattr(main, "AGENT_DATA_DIR", tmp_path)
    monkeypatch.setattr(main, "LOG_LIMIT", 10)
    log = tmp_path / f"agent-{main.PORT}.log"
    log.write_text("старый журнал, длиннее лимита\n", encoding="utf-8")
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    main.log_to_file()
    try:
        print("строка агента")
    finally:
        sys.stdout.close()
    text = log.read_text(encoding="utf-8")
    assert "старый журнал" not in text and "агент запущен" in text and "строка агента" in text


@pytest.mark.parametrize("token,opened", [(None, True), ("k" * 43, False)])
def test_open_shows_pair_page_only_when_unpaired(stand, tmp_path, monkeypatch, token, opened):
    """--open: страница с кодом открывается, только пока агент не привязан."""
    urls = []

    class NowTimer:
        def __init__(self, _delay, fn, args):
            self.fn, self.args = fn, args

        def start(self):
            self.fn(*self.args)

    stand.token = stand.fixed_token = token
    monkeypatch.setattr(main, "OPEN_PAGE", True)
    monkeypatch.setattr(main, "LOCAL_UI", True)
    monkeypatch.setattr(main.threading, "Timer", NowTimer)
    monkeypatch.setattr(main.webbrowser, "open", urls.append)
    with TestClient(main.app):
        pass
    assert urls == ([f"http://localhost:{main.PORT}/"] if opened else [])


def test_local_page_static_files(stand, monkeypatch):
    """Шрифт и логотип страницы — только с этого компьютера и только из папки static."""
    monkeypatch.setattr(main, "LOCAL_UI", True)
    local = local_client()
    remote = TestClient(main.app, client=("10.0.0.5", 50000))
    r = local.get("/static/tpu-mark.svg")
    assert r.status_code == 200 and r.content.startswith(b"<")
    assert local.get("/static/manrope-cyrillic-700-normal.woff2").status_code == 200
    assert remote.get("/static/tpu-mark.svg").status_code == 404
    for bad in ("..%2Fmain.py", "%2E%2E%2Fmain.py", ".hidden", "missing.svg"):
        assert local.get(f"/static/{bad}").status_code == 404
    assert local.get("/").status_code == 200 and remote.get("/").status_code == 404


def test_local_page_gets_agent_address(stand, monkeypatch):
    """Страница показывает, какой адрес агента вводить на сайте."""
    monkeypatch.setattr(main, "LOCAL_UI", True)
    monkeypatch.setattr(main, "lan_addresses", lambda: ["192.168.0.103"])
    j = local_client().get("/pair").json()
    assert j["port"] == main.PORT and j["addresses"] == ["192.168.0.103"] and j["path"] == ""
    j = local_client().get("/api/state", headers=PAGE).json()
    assert j["addresses"] == ["192.168.0.103"] and [s["path"] for s in j["stands"]] == [""]


def test_lan_addresses_skip_loopback():
    assert all(not ip.startswith("127.") for ip in main.lan_addresses())


# ---------- Проверка: отвечает ли сама ПЛИС ----------

def test_check_finds_fpga(client):
    j = client.get("/check", headers=AUTH).json()
    assert j["ok"] and j["devices"] == [{"id": "020F30DD", "name": "EP3C25/EP4CE22"}]


def test_check_board_without_power(client, monkeypatch):
    """Встроенный USB-Blaster виден и без питания платы — но ПЛИС не отвечает: стенд не готов."""
    monkeypatch.setenv("BOARD_OFF", "1")
    j = client.get("/check", headers=AUTH).json()
    assert not j["ok"] and j["cables"] == ["USB-Blaster [USB-0]"] and j["devices"] == []
    assert j["output"].startswith("Программатор подключён, но плата не отвечает")


def test_check_does_not_touch_jtag_while_flashing(client, stand):
    """Во время прошивки цепочку не опрашиваем: проверка не должна мешать quartus_pgm."""
    stand.lock.acquire()
    try:
        j = client.get("/check", headers=AUTH).json()
    finally:
        stand.lock.release()
    assert j["ok"] and j["devices"] is None


def test_check_notices_swapped_cables(client, stand):
    """При настройке на кабеле отвечала другая ПЛИС — значит, программаторы поменялись местами."""
    stand.jtag = ["02B020DD"]
    j = client.get("/check", headers=AUTH).json()
    assert not j["ok"] and "не та плата" in j["output"]
    stand.jtag = ["020F30DD"]
    assert client.get("/check", headers=AUTH).json()["ok"]


# ---------- Несколько стендов на одном компьютере ----------

T2 = {"Authorization": "Bearer second-token"}


@pytest.fixture
def two(stand, tmp_path, monkeypatch):
    """Две платы (два USB-Blaster) на одном компьютере: стенд 1 — корень адреса, стенд 2 — /2."""
    monkeypatch.setattr(main, "QUARTUS", str(executable(tmp_path / "two_pgm", TWO_CABLES)))
    stand.cable = "USB-Blaster [1-1]"
    second = make_stand(2, "second-token", "USB-Blaster [1-2]")
    main.stands[2] = second
    return second


def test_second_stand_has_own_address_and_key(client, two):
    assert client.get("/2/check", headers=T2).json()["ok"]
    assert client.get("/2/check", headers=AUTH).status_code == 401   # ключ стенда 1 не подходит
    assert client.get("/check", headers=T2).status_code == 401
    assert client.get("/3/check", headers=T2).status_code == 404
    assert two.token_file.name == "agent-token-2"


def test_each_stand_flashes_through_own_cable(client, two, tmp_path, monkeypatch):
    log = tmp_path / "cables.log"
    monkeypatch.setenv("CABLE_LOG", str(log))
    r = client.post("/2/upload", headers=T2, files={"file": ("a.sof", b"design")})
    assert r.status_code == 200 and r.json()["ok"]
    assert upload(client).json()["ok"]
    assert log.read_text().split("\n")[:2] == ["USB-Blaster [1-2]", "USB-Blaster [1-1]"]


def test_stands_flash_at_the_same_time(client, two):
    """Прошивка одного стенда не занимает другой."""
    main.stands[1].lock.acquire()
    try:
        assert client.get("/status", headers=AUTH).json()["busy"] is True
        assert client.get("/2/status", headers=T2).json()["busy"] is False
        assert client.post("/2/upload", headers=T2, files={"file": ("a.sof", b"x")}).json()["ok"]
    finally:
        main.stands[1].lock.release()


def test_several_stands_need_own_cable(client, two):
    two.cable = ""
    j = client.get("/2/check", headers=T2).json()
    assert not j["ok"] and "не выбран программатор" in j["output"]


def test_second_stand_pairs_separately(client, two, monkeypatch):
    monkeypatch.setattr(main, "PAIR_FAIL_DELAY", 0)
    two.token = None
    two.load_token()
    r = client.post("/2/pair", json={"code": two.pair_code, "token": TOKEN})
    assert r.status_code == 200 and two.token == TOKEN and main.stands[1].token == "test-token"
    assert two.token_file.read_text().strip() == TOKEN


# ---------- Страница агента: настройка стендов ----------

CAMS = [
    {"index": 0, "name": "USB Camera", "path": r"\\?\usb#vid_0c45&pid_6366&mi_00#7&aaa#{guid}"},
    {"index": 1, "name": "USB Camera", "path": r"\\?\usb#vid_0c45&pid_6366&mi_00#7&bbb#{guid}"},
    {"index": 2, "name": "HD Webcam", "path": r"\\?\usb#vid_046d&pid_0825&mi_00#7&ccc#{guid}"},
]


@pytest.fixture
def page(stand, tmp_path, monkeypatch):
    monkeypatch.setattr(main, "LOCAL_UI", True)
    monkeypatch.setattr(main, "QUARTUS", str(executable(tmp_path / "two_pgm", TWO_CABLES)))
    monkeypatch.setattr(main, "list_cameras", lambda: [dict(c) for c in CAMS])
    stand.camera = main.CameraStream(None)
    return local_client()


def test_page_api_only_from_agent_page(page, monkeypatch):
    assert page.get("/api/state").status_code == 403            # нет заголовка страницы агента
    assert page.get("/api/state", headers=PAGE).status_code == 200
    remote = TestClient(main.app, base_url="http://localhost:9000", client=("10.0.0.5", 50000))
    assert remote.get("/api/state", headers=PAGE).status_code == 404
    # чужой сайт, чьё имя указывает на 127.0.0.1 (DNS rebinding): Host не localhost
    rebind = TestClient(main.app, base_url="http://evil.example:9000", client=("127.0.0.1", 50000))
    assert rebind.get("/api/state", headers=PAGE).status_code == 404
    assert rebind.get("/").status_code == 404
    assert page.post("/api/stands").status_code == 403
    assert page.post("/flash", files={"file": ("a.sof", b"x")}).status_code == 403


def test_devices_list_cameras_by_name_and_cables_with_fpga(page):
    j = page.get("/api/devices", headers=PAGE).json()
    assert [c["label"] for c in j["cameras"]] == ["USB Camera №1", "USB Camera №2", "HD Webcam"]
    assert [c["name"] for c in j["cables"]] == ["USB-Blaster [1-1]", "USB-Blaster [1-2]"]
    assert j["cables"][0]["devices"] == [{"id": "020F30DD", "name": "EP3C25/EP4CE22"}]


def test_add_configure_and_delete_stand(page, stand):
    r = page.post("/api/stands", headers=PAGE)
    second = r.json()
    # стенду 1 достаётся первый программатор, новому — первый свободный и первая свободная камера
    assert second["no"] == 2 and second["path"] == "/2" and re.fullmatch(r"\d{6}", second["code"])
    assert stand.cable == "USB-Blaster [1-1]" and second["cable"] == "USB-Blaster [1-2]"
    assert second["camera"] == {"name": "USB Camera", "path": CAMS[0]["path"]}
    assert second["jtag"] == ["020F30DD"] and stand.jtag == ["020F30DD"]   # какие ПЛИС на кабелях — запомнены

    r = page.patch("/api/stands/1", headers=PAGE, json={"cable": "USB-Blaster [1-2]"})
    assert r.status_code == 409 and "стенда 2" in r.json()["output"]
    r = page.patch("/api/stands/1", headers=PAGE, json={"camera": {"name": "USB Camera", "path": CAMS[0]["path"]}})
    assert r.status_code == 409
    r = page.patch("/api/stands/1", headers=PAGE, json={"camera": {"name": "HD Webcam", "path": CAMS[2]["path"]}})
    assert r.status_code == 200 and r.json()["jtag"] == ["020F30DD"]   # запомнили при добавлении стенда 2
    r = page.patch("/api/stands/1", headers=PAGE, json={"cable": ""})
    assert r.status_code == 422                               # стендов два — нужен свой программатор
    r = page.patch("/api/stands/2", headers=PAGE, json={"cable": "USB-Blaster [1-2]", "camera": None})
    assert r.json()["jtag"] == ["020F30DD"] and r.json()["camera"] is None

    saved = json.loads(main.STANDS_FILE.read_text(encoding="utf-8"))
    assert [(s["no"], s["cable"]) for s in saved["stands"]] == [(1, "USB-Blaster [1-1]"), (2, "USB-Blaster [1-2]")]
    assert saved["stands"][0]["camera"]["name"] == "HD Webcam"

    # после перезапуска агента — те же стенды
    main.load_stands()
    assert sorted(main.stands) == [1, 2] and main.stands[2].jtag == ["020F30DD"]
    assert main.stands[1].camera.spec["path"] == CAMS[2]["path"]

    main.stands[2].token_file.write_text("old-key\n")
    assert page.delete("/api/stands/1", headers=PAGE).status_code == 409
    assert page.delete("/api/stands/2", headers=PAGE).json()["ok"]
    assert sorted(main.stands) == [1]
    assert not (main.AGENT_TOKEN_FILE.parent / "agent-token-2").exists()


def test_unpair_from_page(page, stand, tmp_path):
    stand.token_file.write_text("test-token\n")
    j = page.post("/api/stands/1/unpair", headers=PAGE).json()
    assert not j["paired"] and re.fullmatch(r"\d{6}", j["code"]) and not stand.token_file.exists()
    assert TestClient(main.app).get("/check", headers=AUTH).status_code == 401
    stand.fixed_token = stand.token = "test-token"
    assert page.post("/api/stands/1/unpair", headers=PAGE).status_code == 409


def test_camera_found_by_port_then_by_name(stand, monkeypatch):
    monkeypatch.setattr(main, "list_cameras", lambda: [dict(c) for c in CAMS])
    monkeypatch.setattr(main.sys, "platform", "win32")
    assert main.resolve_camera({"name": "HD Webcam", "path": CAMS[2]["path"]}) == (2, None)
    # камеру переткнули в другой порт — находим по названию
    assert main.resolve_camera({"name": "HD Webcam", "path": "usb#other-port"}) == (2, None)
    # одинаковое название, но эта камера выбрана у другого стенда — её не берём
    stand.camera = main.CameraStream({"name": "USB Camera", "path": CAMS[0]["path"]})
    other = {"name": "USB Camera", "path": "usb#gone"}
    assert main.resolve_camera(other) == (1, None)
    assert main.resolve_camera(other, exclude={1})[0] is None
    src, error = main.resolve_camera({"name": "Logitech C920", "path": "usb#gone"})
    assert src is None and "«Logitech C920» не подключена" in error
    assert main.resolve_camera({"index": "/dev/video2"}) == ("/dev/video2", None)


def test_old_camera_index_matches_linux_device():
    assert main.spec_matches({"index": 2}, {"index": "/dev/video2", "name": "cam", "path": "/dev/v4l/by-path/x"})
    assert not main.spec_matches({"index": 0}, {"index": "/dev/video2", "name": "cam", "path": "x"})
    assert main.spec_matches({"name": "a", "path": "USB#A"}, {"index": 5, "name": "b", "path": "usb#a"})


def test_quartus_path_chosen_on_page(page, tmp_path, monkeypatch):
    pgm = executable(tmp_path / "quartus_pgm_13", FAKE_PGM)
    assert page.put("/api/quartus", headers=PAGE, json={"path": str(tmp_path / "nope")}).status_code == 422
    assert page.put("/api/quartus", headers=PAGE, json={"path": f'"{pgm}"'}).json()["exists"]
    assert main.QUARTUS == str(pgm)
    assert json.loads(main.STANDS_FILE.read_text(encoding="utf-8"))["quartus_pgm"] == str(pgm)
    # у установленного агента путь — в agent.env, как его записал установщик
    env = tmp_path / "agent.env"
    env.write_text("\ufeff# настройки\nQUARTUS_PGM=C:\\old\\quartus_pgm.exe\nLOCAL_UI=1\n", encoding="utf-8")
    monkeypatch.setattr(main, "AGENT_CONFIG", str(env))
    page.put("/api/quartus", headers=PAGE, json={"path": str(pgm)})
    assert env.read_text(encoding="utf-8").splitlines() == ["# настройки", f"QUARTUS_PGM={pgm}", "LOCAL_UI=1"]


def test_stand_address_opens_page_on_its_tab(page):
    r = page.get("/2", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/#2"


def test_broken_stands_file_falls_back_to_env(stand, monkeypatch):
    main.STANDS_FILE.write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(main, "CABLE", "USB-Blaster [USB-0]")
    monkeypatch.setattr(main, "CAMERA_INDEX", "off")
    main.load_stands()
    assert list(main.stands) == [1] and main.stands[1].cable == "USB-Blaster [USB-0]"
    assert main.stands[1].camera.spec is None
