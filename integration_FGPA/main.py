"""Агент компьютера с платами: прошивка через quartus_pgm, камеры.

Один агент обслуживает один или несколько стендов (плата + своя камера) на одном компьютере.
Стенд 1 — по адресу http://<IP>:<порт>, стенд 2 — http://<IP>:<порт>/2 и т. д.; на сайте каждый
стенд добавляется отдельно, со своим адресом и кодом привязки. Порт один, поэтому и правило
брандмауэра одно.

Запросы к стенду принимаются только от backend (Bearer-ключ этого стенда). Локальная страница
(index.html, только с этого компьютера, LOCAL_UI=1) показывает коды привязки и настраивает стенды:
какой USB-Blaster и какая камера у каждого — выбором из списка подключённых устройств.
Выбор хранится в stands.json (у агента не на порту 9000 — stands-<порт>.json) в AGENT_DATA_DIR.

Привязка к серверу. Ключ стенда хранится в файле: agent-token у стенда 1, agent-token-2 у стенда 2…
(у агента не на порту 9000 — agent-token-<порт>, agent-token-<порт>-2…). Пока ключа нет, агент
показывает шестизначный код привязки. Администратор вводит его на сайте («Добавить стенд»),
сервер передаёт агенту новый ключ (POST /pair), агент сохраняет его в файл.
Отвязать: кнопка на странице агента или python main.py --unpair (все стенды), --unpair=2 (стенд 2).
--open — если какой-то стенд не привязан, открыть в браузере локальную страницу с кодом.

Установщик для Windows (windows/installer.iss) ставит агента как boardcast-agent.exe без
консоли. Настройки — в %ProgramData%\\BoardCast\\Agent\\agent.env (строки KEY=VALUE, переменные
окружения важнее), там же stands.json, ключи и журнал agent-<порт>.log. CABLE и CAMERA_INDEX
из agent.env задают стенд 1, пока его не настроили на странице агента.

Камера стенда (OpenCV) включается, пока к плате кто-то подключён (backend шлёт /camera/start
и /camera/stop) или пока кадры запрашивают (/video, /snapshot), и выключается
через CAMERA_IDLE_SECONDS после этого. Видео — MJPEG-поток /video; разрешение, качество
и частоту кадров выбирает зритель (страница подстраивает их под скорость сети).
"""
import glob
import hmac
import json
import os
import queue
import re
import secrets
import select
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import APIRouter, Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response, StreamingResponse

try:
    import cv2
except ImportError:
    cv2 = None

# Собран PyInstaller (установщик для Windows): файлы программы — в sys._MEIPASS
FROZEN = getattr(sys, "frozen", False)
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))


def default_data_dir() -> Path:
    """Где ключи, настройки и журнал: рядом с main.py, у установленного в Windows агента — в ProgramData."""
    if FROZEN and sys.platform == "win32":
        return Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "BoardCast" / "Agent"
    return Path(sys.executable).parent if FROZEN else Path(__file__).parent


def load_env_file(path: Path) -> None:
    """Настройки из файла: строки KEY=VALUE, # — комментарий. Переменные окружения важнее файла."""
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        return
    for line in lines:
        key, eq, value = line.strip().partition("=")
        if not eq or not key or key.startswith("#"):
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(key.strip(), value)


AGENT_DATA_DIR = Path(os.environ.get("AGENT_DATA_DIR") or default_data_dir())
# Файл настроек: AGENT_CONFIG или agent.env в AGENT_DATA_DIR (только у собранного exe)
AGENT_CONFIG = os.environ.get("AGENT_CONFIG") or (str(AGENT_DATA_DIR / "agent.env") if FROZEN else "")
if AGENT_CONFIG:
    load_env_file(Path(AGENT_CONFIG))

DEFAULT_PORT = 9000
PORT = int(os.environ.get("AGENT_PORT", str(DEFAULT_PORT)))
# Файл ключа стенда 1; у стенда N — рядом, с суффиксом -N. Свой у каждого агента на компьютере:
# agent-token (порт 9000), agent-token-9001 и т. д.
AGENT_TOKEN_FILE = Path(
    os.environ.get("AGENT_TOKEN_FILE")
    or AGENT_DATA_DIR / ("agent-token" if PORT == DEFAULT_PORT else f"agent-token-{PORT}")
)
# Ключ стенда 1, заданный вручную: тогда его привязка по коду выключена
ENV_TOKEN = os.environ.get("AGENT_TOKEN", "").strip() or None
# Какие стенды на компьютере: кабель и камера каждого (пишет локальная страница)
STANDS_FILE = Path(
    os.environ.get("AGENT_STANDS_FILE")
    or AGENT_DATA_DIR / ("stands.json" if PORT == DEFAULT_PORT else f"stands-{PORT}.json")
)
MAX_STANDS = 8
PAIR_ATTEMPTS = 5          # неверных кодов подряд — и код меняется
PAIR_FAIL_DELAY = 1.0      # пауза после неверного кода: перебор миллиона кодов займёт недели
QUARTUS = os.environ.get("QUARTUS_PGM", r"D:\quartus\bin64\quartus_pgm.exe")
CABLE = os.environ.get("CABLE", "")   # кабель стенда 1, пока его не выбрали на странице
MAX_SIZE = 50 * 1024 * 1024
TIMEOUT = 120
SCAN_TIMEOUT = 20     # опрос цепочки JTAG (quartus_pgm -a) при проверке стенда
# Камера стенда 1, пока её не выбрали на странице: номер (0 — первая) или путь (/dev/video0); off — нет
CAMERA_INDEX = os.environ.get("CAMERA_INDEX", "0").strip()
CAMERA_WIDTH = int(os.environ.get("CAMERA_WIDTH", "1280"))
CAMERA_HEIGHT = int(os.environ.get("CAMERA_HEIGHT", "720"))
CAMERA_FPS = float(os.environ.get("CAMERA_FPS", "30"))        # сколько кадров в секунду брать с камеры
CAMERA_QUALITY = int(os.environ.get("CAMERA_QUALITY", "70"))   # качество JPEG по умолчанию, 1–100
# Не давать камере снижать частоту кадров в темноте (Linux, V4L2 exposure_dynamic_framerate):
# картинка при слабом свете темнее, зато все CAMERA_FPS кадров. 0 — оставить как в камере.
CAMERA_STEADY_FPS = os.environ.get("CAMERA_STEADY_FPS", "1").strip() not in ("0", "false", "no", "")
CAMERA_IDLE_SECONDS = 30      # без сеанса камера живёт столько после последнего запроса кадра
CAMERA_STALL_SECONDS = 3      # камера не отдаёт кадры столько — считаем, что она отвалилась
CAMERA_RETRY_SECONDS = 3      # пауза перед повторным открытием камеры после ошибки
# Локальная страница (index.html, настройка стендов) только для запросов с 127.0.0.1/::1.
# Выключена по умолчанию: за reverse proxy на той же машине все запросы выглядят локальными.
LOCAL_UI = os.environ.get("LOCAL_UI", "0") == "1"
LOCAL_HOSTS = ("localhost", "127.0.0.1", "[::1]")
# quartus_pgm запускается в псевдотерминале (Linux, macOS): вывод в файл или канал программы
# обычно копят и отдают пачками, а в терминал — сразу по строке. 0 — писать в файл, как в Windows.
QUARTUS_PTY = os.name == "posix" and os.environ.get("QUARTUS_PTY", "1").strip() not in ("0", "false", "no", "")
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")   # цвета и управление курсором, если программа решит их слать
HTML = BUNDLE_DIR / "index.html"
STATIC_DIR = BUNDLE_DIR / "static"   # шрифт и логотип локальной страницы: без интернета на компьютере стенда
OPEN_PAGE = "--open" in sys.argv[1:]
# Windows: quartus_pgm — консольная программа, без этого флага у агента без консоли
# на каждый запуск всплывало бы чёрное окно
NO_WINDOW = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}


# ---------- Камеры: список устройств ----------

V4L2_CID_EXPOSURE_AUTO_PRIORITY = 0x009A0903   # exposure_dynamic_framerate
VIDIOC_S_CTRL = 0xC008561C                     # _IOWR('V', 28, struct v4l2_control)
VIDIOC_QUERYCAP = 0x80685600                   # _IOR('V', 0, struct v4l2_capability), 104 байта
V4L2_CAP_VIDEO_CAPTURE = 0x00000001


def _v4l2_can_capture(dev: str) -> bool:
    """У одной веб-камеры в Linux два /dev/video: второй — метаданные, кадров из него не взять."""
    try:
        import fcntl
        with open(dev, "rb", buffering=0) as f:
            caps = bytearray(104)
            fcntl.ioctl(f, VIDIOC_QUERYCAP, caps)
    except OSError:
        return True   # не проверить (нет прав) — пусть пользователь решит сам
    device_caps = struct.unpack_from("I", caps, 88)[0]
    return bool(device_caps & V4L2_CAP_VIDEO_CAPTURE)


def _linux_cameras() -> list[dict]:
    # постоянный адрес — по USB-порту (/dev/v4l/by-path): номер /dev/videoN после перезагрузки может смениться
    stable: dict[str, str] = {}
    for link in sorted(glob.glob("/dev/v4l/by-path/*"), key=lambda p: "usbv2" in p):
        stable.setdefault(os.path.realpath(link), link)
    found = []
    devices = [d for d in glob.glob("/dev/video*") if re.fullmatch(r"/dev/video\d+", d)]
    for dev in sorted(devices, key=lambda d: int(d[10:])):
        if not _v4l2_can_capture(dev):
            continue
        try:
            name = Path(f"/sys/class/video4linux/{Path(dev).name}/name").read_text(encoding="utf-8").strip()
        except OSError:
            name = ""
        found.append({"index": dev, "name": name or Path(dev).name, "path": stable.get(dev, dev)})
    return found


def _windows_cameras() -> list[dict]:
    # DirectShow: порядок списка — тот же номер, что у cv2.VideoCapture(номер, CAP_DSHOW);
    # DevicePath привязан к USB-порту — по нему две одинаковые камеры не перепутаются
    from cv2_enumerate_cameras import enumerate_cameras
    return [{"index": c.index, "name": c.name or f"Камера {c.index + 1}", "path": c.path or ""}
            for c in enumerate_cameras(cv2.CAP_DSHOW if cv2 else 700)]


def list_cameras() -> list[dict]:
    """Подключённые камеры: index — для cv2.VideoCapture, path — постоянный адрес, name — название."""
    try:
        if sys.platform == "linux":
            return _linux_cameras()
        if sys.platform == "win32":
            return _windows_cameras()
    except Exception as e:   # список камер — не повод ронять агента
        print(f"Не удалось получить список камер: {e}", flush=True)
    return []


def camera_source(value: str) -> dict | None:
    """CAMERA_INDEX → выбор камеры: {"index": 0} или {"index": "/dev/video2"}; off — без камеры."""
    if value.lower() in ("", "off", "none", "-1"):
        return None
    return {"index": int(value) if value.isdigit() else value}


def camera_label(spec: dict | None) -> str:
    if spec is None:
        return "нет"
    if spec.get("name"):
        return spec["name"]
    index = spec.get("index")
    return f"№{index}" if isinstance(index, int) else str(index)


def spec_matches(spec: dict | None, cam: dict) -> bool:
    """Выбор камеры стенда указывает на это устройство из list_cameras()."""
    if not spec:
        return False
    if spec.get("path"):
        return spec["path"].lower() == cam["path"].lower()
    index = spec.get("index")
    if index is None:
        return False
    if isinstance(index, int) and isinstance(cam["index"], str):
        index = f"/dev/video{index}"     # CAMERA_INDEX=2 в Linux — это /dev/video2
    if isinstance(index, str) and isinstance(cam["index"], str):
        return os.path.realpath(index) == cam["index"]
    return index == cam["index"]


def resolve_camera(spec: dict | None, exclude: set = frozenset(), cams: list[dict] | None = None):
    """Выбор камеры → (что передать в cv2.VideoCapture, None) или (None, текст ошибки).
    Ищет по постоянному адресу, затем по названию (камеру воткнули в другой порт) — среди
    камер, которые не заняты другими стендами (exclude)."""
    if spec is None:
        return None, "Камера не выбрана"
    if "index" in spec:
        return spec["index"], None
    path, name = spec.get("path") or "", spec.get("name") or ""
    if sys.platform == "linux" and path.startswith("/dev/") and os.path.exists(path):
        return os.path.realpath(path), None
    cams = list_cameras() if cams is None else cams
    for c in cams:
        if path and c["path"].lower() == path.lower():
            return c["index"], None
    for c in cams:
        if name and c["name"] == name and c["index"] not in exclude and not any(
                spec_matches(s.camera.spec, c) for s in stands.values()):
            return c["index"], None
    return None, f"Камера «{name or path}» не подключена. Подключите её или выберите другую на странице агента."


class CameraStream:
    """Захват кадров с камеры в отдельном потоке; последний кадр (декодированный) — в self.image.

    JPEG кодируется по запросу (jpeg()) под разрешение и качество зрителя и запоминается
    до следующего кадра: кадры, которые никто не смотрит, не кодируются вовсе.
    Ошибки не роняют агента: текст пишется в self.error, камера открывается заново
    каждые CAMERA_RETRY_SECONDS, пока её не выключат.
    """

    def __init__(self, spec: dict | int | str | None = 0):
        if isinstance(spec, (int, str)):
            spec = {"index": spec}
        self.spec = spec          # None — камеры у стенда нет
        self.src = None           # что открыто сейчас (номер или путь устройства)
        self.image = None         # последний кадр (numpy-массив BGR)
        self._jpeg: dict[tuple[int, int], bytes] = {}   # (ширина, качество) → JPEG этого кадра
        self.frame_id = 0         # растёт с каждым новым кадром
        self.frame_time = 0.0     # когда снят последний кадр (time.time(), для клиента)
        self.lock = threading.Lock()
        self.changed = threading.Condition(self.lock)   # будит /video на новом кадре
        self.running = False
        self.error: str | None = None
        self.mode: str | None = None   # что камера выдала на самом деле: «1280×720 MJPG 30 кадр/с»
        self.session = False      # к плате подключились: камера нужна до /camera/stop
        self.last_view = 0.0      # последний запрос кадра (time.monotonic())
        self._gen = 0             # поколение захвата: после stop() старый поток завершается

    @property
    def enabled(self) -> bool:
        return self.spec is not None

    def set_spec(self, spec: dict | None):
        """Выбрали другую камеру: текущая закрывается, новая откроется, если кадры нужны."""
        self.stop()
        self.spec = spec
        self.mode = None
        if self.wanted():
            self.start()

    def start(self):
        with self.lock:
            if self.running or not self.enabled:
                return
            if cv2 is None:
                self.error = "Не установлен OpenCV (pip install opencv-python-headless)"
                return
            self.running = True
            self.error = None
            self._gen += 1
            gen = self._gen
        threading.Thread(target=self._run, args=(gen,), daemon=True).start()

    def _alive(self, gen: int) -> bool:
        return self.running and self._gen == gen

    def _fail(self, gen: int, message: str):
        with self.changed:
            if self._gen == gen:
                self.error = message
                self.image = None
                self._jpeg = {}
                self.changed.notify_all()

    def _open(self):
        """(cap, None) или (None, текст ошибки)."""
        others = {s.camera.src for s in stands.values() if s.camera is not self and s.camera.running}
        src, error = resolve_camera(self.spec, exclude=others)
        if src is None:
            return None, error
        backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
        cap = cv2.VideoCapture(src, backend)
        if not cap.isOpened():
            cap.release()
            return None, (f"Не удалось открыть камеру «{camera_label(self.spec)}». Проверьте, что она "
                          f"подключена и не занята другой программой (или другим стендом).")
        self.src = src
        # MJPEG с камеры: 1280x720 при 30 кадрах/с по USB 2.0. Буфера два: с одним, пока
        # кадр декодируется (~10 мс), камере некуда писать следующий, и теряется каждый
        # второй кадр (15 вместо 30). Кадры забираются сразу, так что очередь не копится.
        mjpg = cv2.VideoWriter.fourcc(*"MJPG")
        cap.set(cv2.CAP_PROP_FOURCC, mjpg)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, CAMERA_WIDTH)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, CAMERA_HEIGHT)
        # DirectShow (Windows) при смене разрешения может вернуть несжатый YUY2: 1280x720 по USB 2.0
        # в нём идёт ~10 кадров/с. Повторяем MJPG и просим 30 кадров/с явно (иначе — частота по умолчанию)
        cap.set(cv2.CAP_PROP_FOURCC, mjpg)
        cap.set(cv2.CAP_PROP_FPS, max(30.0, CAMERA_FPS))
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 2)
        if CAMERA_STEADY_FPS:
            keep_frame_rate(src)
        self.mode = camera_mode(cap)
        print(f"Камера «{camera_label(self.spec)}» ({src}): {self.mode}", flush=True)
        return cap, None

    def _run(self, gen: int):
        while self._alive(gen):
            cap, error = self._open()
            if cap is None:
                self._fail(gen, error)
            else:
                try:
                    self._update(gen, cap)
                finally:
                    cap.release()
            # повтор после ошибки; stop() прерывает ожидание
            deadline = time.monotonic() + CAMERA_RETRY_SECONDS
            while self._alive(gen) and time.monotonic() < deadline:
                time.sleep(0.2)
        if self._gen != gen or not self.running:
            self.src = None

    def _update(self, gen: int, cap):
        """Читает все кадры (иначе копится очередь драйвера), декодирует не чаще CAMERA_FPS.
        grab() без retrieve() не декодирует кадр — лишние кадры почти ничего не стоят."""
        last_ok = time.monotonic()
        next_encode = 0.0
        while self._alive(gen):
            if not cap.grab():
                if time.monotonic() - last_ok > CAMERA_STALL_SECONDS:
                    self._fail(gen, "Камера перестала передавать изображение. Проверьте подключение кабеля.")
                    return
                time.sleep(0.05)
                continue
            now = time.monotonic()
            last_ok = now
            # Допуск 10 мс: кадры камеры приходят с дрожанием. Без него при 15 из 30 кадров/с
            # второй кадр приходит на долю миллисекунды раньше срока, и кодировался бы
            # только каждый третий — 10 кадров/с вместо 15
            if now < next_encode - 0.01:
                continue
            next_encode = now + 1 / CAMERA_FPS
            ok, img = cap.retrieve()
            if not ok:
                continue
            with self.changed:
                if self._gen != gen:
                    return
                self.image = img
                self._jpeg = {}
                self.frame_id += 1
                self.frame_time = time.time()
                self.error = None
                self.changed.notify_all()

    def jpeg(self, width: int | None = None, quality: int | None = None) -> tuple[bytes | None, int, float]:
        """Последний кадр в JPEG: (байты, id кадра, время съёмки). width меньше кадра —
        уменьшается с сохранением пропорций. Зрители с одинаковыми настройками получают
        один и тот же закодированный кадр."""
        quality = quality or CAMERA_QUALITY
        with self.lock:
            img, frame_id, taken_at = self.image, self.frame_id, self.frame_time
            if img is None:
                return None, frame_id, taken_at
            h, w = img.shape[:2]
            width = w if not width or width >= w else width
            cached = self._jpeg.get((width, quality))
        if cached is not None:
            return cached, frame_id, taken_at
        if width < w:
            height = max(2, round(h * width / w / 2) * 2)
            img = cv2.resize(img, (width, height), interpolation=cv2.INTER_AREA)
        ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
        if not ok:
            return None, frame_id, taken_at
        data = buf.tobytes()
        with self.lock:
            if self.frame_id == frame_id:
                self._jpeg[(width, quality)] = data
        return data, frame_id, taken_at

    def get_frame(self) -> bytes | None:
        return self.jpeg()[0]

    def stop(self):
        with self.changed:
            self.running = False
            self._gen += 1
            self.image = None
            self._jpeg = {}
            self.error = None
            self.src = None
            self.changed.notify_all()

    def touch(self):
        """Кадры кто-то смотрит: включить камеру и не выключать ещё CAMERA_IDLE_SECONDS."""
        self.last_view = time.monotonic()
        self.start()

    def wanted(self) -> bool:
        return self.session or time.monotonic() - self.last_view < CAMERA_IDLE_SECONDS

    def tick(self):
        """Раз в секунду (camera_watch): включает и выключает камеру по сеансу и зрителям."""
        if self.wanted():
            self.start()
        elif self.running:
            self.stop()

    def state(self) -> dict:
        with self.lock:
            fresh = self.image is not None and time.time() - self.frame_time < CAMERA_STALL_SECONDS
            return {
                "enabled": self.enabled,
                "name": camera_label(self.spec) if self.enabled else None,
                "session": self.session,
                "running": self.running,
                "ok": fresh,
                "error": self.error if self.enabled else "Камера для стенда не выбрана",
                "mode": self.mode,
            }


def camera_mode(cap) -> str:
    """«1280×720 MJPG 30 кадр/с» — что камера выдаёт после настройки (несжатый формат = мало кадров)."""
    code = int(cap.get(cv2.CAP_PROP_FOURCC))
    fourcc = "".join(chr((code >> 8 * i) & 0xFF) for i in range(4)).strip("\0 ") or "?"
    fps = cap.get(cv2.CAP_PROP_FPS)
    mode = f"{int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))}×{int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))} {fourcc}"
    return f"{mode} {fps:.0f} кадр/с" if fps > 0 else mode


def keep_frame_rate(src: int | str | None) -> bool:
    """Linux: выключает exposure_dynamic_framerate — в темноте многие веб-камеры удлиняют
    выдержку и вместо 30 кадров/с отдают 15. Не получилось (Windows, камера без такой
    настройки) — ничего страшного, камера работает как есть."""
    if sys.platform != "linux" or src is None:
        return False
    path = f"/dev/video{src}" if isinstance(src, int) else src
    try:
        import fcntl
        fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
        try:
            fcntl.ioctl(fd, VIDIOC_S_CTRL, struct.pack("Ii", V4L2_CID_EXPOSURE_AUTO_PRIORITY, 0))
        finally:
            os.close(fd)
        return True
    except OSError:
        return False


def camera_watch():
    """Фоновый поток: камеры всех стендов включаются и выключаются по сеансу и зрителям."""
    while True:
        for stand in list(stands.values()):
            stand.camera.tick()
        time.sleep(1)


# ---------- quartus_pgm ----------

def run(args, timeout=TIMEOUT):
    try:
        r = subprocess.run([QUARTUS, *args], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout, **NO_WINDOW)
        return r.returncode, r.stdout + r.stderr
    except subprocess.TimeoutExpired:
        return -1, "Превышено время ожидания quartus_pgm"
    except Exception as e:
        return -1, str(e)


class LineSplitter:
    """Байты вывода → строки для emit; хвост без перевода строки ждёт следующего куска."""

    def __init__(self, emit):
        self.emit = emit
        self.collected: list[str] = []
        self.tail = b""

    def feed(self, chunk: bytes, final: bool = False):
        self.tail += chunk
        *lines, self.tail = self.tail.split(b"\n")
        if final and self.tail:
            lines.append(self.tail)
            self.tail = b""
        for raw in lines:
            text = ANSI.sub("", raw.decode("utf-8", errors="replace")).rstrip("\r")
            self.collected.append(text)
            self.emit(text)


def run_streaming(cmd, workdir, emit, timeout, track=None):
    """Запускает процесс и отдаёт его вывод построчно через emit. Возвращает (код, вывод, таймаут).
    track — стенд: пока процесс идёт, он в track.proc (для /abort)."""
    if QUARTUS_PTY:
        return _run_pty(cmd, workdir, emit, timeout, track)
    return _run_file(cmd, workdir, emit, timeout, track)


def _run_pty(cmd, workdir, emit, timeout, track):
    """Вывод через псевдотерминал: для quartus_pgm это терминал, и строки приходят сразу.

    Читаем, пока жив сам процесс, и после его выхода забираем остаток без ожидания:
    если дочерний процесс (например, jtagd) унаследовал терминал, конца вывода не будет.
    """
    import fcntl
    import pty
    import termios

    out = LineSplitter(emit)
    master, slave = pty.openpty()
    try:
        # широкий «экран»: в терминале программа могла бы переносить длинные строки
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 50, 1000, 0, 0))
        try:
            p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=slave, stderr=slave, cwd=workdir)
        except Exception as e:
            emit(str(e))
            return -1, str(e), False
    finally:
        os.close(slave)   # у нас копия не нужна, иначе чтение не узнает о закрытии терминала

    def drain(wait: float) -> bool:
        """Прочитать, что есть (ждать не дольше wait). False — терминал закрыт."""
        ready, _, _ = select.select([master], [], [], wait)
        if not ready:
            return True
        try:
            chunk = os.read(master, 65536)
        except OSError:   # EIO: все, кто писал в терминал, его закрыли
            return False
        if not chunk:
            return False
        out.feed(chunk)
        return True

    if track is not None:
        track.proc = p
    deadline = time.monotonic() + timeout
    timed_out = False
    try:
        open_ = True
        while p.poll() is None:
            if open_:
                open_ = drain(0.2)
            else:
                time.sleep(0.05)
            if time.monotonic() > deadline:
                p.kill()
                p.wait()
                timed_out = True
                break
        # процесс завершился — остаток вывода уже в буфере терминала
        while open_ and select.select([master], [], [], 0.05)[0]:
            open_ = drain(0)
    finally:
        if track is not None:
            track.proc = None
        os.close(master)
    out.feed(b"", final=True)
    return p.returncode, "\n".join(out.collected), timed_out


def _run_file(cmd, workdir, emit, timeout, track):
    """Вывод в файл (Windows или QUARTUS_PTY=0): файл читается по мере записи. Не PIPE:
    wait() не зависнет из-за дочерних процессов quartus_pgm, буфер канала не переполнится."""
    log_path = Path(workdir) / f"out-{uuid.uuid4().hex}.log"
    out = LineSplitter(emit)
    pos = 0

    def pump(final=False):
        nonlocal pos
        with open(log_path, "rb") as f:
            f.seek(pos)
            chunk = f.read()
        pos += len(chunk)
        out.feed(chunk, final)

    with open(log_path, "wb") as log_file:
        try:
            p = subprocess.Popen(cmd, stdout=log_file, stderr=subprocess.STDOUT, cwd=workdir, **NO_WINDOW)
        except Exception as e:
            emit(str(e))
            return -1, str(e), False
    if track is not None:
        track.proc = p
    deadline = time.monotonic() + timeout
    timed_out = False
    try:
        while True:
            try:
                p.wait(timeout=0.2)
                break
            except subprocess.TimeoutExpired:
                pass
            pump()
            if time.monotonic() > deadline:
                p.kill()
                p.wait()
                timed_out = True
                break
    finally:
        if track is not None:
            track.proc = None
    pump(final=True)
    return p.returncode, "\n".join(out.collected), timed_out


def get_cables():
    _, out = run(["-l"])
    return re.findall(r"^\s*\d+\)\s+(.+?)\s*$", out, flags=re.M), out


def scan_chain(cable: str) -> tuple[list[dict], str]:
    """Опрос цепочки JTAG (quartus_pgm -a): какие ПЛИС отвечают через кабель.

    Встроенный в плату USB-Blaster питается от USB и виден в quartus_pgm -l, даже когда у самой
    платы нет питания; ответ ПЛИС на опросе — значит, плата включена и прошивать есть что.
    """
    _, out = run(["-c", cable, "-a"], timeout=SCAN_TIMEOUT)
    devices = [{"id": i.upper(), "name": n}
               for i, n in re.findall(r"^\s+([0-9A-Fa-f]{8})\s+(\S.*?)\s*$", out, flags=re.M)]
    return devices, out


def find_quartus() -> list[str]:
    """quartus_pgm в обычных местах установки Quartus — подсказки для поля на странице агента."""
    found = []
    root = os.environ.get("QUARTUS_ROOTDIR")
    if sys.platform == "win32":
        patterns = [os.path.join(root, "bin64", "quartus_pgm.exe")] if root else []
        for drive in "CD":
            for top in ("intelFPGA", "intelFPGA_lite", "intelFPGA_pro", "intelFPGA_standard", "altera", "altera_lite"):
                for sub in (r"qprogrammer\bin64", r"quartus\bin64", r"qprogrammer\bin", r"quartus\bin"):
                    patterns.append(rf"{drive}:\{top}\*\{sub}\quartus_pgm.exe")
        patterns.append(r"D:\quartus\bin64\quartus_pgm.exe")
    else:
        home = os.path.expanduser("~")
        patterns = [os.path.join(root, "bin", "quartus_pgm")] if root else []
        for top in (home, "/opt", "/usr/local"):
            for name in ("altera", "altera_lite", "intelFPGA", "intelFPGA_lite", "intelFPGA_pro", "intelFPGA_standard"):
                for sub in ("qprogrammer/bin", "quartus/bin", "qprogrammer/bin64", "quartus/bin64"):
                    patterns.append(os.path.join(top, name, "*", sub, "quartus_pgm"))
        which = shutil.which("quartus_pgm")
        if which:
            patterns.append(which)
    for pattern in patterns:
        for path in sorted(glob.glob(pattern)):
            if os.path.isfile(path) and path not in found:
                found.append(path)
    return found


# ---------- Стенды ----------

class Stand:
    """Плата с её USB-Blaster и камерой. Стенд 1 — корень адреса агента, стенд N — /N."""

    def __init__(self, no: int, cable: str = "", camera: dict | None = None, jtag: list[str] | None = None):
        self.no = no
        self.cable = cable                 # имя или номер из quartus_pgm -l; "" — единственный подключённый
        self.jtag = jtag or []             # JTAG ID ПЛИС, которые отвечали на этом кабеле при настройке
        self.camera = CameraStream(camera)
        self.token_file = AGENT_TOKEN_FILE if no == 1 else AGENT_TOKEN_FILE.with_name(f"{AGENT_TOKEN_FILE.name}-{no}")
        self.fixed_token = ENV_TOKEN if no == 1 else None   # AGENT_TOKEN — привязка по коду выключена
        self.token: str | None = self.fixed_token
        self.pair_code: str | None = None  # код, который вводит администратор; None — стенд привязан
        self.pair_failures = 0
        self.pair_lock = threading.Lock()
        self.lock = threading.Lock()       # идёт прошивка
        # JTAG: прошивка ждёт, пока закончится опрос цепочки при проверке; проверка во время прошивки опрос пропускает
        self.jtag_lock = threading.Lock()
        self.status_lock = threading.Lock()
        self.flash_status_id: int | None = None
        self.flash_error: str | None = None
        self.proc = None                   # идущая прошивка (Popen), нужна для /abort
        self.abort_requested = False

    @property
    def prefix(self) -> str:
        return "" if self.no == 1 else f"/{self.no}"

    def config(self) -> dict:
        return {"no": self.no, "cable": self.cable, "camera": self.camera.spec, "jtag": self.jtag}

    # --- привязка ---

    def load_token(self) -> None:
        """Ключ из AGENT_TOKEN или файла; нет ключа — новый код привязки."""
        if not self.fixed_token:
            try:
                self.token = self.token_file.read_text(encoding="utf-8").strip() or None
            except FileNotFoundError:
                self.token = None
        if self.token:
            print(f"Стенд {self.no} привязан к серверу.", flush=True)
        else:
            self.new_pair_code()

    def new_pair_code(self) -> None:
        self.pair_code = f"{secrets.randbelow(10**6):06d}"
        self.pair_failures = 0
        print(f"\n  Стенд {self.no} — код привязки: {self.pair_code[:3]} {self.pair_code[3:]}\n"
              f"  Введите его на сайте: Стенды → ⋯ → Добавить стенд, адрес агента — "
              f"http://<IP этого компьютера>:{PORT}{self.prefix}\n"
              f"  Ключ будет сохранён в {self.token_file}\n", flush=True)

    def save_token(self, token: str) -> None:
        """Атомарно, права 600: в файле секрет."""
        self.token_file.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.token_file.parent, prefix=".agent-token-")
        try:
            os.chmod(tmp, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(token + "\n")
            os.replace(tmp, self.token_file)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def unpair(self) -> None:
        """Ключ удаляется: сервер больше не управляет стендом, агент показывает новый код."""
        with self.pair_lock:
            self.token_file.unlink(missing_ok=True)
            self.token = None
            self.new_pair_code()
        self.camera.session = False

    def require_token(self, authorization: str | None):
        expected = f"Bearer {self.token}"
        if not self.token or not authorization or not hmac.compare_digest(authorization.encode(), expected.encode()):
            raise HTTPException(401, "Неверный токен")

    # --- программатор ---

    def cable_problem(self, cables: list[str]) -> str | None:
        """Почему этим стендом нельзя прошивать; None — можно. Кабель выбран (имя или номер
        из quartus_pgm -l) — он должен быть подключён; не выбран — программатор должен быть один
        и стенд один, иначе агент прошил бы чужую плату."""
        if not cables:
            return "Программатор не найден"
        if self.cable:
            if self.cable in cables or (self.cable.isdigit() and 1 <= int(self.cable) <= len(cables)):
                return None
            return f"Программатор «{self.cable}» этого стенда не подключён. Подключены:\n" + "\n".join(cables)
        if len(stands) > 1:
            return (f"Для стенда {self.no} не выбран программатор (USB-Blaster) — "
                    f"выберите его на странице агента.")
        if len(cables) > 1:
            return ("Подключено несколько программаторов — выберите программатор стенда на странице агента "
                    "(или в CABLE):\n" + "\n".join(cables))
        return None

    def cable_name(self, cables: list[str]) -> str:
        if self.cable.isdigit() and 1 <= int(self.cable) <= len(cables) and self.cable not in cables:
            return cables[int(self.cable) - 1]
        return self.cable or cables[0]

    def check(self) -> dict:
        cables, out = get_cables()
        problem = self.cable_problem(cables)
        devices = None    # None — цепочку не опрашивали (нет кабеля или идёт прошивка)
        if problem is None and not self.lock.locked() and self.jtag_lock.acquire(blocking=False):
            cable = self.cable_name(cables)
            try:
                devices, chain = scan_chain(cable)
            finally:
                self.jtag_lock.release()
            out = f"{out}\n\n{chain}"
            ids = sorted(d["id"] for d in devices)
            if not devices:
                problem = "Программатор подключён, но плата не отвечает. Проверьте, что у неё включено питание."
            elif self.jtag and ids != sorted(self.jtag):
                problem = (f"На программаторе «{cable}» отвечает не та плата, что при настройке стенда "
                           f"({', '.join(d['name'] for d in devices)}). Возможно, программаторы поменялись "
                           f"местами — проверьте выбор на странице агента.")
        state = self.camera.state()
        # camera: true — кадры идут, false — ошибка камеры, null — камера сейчас выключена или не выбрана
        ok_camera = True if state["ok"] else (False if state["running"] and state["error"] else None)
        return {
            "ok": problem is None,
            "cables": cables,
            "cable": self.cable,
            "output": f"{problem}\n\n{out}" if problem else out,
            "camera": ok_camera,
            "camera_state": state,
            "devices": devices,
        }

    # --- прошивка ---

    def start_flash(self, file: UploadFile, board_id: str = ""):
        """Проверяет файл и занимает плату. Возвращает FlashJob или JSONResponse с ошибкой."""
        name = os.path.basename(file.filename or "")
        if not name.lower().endswith(".sof"):
            return reply(400, False, "Требуется файл .sof.")
        data = file.file.read(MAX_SIZE + 1)
        if not data:
            return reply(400, False, "Файл не содержит данных.")
        if len(data) > MAX_SIZE:
            return reply(413, False, "Размер файла превышает допустимый.")
        with self.status_lock:
            if not self.lock.acquire(blocking=False):
                return reply(409, False, "Плата занята. Повторите попытку через несколько секунд.")
            self.flash_status_id = 1
            self.flash_error = None
        return FlashJob(self, data, name, board_id)

    def summary(self) -> dict:
        """Для локальной страницы: привязка, выбор кабеля и камеры, состояние."""
        return {
            "no": self.no,
            "path": self.prefix,
            "paired": bool(self.token),
            "code": self.pair_code,
            "fixed_token": bool(self.fixed_token),
            "cable": self.cable,
            "jtag": self.jtag,
            "camera": self.camera.spec,
            "camera_state": self.camera.state(),
            "busy": self.lock.locked(),
        }


stands: dict[int, Stand] = {}
config_lock = threading.Lock()   # изменения набора стендов и stands.json — по одному


def load_stands() -> None:
    """Стенды из stands.json; файла нет — один стенд с CABLE и CAMERA_INDEX из настроек."""
    global QUARTUS
    data = {}
    try:
        data = json.loads(STANDS_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        print(f"Не удалось прочитать {STANDS_FILE}: {e}. Стенд 1 — по agent.env.", flush=True)
    # путь, выбранный на странице; у установленного агента он хранится в agent.env, как у установщика
    if not AGENT_CONFIG and isinstance(data.get("quartus_pgm"), str) and data["quartus_pgm"].strip():
        QUARTUS = data["quartus_pgm"].strip()
    found: dict[int, Stand] = {}
    for item in data.get("stands") or []:
        try:
            no = int(item["no"])
            camera = item.get("camera")
            if camera is not None and not isinstance(camera, dict):
                camera = None
            if 1 <= no <= MAX_STANDS and no not in found:
                found[no] = Stand(no, str(item.get("cable") or ""), camera, [str(i) for i in item.get("jtag") or []])
        except (KeyError, TypeError, ValueError):
            continue
    if 1 not in found:
        found[1] = Stand(1, CABLE, camera_source(CAMERA_INDEX))
    stands.clear()
    stands.update(sorted(found.items()))


def set_env_value(path: Path, key: str, value: str) -> None:
    """Меняет (или дописывает) строку KEY=VALUE в agent.env, остальное оставляет как было."""
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except FileNotFoundError:
        lines = []
    line = f"{key}={value}"
    for i, old in enumerate(lines):
        if old.strip().partition("=")[0].strip() == key and not old.lstrip().startswith("#"):
            lines[i] = line
            break
    else:
        lines.append(line)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".agent-env-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def save_stands() -> None:
    """stands.json атомарно: недописанный файл не оставит агента без настроек."""
    data = {"stands": [s.config() for s in stands.values()]}
    if not AGENT_CONFIG:
        data["quartus_pgm"] = QUARTUS
    STANDS_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=STANDS_FILE.parent, prefix=".stands-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, STANDS_FILE)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


load_stands()


@asynccontextmanager
async def lifespan(_app):
    for stand in stands.values():
        stand.load_token()
    if OPEN_PAGE and LOCAL_UI and any(s.pair_code for s in stands.values()):
        # сервер начнёт принимать запросы чуть позже, чем закончится lifespan
        threading.Timer(1.5, webbrowser.open, [f"http://localhost:{PORT}/"]).start()
    threading.Thread(target=camera_watch, daemon=True).start()
    yield
    for stand in stands.values():
        stand.camera.stop()


app = FastAPI(lifespan=lifespan)


def reply(status, ok, output, **extra):
    return JSONResponse(status_code=status, content={"ok": ok, "output": output, **extra})


def is_local(request: Request) -> bool:
    """Запрос с этого компьютера и к localhost: чужой сайт, чьё имя указывает на 127.0.0.1
    (DNS rebinding), сюда не попадёт — у него другой Host."""
    if not LOCAL_UI or request.client is None or request.client.host not in ("127.0.0.1", "::1"):
        return False
    host = request.headers.get("host", "")
    host = host.rsplit(":", 1)[0] if not host.endswith("]") else host
    return host.lower() in LOCAL_HOSTS


def local_page(request: Request):
    """Действия страницы агента. Заголовок X-Agent-Page браузер не даст поставить чужому сайту
    (нужен CORS, которого нет), так что открытая вкладка с чужим сайтом ничего не изменит."""
    if not is_local(request):
        raise HTTPException(404)
    if request.headers.get("x-agent-page") != "1":
        raise HTTPException(403, "Только со страницы агента")


def get_stand(request: Request) -> Stand:
    stand = stands.get(request.path_params.get("stand_no", 1))
    if stand is None:
        raise HTTPException(404, "Стенда с таким номером нет")
    return stand


def authorized(request: Request, authorization: str | None = Header(None)) -> Stand:
    stand = get_stand(request)
    stand.require_token(authorization)
    return stand


def authorized_or_local(request: Request, authorization: str | None = Header(None)) -> Stand:
    stand = get_stand(request)
    if not is_local(request):
        stand.require_token(authorization)
    return stand


# ---------- Прошивка ----------

class FlashJob:
    """Прошивка в отдельном потоке. События (dict) складываются в очередь.

    Поток сам снимает блокировку платы, поэтому обрыв соединения с backend
    не оставляет плату «занятой».
    """

    def __init__(self, stand: Stand, data: bytes, name: str, board_id: str):
        self.stand, self.data, self.name, self.board_id = stand, data, name, board_id
        self.events: queue.Queue = queue.Queue()
        threading.Thread(target=self._run, daemon=True).start()

    def _emit(self, event: dict):
        self.events.put(event)

    def _line(self, text: str):
        self._emit({"type": "line", "text": text})

    def _run(self):
        stand = self.stand
        status_id, error_message = 3, "Не удалось завершить прошивку"
        result = {"ok": False, "aborted": False, "output": "", "seconds": 0, "http_status": 500}
        try:
            cables, out = get_cables()
            problem = stand.cable_problem(cables)
            if problem:
                # без своего кабеля два стенда на компьютере прошивали бы одну плату
                error_message = problem if cables else f"{problem}\n\n{out}"
                result.update(output=error_message, http_status=503)
                return
            cable = stand.cable_name(cables)
            with tempfile.TemporaryDirectory() as d:
                sof = Path(d) / "design.sof"
                sof.write_bytes(self.data)
                stand.abort_requested = False
                t0 = time.time()
                with stand.jtag_lock:
                    code, out, timed_out = run_streaming(
                        [QUARTUS, "-c", cable, "-m", "JTAG", "-o", f"p;{sof}"], d, self._line,
                        TIMEOUT, track=stand,
                    )
                if timed_out:
                    out += "\nПревышено время ожидания quartus_pgm"
                    self._line("Превышено время ожидания quartus_pgm")
                result.update(output=out, seconds=round(time.time() - t0, 1))
                # прервана только если процесс реально не завершился успешно
                if stand.abort_requested and code != 0:
                    error_message = "Прошивка прервана"
                    result.update(aborted=True, http_status=200)
                    return
                ok = code == 0
                result.update(ok=ok, http_status=200 if ok else 500)
                status_id = 2 if ok else 3
                error_message = None if ok else (out.strip() or "Ошибка quartus_pgm")
        except Exception as e:  # агент не должен падать из-за неожиданной ошибки
            error_message = str(e)
            result.update(output=str(e))
        finally:
            with stand.status_lock:
                stand.flash_status_id = status_id
                stand.flash_error = error_message
                stand.lock.release()
            self._emit({"type": "result", "board_id": self.board_id, "filename": self.name, **result})

    def events_until_result(self):
        while True:
            event = self.events.get()
            yield event
            if event["type"] == "result":
                return


def flash_response(job, stream: bool):
    if isinstance(job, JSONResponse):
        return job
    if stream:
        def ndjson():
            for event in job.events_until_result():
                yield json.dumps(event, ensure_ascii=False) + "\n"
        return StreamingResponse(ndjson(), media_type="application/x-ndjson")
    result = list(job.events_until_result())[-1]
    status = result.pop("http_status")
    result.pop("type")
    return JSONResponse(status_code=status, content=result)


# ---------- Запросы к стенду: стенд 1 — /check, стенд 2 — /2/check ----------

router = APIRouter()


@router.get("/status")
def status(stand: Stand = Depends(authorized_or_local)):
    with stand.status_lock:
        return {
            "busy": stand.lock.locked(),
            "status_id": stand.flash_status_id,
            "error_message": stand.flash_error,
        }


@router.get("/check")
def check(stand: Stand = Depends(authorized_or_local)):
    return stand.check()


@router.post("/upload")
def upload(file: UploadFile = File(...), board_id: str = Form(""), stream: bool = Query(False),
           stand: Stand = Depends(authorized)):
    """Прошивка. stream=1 — ответ NDJSON: строки лога по мере выполнения, последняя — result."""
    return flash_response(stand.start_flash(file, board_id), stream)


@router.post("/abort")
def abort(stand: Stand = Depends(authorized)):
    # Не берёт lock: иначе ждал бы окончания той самой прошивки, которую надо прервать.
    # Работает, потому что def-эндпоинты идут в разных потоках пула.
    p = stand.proc
    if p is None or p.poll() is not None:
        return reply(409, False, "Прошивка не выполняется.")
    stand.abort_requested = True
    p.terminate()   # на Windows это сразу жёсткое завершение
    return {"ok": True}


FIRST_FRAME_SECONDS = 8   # сколько ждать первый кадр после включения камеры


def wait_frame(camera: CameraStream, last_id: int, timeout: float, not_before: float = 0.0) -> str | None:
    """Ждёт кадр новее last_id, снятый не раньше not_before (time.time()). None — кадр есть,
    иначе текст ошибки ("" — просто не дождались)."""
    def ready():
        return camera.image is not None and camera.frame_id != last_id and camera.frame_time >= not_before
    with camera.changed:
        camera.changed.wait_for(
            lambda: ready() or camera.error is not None or not camera.running, timeout=timeout)
        if ready():
            return None
        if not camera.running:
            return "Камера выключена"
        return camera.error or ""


def mjpeg_part(content: bytes, content_type: str = "image/jpeg", timestamp: float | None = None) -> bytes:
    headers = f"--frame\r\nContent-Type: {content_type}\r\nContent-Length: {len(content)}\r\n"
    if timestamp is not None:
        # время съёмки (мс): по нему страница видит отставание и переподключается
        headers += f"X-Timestamp: {int(timestamp * 1000)}\r\n"
    return headers.encode() + b"\r\n" + content + b"\r\n"


def mjpeg_generator(camera: CameraStream, fps: float, width: int | None = None, quality: int | None = None):
    """Только новые кадры и не чаще fps, в разрешении width и качестве quality. Если зритель
    не успевает принимать, генератор стоит на yield, а следующим отдаёт уже самый свежий
    кадр — промежуточные пропускаются. Ошибка камеры приходит последней частью
    (application/json), после неё поток закрывается."""
    last_id = 0
    # интервал считается по времени съёмки, с допуском 10 мс на дрожание кадров камеры:
    # при 15 из 30 кадров/с уходит ровно каждый второй кадр, без рывков
    gap = max(0.0, 1 / fps - 0.01)
    not_before = 0.0
    while True:
        camera.touch()
        timeout = FIRST_FRAME_SECONDS if last_id == 0 else CAMERA_STALL_SECONDS + 1 + gap
        error = wait_frame(camera, last_id, timeout, not_before)
        frame, frame_id, taken_at = camera.jpeg(width, quality) if error is None else (None, 0, 0.0)
        if frame is None:
            error = error or ("Камера не передала ни одного кадра." if last_id == 0
                              else "Камера перестала отдавать кадры")
            yield mjpeg_part(json.dumps({"error": error}, ensure_ascii=False).encode(), "application/json")
            return
        last_id = frame_id
        not_before = taken_at + gap
        yield mjpeg_part(frame, timestamp=taken_at)


def camera_of(stand: Stand = Depends(authorized_or_local)) -> CameraStream:
    if not stand.camera.enabled:
        raise HTTPException(404, "Камера не настроена")
    stand.camera.touch()
    return stand.camera


@router.get("/video")
def video_feed(fps: float = Query(CAMERA_FPS, gt=0, le=60),
               width: int | None = Query(None, ge=160, le=3840),
               quality: int | None = Query(None, ge=20, le=95),
               camera: CameraStream = Depends(camera_of)):
    if camera.error and camera.image is None:
        raise HTTPException(503, camera.error)
    return StreamingResponse(
        mjpeg_generator(camera, fps, width, quality),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@router.get("/snapshot")
def snapshot(camera: CameraStream = Depends(camera_of)):
    frame = camera.get_frame()
    if frame is None:
        error = wait_frame(camera, 0, FIRST_FRAME_SECONDS)
        frame = camera.get_frame() if error is None else None
        if frame is None:
            return reply(503, False, error or "Нет кадров с камеры")
    return Response(frame, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.post("/camera/start")
def camera_start(stand: Stand = Depends(authorized)):
    """К плате подключились: камера включается и работает до /camera/stop."""
    stand.camera.session = True
    stand.camera.start()
    return stand.camera.state()


@router.post("/camera/stop")
def camera_stop(stand: Stand = Depends(authorized)):
    """От платы отключились: камера выключается, если кадры больше никто не смотрит."""
    stand.camera.session = False
    stand.camera.last_view = 0.0
    stand.camera.stop()
    return stand.camera.state()


@router.post("/pair")
def pair(body: dict, stand: Stand = Depends(get_stand)):
    """Сервер передаёт ключ вместе с кодом привязки, который администратор видит на странице агента."""
    code = re.sub(r"\D", "", str(body.get("code", "")))
    token = str(body.get("token", ""))
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", token):
        return reply(422, False, "Неверный ключ")
    with stand.pair_lock:
        if stand.token or stand.pair_code is None:
            return reply(409, False, "Стенд уже привязан к серверу")
        if not hmac.compare_digest(code.encode(), stand.pair_code.encode()):
            stand.pair_failures += 1
            time.sleep(PAIR_FAIL_DELAY)
            if stand.pair_failures >= PAIR_ATTEMPTS:
                stand.new_pair_code()
                return reply(403, False, "Неверный код привязки. На стенде показан новый код")
            return reply(403, False, "Неверный код привязки")
        try:
            stand.save_token(token)
        except OSError as e:
            return reply(500, False, f"Не удалось сохранить ключ: {e}")
        stand.token, stand.pair_code = token, None
    print(f"Стенд {stand.no} привязан к серверу.", flush=True)
    return reply(200, True, "Стенд привязан")


def lan_addresses() -> list[str]:
    """IPv4-адрес компьютера в сети — что вводить на сайте в «Адрес агента».

    Основной — тот, через который идёт маршрут по умолчанию; остальные (Docker, VPN, виртуальные
    адаптеры) только сбивали бы с толку, поэтому они — лишь если основной не определился.
    """
    try:
        # UDP connect ничего не отправляет: только выбирает адрес, с которого пошли бы пакеты наружу
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            primary = s.getsockname()[0]
            if not primary.startswith(("127.", "0.")):
                return [primary]
    except OSError:
        pass
    found = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = str(info[4][0])
            if not ip.startswith("127.") and ip not in found:
                found.append(ip)
    except OSError:
        pass
    return found


@router.get("/pair")
def pair_status(stand: Stand = Depends(authorized_or_local)):
    """Код привязки и адрес стенда; привязан — code: null."""
    return {"paired": bool(stand.token), "code": stand.pair_code, "port": PORT, "path": stand.prefix,
            "addresses": lan_addresses()}


@router.post("/flash", dependencies=[Depends(local_page)])
def flash(file: UploadFile = File(...), stand: Stand = Depends(get_stand)):
    """Проверочная прошивка со страницы агента (без ключа, только с этого компьютера)."""
    return flash_response(stand.start_flash(file), stream=False)


app.include_router(router)
app.include_router(router, prefix="/{stand_no:int}")


# ---------- Страница агента: настройка стендов (только с этого компьютера) ----------

def device_row(cameras: list[dict]) -> list[dict]:
    """Камеры для списка: одинаковые названия различаются номером, видно, чья камера."""
    names: dict[str, int] = {}
    for c in cameras:
        names[c["name"]] = names.get(c["name"], 0) + 1
    seen: dict[str, int] = {}
    rows = []
    for c in cameras:
        seen[c["name"]] = seen.get(c["name"], 0) + 1
        label = c["name"] if names[c["name"]] == 1 else f"{c['name']} №{seen[c['name']]}"
        owner = next((s.no for s in stands.values() if spec_matches(s.camera.spec, c)), None)
        rows.append({"name": c["name"], "label": label, "path": c["path"], "stand": owner})
    return rows


def scan_cable(cable: str) -> list[dict] | None:
    """Кто отвечает на кабеле; None — не опрашивали (на нём идёт прошивка)."""
    owner = next((s for s in stands.values() if s.cable == cable), None)
    if owner is None:
        return scan_chain(cable)[0]
    if owner.lock.locked() or not owner.jtag_lock.acquire(blocking=False):
        return None
    try:
        return scan_chain(cable)[0]
    finally:
        owner.jtag_lock.release()


@app.get("/api/state", dependencies=[Depends(local_page)])
def page_state():
    return {
        "port": PORT,
        "addresses": lan_addresses(),
        "quartus": {"path": QUARTUS, "exists": os.path.isfile(QUARTUS)},
        "max_stands": MAX_STANDS,
        "stands": [s.summary() for s in stands.values()],
    }


@app.get("/api/devices", dependencies=[Depends(local_page)])
def page_devices(scan: bool = Query(True)):
    """Подключённые камеры и программаторы (с ПЛИС, которые на них отвечают) — для выбора у стендов.
    scan=0 — без опроса цепочек JTAG (devices: null): быстро, когда нужны только владельцы."""
    cables, out = get_cables()
    rows = []
    for cable in cables:
        owner = next((s.no for s in stands.values() if s.cable == cable), None)
        rows.append({"name": cable, "stand": owner, "devices": scan_cable(cable) if scan else None})
    return {
        "cameras": device_row(list_cameras()),
        "cables": rows,
        "cables_error": None if cables else (out.strip() or "quartus_pgm ничего не вывел"),
    }


def free_cable(cables: list[str]) -> str:
    used = {s.cable for s in stands.values()}
    return next((c for c in cables if c not in used), "")


def free_camera(cameras: list[dict]) -> dict | None:
    for c in cameras:
        if not any(spec_matches(s.camera.spec, c) for s in stands.values()):
            return {"name": c["name"], "path": c["path"]}
    return None


@app.post("/api/stands", dependencies=[Depends(local_page)])
def add_stand():
    """Новый стенд: свободный номер, первый незанятый программатор и камера."""
    with config_lock:
        free = [n for n in range(2, MAX_STANDS + 1) if n not in stands]
        if not free:
            return reply(409, False, f"На одном компьютере — не больше {MAX_STANDS} стендов.")
        cables, _ = get_cables()
        cameras = list_cameras()
        first = stands[1]
        if len(stands) == 1 and not first.cable and cables:
            # стенд 1 прошивал «единственный» кабель — теперь у каждого стенда должен быть свой
            first.cable = cables[0]
            first.jtag = sorted(d["id"] for d in (scan_cable(first.cable) or []))
        for s in stands.values():
            # камера по номеру (CAMERA_INDEX) → по названию и порту: номер может смениться, когда камер несколько
            match = next((c for c in cameras if "index" in (s.camera.spec or {}) and spec_matches(s.camera.spec, c)), None)
            if match:
                s.camera.spec = {"name": match["name"], "path": match["path"]}
        stand = Stand(free[0], free_cable(cables), free_camera(cameras))
        if stand.cable:
            stand.jtag = sorted(d["id"] for d in (scan_cable(stand.cable) or []))
        stands[stand.no] = stand
        stands_sorted = dict(sorted(stands.items()))
        stands.clear()
        stands.update(stands_sorted)
        save_stands()
        stand.load_token()
    return stand.summary()


def _camera_spec(value) -> dict | None:
    if value is None:
        return None
    if not isinstance(value, dict) or not (value.get("path") or value.get("name")):
        raise HTTPException(422, "Неверный выбор камеры")
    return {"name": str(value.get("name") or ""), "path": str(value.get("path") or "")}


@app.patch("/api/stands/{no}", dependencies=[Depends(local_page)])
def update_stand(no: int, body: dict):
    """Выбор программатора ("cable") и камеры ("camera": {name, path} или null) у стенда."""
    with config_lock:
        stand = stands.get(no)
        if stand is None:
            raise HTTPException(404, "Стенда с таким номером нет")
        if "cable" in body:
            cable = str(body["cable"] or "").strip()
            other = next((s.no for s in stands.values() if s is not stand and cable and s.cable == cable), None)
            if other:
                return reply(409, False, f"Этот программатор уже у стенда {other}.")
            if not cable and len(stands) > 1:
                return reply(422, False, "Когда стендов несколько, у каждого должен быть свой программатор.")
            if stand.lock.locked():
                return reply(409, False, "Идёт прошивка — выберите программатор после неё.")
            stand.cable = cable
            # запоминаем, какая ПЛИС на нём отвечает: если кабели поменяются местами, проверка это заметит
            stand.jtag = sorted(d["id"] for d in (scan_cable(cable) or [])) if cable else []
        if "camera" in body:
            spec = _camera_spec(body["camera"])
            if spec and spec["path"]:
                other = next((s.no for s in stands.values() if s is not stand and s.camera.spec
                              and (s.camera.spec.get("path") or "").lower() == spec["path"].lower()), None)
                if other:
                    return reply(409, False, f"Эта камера уже у стенда {other}.")
            stand.camera.set_spec(spec)
        save_stands()
    return stand.summary()


@app.delete("/api/stands/{no}", dependencies=[Depends(local_page)])
def delete_stand(no: int):
    """Стенд убирается с компьютера вместе с ключом. Стенд 1 не удаляется — это корень адреса."""
    with config_lock:
        stand = stands.get(no)
        if stand is None:
            raise HTTPException(404, "Стенда с таким номером нет")
        if no == 1:
            return reply(409, False, "Стенд 1 удалить нельзя — его можно только отвязать от сервера.")
        if stand.lock.locked():
            return reply(409, False, "Идёт прошивка — удалите стенд после неё.")
        stand.camera.stop()
        stand.token_file.unlink(missing_ok=True)
        del stands[no]
        save_stands()
    print(f"Стенд {no} удалён с этого компьютера.", flush=True)
    return {"ok": True}


@app.post("/api/stands/{no}/unpair", dependencies=[Depends(local_page)])
def unpair_stand(no: int):
    stand = stands.get(no)
    if stand is None:
        raise HTTPException(404, "Стенда с таким номером нет")
    if stand.fixed_token:
        return reply(409, False, "Ключ стенда задан в AGENT_TOKEN — уберите его из настроек агента.")
    stand.unpair()
    return stand.summary()


@app.get("/api/quartus", dependencies=[Depends(local_page)])
def quartus_found():
    return {"path": QUARTUS, "exists": os.path.isfile(QUARTUS), "found": find_quartus()}


@app.put("/api/quartus", dependencies=[Depends(local_page)])
def quartus_set(body: dict):
    """Путь к quartus_pgm — общий для всех стендов компьютера."""
    global QUARTUS
    path = str(body.get("path") or "").strip().strip('"')
    if not path:
        return reply(422, False, "Укажите путь к quartus_pgm.")
    if not os.path.isfile(path):
        return reply(422, False, f"Файл не найден: {path}")
    with config_lock:
        QUARTUS = path
        if AGENT_CONFIG:
            set_env_value(Path(AGENT_CONFIG), "QUARTUS_PGM", path)
        else:
            save_stands()
    return {"path": QUARTUS, "exists": True}


@app.get("/")
def index(request: Request):
    if not is_local(request):
        raise HTTPException(404)
    return FileResponse(HTML, headers={"Cache-Control": "no-cache"})


@app.get("/{stand_no:int}")
def stand_page(stand_no: int, request: Request):
    """Адрес стенда 2 (…/2), открытый в браузере на этом компьютере, — страница агента на его вкладке."""
    if not is_local(request):
        raise HTTPException(404)
    return RedirectResponse(f"/#{stand_no}")


@app.get("/static/{name}")
def static_file(name: str, request: Request):
    path = STATIC_DIR / name
    if not is_local(request) or not re.fullmatch(r"[\w.-]+", name) or name.startswith(".") or not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, headers={"Cache-Control": "max-age=86400"})


LOG_LIMIT = 1024 * 1024   # журнал больше этого при запуске начинается заново


def log_to_file() -> None:
    """У exe без консоли (Windows) нет stdout и stderr: вывод — в agent-<порт>.log."""
    if sys.stdout is not None and sys.stderr is not None:
        return
    AGENT_DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = AGENT_DATA_DIR / f"agent-{PORT}.log"
    big = path.exists() and path.stat().st_size > LOG_LIMIT
    log = open(path, "w" if big else "a", encoding="utf-8", errors="replace", buffering=1)  # noqa: SIM115
    sys.stdout = sys.stderr = log
    print(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')} агент запущен, порт {PORT}", flush=True)


def unpair_cli(args: list[str]) -> None:
    """--unpair — ключи всех стендов, --unpair=2 — только стенда 2."""
    arg = next(a for a in args if a.startswith("--unpair"))
    _, _, which = arg.partition("=")
    chosen = [stands[int(which)]] if which.isdigit() and int(which) in stands else list(stands.values())
    for stand in chosen:
        stand.token_file.unlink(missing_ok=True)
        print(f"Стенд {stand.no}: ключ удалён ({stand.token_file}). При запуске агент покажет новый код привязки.")
    if ENV_TOKEN:
        print("Внимание: задан AGENT_TOKEN — пока он задан, стенд 1 по коду не привязывается.")


if __name__ == "__main__":
    log_to_file()
    if any(a.startswith("--unpair") for a in sys.argv[1:]):
        unpair_cli(sys.argv[1:])
        sys.exit(0)
    # журнал запросов (backend проверяет стенд каждые 30 с) не нужен в файле установленного агента
    uvicorn.run(app, host="0.0.0.0", port=PORT, access_log=not FROZEN)
