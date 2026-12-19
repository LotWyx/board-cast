"""Агент компьютера с платой: прошивка через quartus_pgm, камера.

Принимает запросы только от backend (Bearer-ключ). Локальная страница отладки
(index.html, POST /flash) включается через LOCAL_UI=1.

Привязка к серверу. Ключ хранится в файле AGENT_TOKEN_FILE (или задаётся в AGENT_TOKEN).
Пока ключа нет, агент печатает в консоль шестизначный код привязки. Администратор вводит
его на сайте («Добавить стенд»), сервер передаёт агенту новый ключ (POST /pair), агент
сохраняет его в файл. Привязать заново: python main.py --unpair (удаляет ключ).
--open — если ключа нет, открыть в браузере локальную страницу с кодом (нужен LOCAL_UI=1).

Установщик для Windows (windows/installer.iss) ставит агента как boardcast-agent.exe без
консоли. Настройки — в %ProgramData%\\BoardCast\\Agent\\agent.env (строки KEY=VALUE, переменные
окружения важнее), там же ключ и журнал agent-<порт>.log.

Несколько плат на одном компьютере — по агенту на плату: у каждого свой AGENT_PORT,
CABLE (кабель USB-Blaster), камера и QUARTUS_PGM. Ключ у каждого свой: agent-token,
а у агентов не на порту 9000 — agent-token-<порт> (в той же папке AGENT_DATA_DIR).

Камера (OpenCV) включается, пока к плате кто-то подключён (backend шлёт /camera/start
и /camera/stop) или пока кадры запрашивают (/video, /snapshot), и выключается
через CAMERA_IDLE_SECONDS после этого. Видео — MJPEG-поток /video; разрешение, качество
и частоту кадров выбирает зритель (страница подстраивает их под скорость сети).
"""
import hmac
import json
import os
import queue
import re
import secrets
import select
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
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse

try:
    import cv2
except ImportError:
    cv2 = None

# Собран PyInstaller (установщик для Windows): файлы программы — в sys._MEIPASS
FROZEN = getattr(sys, "frozen", False)
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))


def default_data_dir() -> Path:
    """Где ключ, настройки и журнал: рядом с main.py, у установленного в Windows агента — в ProgramData."""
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
# Ключ, которым backend подписывает запросы. Задан в AGENT_TOKEN — привязка по коду выключена.
# Файл ключа свой у каждого агента на компьютере: agent-token (порт 9000), agent-token-9001 и т. д.
AGENT_TOKEN_FILE = Path(
    os.environ.get("AGENT_TOKEN_FILE")
    or AGENT_DATA_DIR / ("agent-token" if PORT == DEFAULT_PORT else f"agent-token-{PORT}")
)
AGENT_TOKEN = os.environ.get("AGENT_TOKEN", "").strip() or None
PAIR_ATTEMPTS = 5          # неверных кодов подряд — и код меняется
PAIR_FAIL_DELAY = 1.0      # пауза после неверного кода: перебор миллиона кодов займёт недели
QUARTUS = os.environ.get("QUARTUS_PGM", r"D:\quartus\bin64\quartus_pgm.exe")
CABLE = os.environ.get("CABLE", "")
MAX_SIZE = 50 * 1024 * 1024
TIMEOUT = 120
SCAN_TIMEOUT = 20     # опрос цепочки JTAG (quartus_pgm -a) при проверке стенда
# Камера: номер (0 — первая, 1 — вторая) или путь к устройству (/dev/video0). off — камеры нет.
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
# Локальная страница отладки (index.html + /flash) только для запросов с 127.0.0.1/::1.
# Выключена по умолчанию: за reverse proxy на той же машине все запросы выглядят локальными.
LOCAL_UI = os.environ.get("LOCAL_UI", "0") == "1"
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


class CameraStream:
    """Захват кадров с камеры в отдельном потоке; последний кадр (декодированный) — в self.image.

    JPEG кодируется по запросу (jpeg()) под разрешение и качество зрителя и запоминается
    до следующего кадра: кадры, которые никто не смотрит, не кодируются вовсе.
    Ошибки не роняют агента: текст пишется в self.error, камера открывается заново
    каждые CAMERA_RETRY_SECONDS, пока её не выключат.
    """

    def __init__(self, src: int | str | None = 0):
        self.src = src            # None — камера не настроена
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
        return self.src is not None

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
        backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
        cap = cv2.VideoCapture(self.src, backend)
        if not cap.isOpened():
            cap.release()
            return None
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
            keep_frame_rate(self.src)
        self.mode = camera_mode(cap)
        print(f"Камера {self.src}: {self.mode}", flush=True)
        return cap

    def _run(self, gen: int):
        while self._alive(gen):
            cap = self._open()
            if cap is None:
                self._fail(gen, f"Не удалось открыть камеру {self.src}. Проверьте подключение камеры, "
                                f"занятость другой программой и значение CAMERA_INDEX.")
            else:
                try:
                    self._update(gen, cap)
                finally:
                    cap.release()
            # повтор после ошибки; stop() прерывает ожидание
            deadline = time.monotonic() + CAMERA_RETRY_SECONDS
            while self._alive(gen) and time.monotonic() < deadline:
                time.sleep(0.2)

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
            self.changed.notify_all()

    def touch(self):
        """Кадры кто-то смотрит: включить камеру и не выключать ещё CAMERA_IDLE_SECONDS."""
        self.last_view = time.monotonic()
        self.start()

    def wanted(self) -> bool:
        return self.session or time.monotonic() - self.last_view < CAMERA_IDLE_SECONDS

    def watch(self):
        """Фоновый поток: включает и выключает камеру по сеансу и зрителям."""
        while True:
            if self.wanted():
                self.start()
            elif self.running:
                self.stop()
            time.sleep(1)

    def state(self) -> dict:
        with self.lock:
            fresh = self.image is not None and time.time() - self.frame_time < CAMERA_STALL_SECONDS
            return {
                "enabled": self.enabled,
                "session": self.session,
                "running": self.running,
                "ok": fresh,
                "error": self.error if self.enabled else "Камера не настроена (CAMERA_INDEX=off)",
                "mode": self.mode,
            }


def camera_mode(cap) -> str:
    """«1280×720 MJPG 30 кадр/с» — что камера выдаёт после настройки (несжатый формат = мало кадров)."""
    code = int(cap.get(cv2.CAP_PROP_FOURCC))
    fourcc = "".join(chr((code >> 8 * i) & 0xFF) for i in range(4)).strip("\0 ") or "?"
    fps = cap.get(cv2.CAP_PROP_FPS)
    mode = f"{int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))}×{int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))} {fourcc}"
    return f"{mode} {fps:.0f} кадр/с" if fps > 0 else mode


V4L2_CID_EXPOSURE_AUTO_PRIORITY = 0x009A0903   # exposure_dynamic_framerate
VIDIOC_S_CTRL = 0xC008561C                     # _IOWR('V', 28, struct v4l2_control)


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


def camera_source(value: str) -> int | str | None:
    if value.lower() in ("", "off", "none", "-1"):
        return None
    return int(value) if value.isdigit() else value


camera = CameraStream(camera_source(CAMERA_INDEX))


# ---------- Привязка к серверу ----------

pair_lock = threading.Lock()
pair_code: str | None = None     # код, который вводит администратор; None — агент привязан
pair_failures = 0


def load_token() -> None:
    """Ключ из AGENT_TOKEN или файла; нет ключа — новый код привязки."""
    global AGENT_TOKEN
    if not AGENT_TOKEN:
        try:
            AGENT_TOKEN = AGENT_TOKEN_FILE.read_text(encoding="utf-8").strip() or None
        except FileNotFoundError:
            AGENT_TOKEN = None
    if AGENT_TOKEN:
        print(f"Стенд привязан к серверу (порт {PORT}).", flush=True)
    else:
        new_pair_code()


def new_pair_code() -> None:
    global pair_code, pair_failures
    pair_code = f"{secrets.randbelow(10**6):06d}"
    pair_failures = 0
    print(f"\n  Код привязки стенда: {pair_code[:3]} {pair_code[3:]}\n"
          f"  Введите его на сайте: Стенды → ⋯ → Добавить стенд (адрес агента — порт {PORT}).\n"
          f"  Ключ будет сохранён в {AGENT_TOKEN_FILE}\n", flush=True)


def save_token(token: str) -> None:
    """Атомарно, права 600: в файле секрет."""
    AGENT_TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=AGENT_TOKEN_FILE.parent, prefix=".agent-token-")
    try:
        os.chmod(tmp, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(token + "\n")
        os.replace(tmp, AGENT_TOKEN_FILE)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


@asynccontextmanager
async def lifespan(_app):
    load_token()
    if OPEN_PAGE and pair_code and LOCAL_UI:
        # сервер начнёт принимать запросы чуть позже, чем закончится lifespan
        threading.Timer(1.5, webbrowser.open, [f"http://localhost:{PORT}/"]).start()
    if camera.enabled:
        threading.Thread(target=camera.watch, daemon=True).start()
    yield
    camera.stop()


app = FastAPI(lifespan=lifespan)
lock = threading.Lock()
# JTAG: прошивка ждёт, пока закончится опрос цепочки при проверке; проверка во время прошивки опрос пропускает
jtag_lock = threading.Lock()
status_lock = threading.Lock()
flash_status_id: int | None = None
flash_error: str | None = None

proc = None               # идущая прошивка (Popen), нужна для /abort
abort_requested = False   # abort запрошен для текущей прошивки


def reply(status, ok, output, **extra):
    return JSONResponse(status_code=status, content={"ok": ok, "output": output, **extra})


def require_token(authorization: str | None = Header(None)):
    expected = f"Bearer {AGENT_TOKEN}"
    if not AGENT_TOKEN or not authorization or not hmac.compare_digest(authorization.encode(), expected.encode()):
        raise HTTPException(401, "Неверный токен")


def is_local(request: Request):
    return LOCAL_UI and request.client is not None and request.client.host in ("127.0.0.1", "::1")


def require_token_or_local(request: Request, authorization: str | None = Header(None)):
    if not is_local(request):
        require_token(authorization)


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


def run_streaming(cmd, workdir, emit, timeout, track=False):
    """Запускает процесс и отдаёт его вывод построчно через emit. Возвращает (код, вывод, таймаут).
    track=True — процесс доступен для /abort."""
    if QUARTUS_PTY:
        return _run_pty(cmd, workdir, emit, timeout, track)
    return _run_file(cmd, workdir, emit, timeout, track)


def _run_pty(cmd, workdir, emit, timeout, track):
    """Вывод через псевдотерминал: для quartus_pgm это терминал, и строки приходят сразу.

    Читаем, пока жив сам процесс, и после его выхода забираем остаток без ожидания:
    если дочерний процесс (например, jtagd) унаследовал терминал, конца вывода не будет.
    """
    global proc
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

    if track:
        proc = p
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
        if track:
            proc = None
        os.close(master)
    out.feed(b"", final=True)
    return p.returncode, "\n".join(out.collected), timed_out


def _run_file(cmd, workdir, emit, timeout, track):
    """Вывод в файл (Windows или QUARTUS_PTY=0): файл читается по мере записи. Не PIPE:
    wait() не зависнет из-за дочерних процессов quartus_pgm, буфер канала не переполнится."""
    global proc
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
    if track:
        proc = p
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
        if track:
            proc = None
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


def cable_problem(cables: list[str]) -> str | None:
    """Почему этим агентом нельзя прошивать; None — можно. Кабель задан в CABLE (имя или номер
    из quartus_pgm -l) — он должен быть подключён; не задан — программатор должен быть один,
    иначе агент прошил бы чужую плату."""
    if not cables:
        return "Программатор не найден"
    if CABLE:
        if CABLE in cables or (CABLE.isdigit() and 1 <= int(CABLE) <= len(cables)):
            return None
        return f"Кабель «{CABLE}» из CABLE не подключён. Подключены:\n" + "\n".join(cables)
    if len(cables) > 1:
        return "Подключено несколько программаторов — укажите нужный в CABLE агента:\n" + "\n".join(cables)
    return None


# ---------- Прошивка ----------

class FlashJob:
    """Прошивка в отдельном потоке. События (dict) складываются в очередь.

    Поток сам снимает блокировку платы, поэтому обрыв соединения с backend
    не оставляет плату «занятой».
    """

    def __init__(self, data: bytes, name: str, board_id: str):
        self.data, self.name, self.board_id = data, name, board_id
        self.events: queue.Queue = queue.Queue()
        threading.Thread(target=self._run, daemon=True).start()

    def _emit(self, event: dict):
        self.events.put(event)

    def _line(self, text: str):
        self._emit({"type": "line", "text": text})

    def _run(self):
        global flash_status_id, flash_error, abort_requested
        status_id, error_message = 3, "Не удалось завершить прошивку"
        result = {"ok": False, "aborted": False, "output": "", "seconds": 0, "http_status": 500}
        try:
            cable = CABLE
            if not cable:
                cables, out = get_cables()
                problem = cable_problem(cables)
                if problem:
                    # несколько кабелей без CABLE: иначе два агента на компьютере прошивали бы одну плату
                    error_message = problem if cables else f"{problem}\n\n{out}"
                    result.update(output=error_message, http_status=503)
                    return
                cable = cables[0]
            with tempfile.TemporaryDirectory() as d:
                sof = Path(d) / "design.sof"
                sof.write_bytes(self.data)
                abort_requested = False
                t0 = time.time()
                with jtag_lock:
                    code, out, timed_out = run_streaming(
                        [QUARTUS, "-c", cable, "-m", "JTAG", "-o", f"p;{sof}"], d, self._line,
                        TIMEOUT, track=True,
                    )
                if timed_out:
                    out += "\nПревышено время ожидания quartus_pgm"
                    self._line("Превышено время ожидания quartus_pgm")
                result.update(output=out, seconds=round(time.time() - t0, 1))
                # прервана только если процесс реально не завершился успешно
                if abort_requested and code != 0:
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
            with status_lock:
                flash_status_id = status_id
                flash_error = error_message
                lock.release()
            self._emit({"type": "result", "board_id": self.board_id, "filename": self.name, **result})

    def events_until_result(self):
        while True:
            event = self.events.get()
            yield event
            if event["type"] == "result":
                return


def start_flash(file: UploadFile, board_id: str = ""):
    """Проверяет файл и занимает плату. Возвращает FlashJob или JSONResponse с ошибкой."""
    global flash_status_id, flash_error
    name = os.path.basename(file.filename or "")
    if not name.lower().endswith(".sof"):
        return reply(400, False, "Требуется файл .sof.")
    data = file.file.read(MAX_SIZE + 1)
    if not data:
        return reply(400, False, "Файл не содержит данных.")
    if len(data) > MAX_SIZE:
        return reply(413, False, "Размер файла превышает допустимый.")

    with status_lock:
        if not lock.acquire(blocking=False):
            return reply(409, False, "Плата занята. Повторите попытку через несколько секунд.")
        flash_status_id = 1
        flash_error = None
    return FlashJob(data, name, board_id)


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


@app.get("/status", dependencies=[Depends(require_token_or_local)])
def status():
    with status_lock:
        return {
            "busy": lock.locked(),
            "status_id": flash_status_id,
            "error_message": flash_error,
        }


@app.get("/check", dependencies=[Depends(require_token_or_local)])
def check():
    cables, out = get_cables()
    problem = cable_problem(cables)
    devices = None    # None — цепочку не опрашивали (нет кабеля или идёт прошивка)
    if problem is None and not lock.locked() and jtag_lock.acquire(blocking=False):
        try:
            devices, chain = scan_chain(CABLE or cables[0])
        finally:
            jtag_lock.release()
        out = f"{out}\n\n{chain}"
        if not devices:
            problem = "Программатор подключён, но плата не отвечает. Проверьте, что у неё включено питание."
    state = camera.state()
    # camera: true — кадры идут, false — ошибка камеры, null — камера сейчас выключена или не настроена
    ok_camera = True if state["ok"] else (False if state["running"] and state["error"] else None)
    return {
        "ok": problem is None,
        "cables": cables,
        "output": f"{problem}\n\n{out}" if problem else out,
        "camera": ok_camera,
        "camera_state": state,
        "devices": devices,
    }


@app.post("/upload", dependencies=[Depends(require_token)])
def upload(file: UploadFile = File(...), board_id: str = Form(""), stream: bool = Query(False)):
    """Прошивка. stream=1 — ответ NDJSON: строки лога по мере выполнения, последняя — result."""
    return flash_response(start_flash(file, board_id), stream)


@app.post("/abort", dependencies=[Depends(require_token)])
def abort():
    # Не берёт lock: иначе ждал бы окончания той самой прошивки, которую надо прервать.
    # Работает, потому что def-эндпоинты идут в разных потоках пула.
    global abort_requested
    p = proc
    if p is None or p.poll() is not None:
        return reply(409, False, "Прошивка не выполняется.")
    abort_requested = True
    p.terminate()   # на Windows это сразу жёсткое завершение
    return {"ok": True}


# ---------- Камера ----------

FIRST_FRAME_SECONDS = 8   # сколько ждать первый кадр после включения камеры


def wait_frame(last_id: int, timeout: float, not_before: float = 0.0) -> str | None:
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


def mjpeg_generator(fps: float, width: int | None = None, quality: int | None = None):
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
        error = wait_frame(last_id, timeout, not_before)
        frame, frame_id, taken_at = camera.jpeg(width, quality) if error is None else (None, 0, 0.0)
        if frame is None:
            error = error or ("Камера не передала ни одного кадра." if last_id == 0
                              else "Камера перестала отдавать кадры")
            yield mjpeg_part(json.dumps({"error": error}, ensure_ascii=False).encode(), "application/json")
            return
        last_id = frame_id
        not_before = taken_at + gap
        yield mjpeg_part(frame, timestamp=taken_at)


def require_camera():
    if not camera.enabled:
        raise HTTPException(404, "Камера не настроена")
    camera.touch()


@app.get("/video", dependencies=[Depends(require_token_or_local), Depends(require_camera)])
def video_feed(fps: float = Query(CAMERA_FPS, gt=0, le=60),
               width: int | None = Query(None, ge=160, le=3840),
               quality: int | None = Query(None, ge=20, le=95)):
    if camera.error and camera.image is None:
        raise HTTPException(503, camera.error)
    return StreamingResponse(
        mjpeg_generator(fps, width, quality),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@app.get("/snapshot", dependencies=[Depends(require_token_or_local), Depends(require_camera)])
def snapshot():
    frame = camera.get_frame()
    if frame is None:
        error = wait_frame(0, FIRST_FRAME_SECONDS)
        frame = camera.get_frame() if error is None else None
        if frame is None:
            return reply(503, False, error or "Нет кадров с камеры")
    return Response(frame, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@app.post("/camera/start", dependencies=[Depends(require_token)])
def camera_start():
    """К плате подключились: камера включается и работает до /camera/stop."""
    camera.session = True
    camera.start()
    return camera.state()


@app.post("/camera/stop", dependencies=[Depends(require_token)])
def camera_stop():
    """От платы отключились: камера выключается, если кадры больше никто не смотрит."""
    camera.session = False
    camera.last_view = 0.0
    camera.stop()
    return camera.state()


@app.post("/pair")
def pair(body: dict):
    """Сервер передаёт ключ вместе с кодом привязки, который администратор видит в консоли агента."""
    global AGENT_TOKEN, pair_code, pair_failures
    code = re.sub(r"\D", "", str(body.get("code", "")))
    token = str(body.get("token", ""))
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", token):
        return reply(422, False, "Неверный ключ")
    with pair_lock:
        if AGENT_TOKEN or pair_code is None:
            return reply(409, False, "Стенд уже привязан к серверу")
        if not hmac.compare_digest(code.encode(), pair_code.encode()):
            pair_failures += 1
            time.sleep(PAIR_FAIL_DELAY)
            if pair_failures >= PAIR_ATTEMPTS:
                new_pair_code()
                return reply(403, False, "Неверный код привязки. На стенде показан новый код")
            return reply(403, False, "Неверный код привязки")
        try:
            save_token(token)
        except OSError as e:
            return reply(500, False, f"Не удалось сохранить ключ: {e}")
        AGENT_TOKEN, pair_code = token, None
    print("Стенд привязан к серверу.", flush=True)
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


@app.get("/pair", dependencies=[Depends(require_token_or_local)])
def pair_status():
    """Код привязки и адрес агента для локальной страницы (LOCAL_UI=1); привязан — code: null."""
    return {"paired": bool(AGENT_TOKEN), "code": pair_code, "port": PORT, "addresses": lan_addresses()}


# ---------- Локальная страница отладки ----------

@app.post("/flash")
def flash(request: Request, file: UploadFile = File(...)):
    if not is_local(request):
        return reply(403, False, "Только с локального компьютера (LOCAL_UI=1), для остальных есть /upload")
    return flash_response(start_flash(file), stream=False)


@app.get("/")
def index(request: Request):
    if not is_local(request):
        raise HTTPException(404)
    return FileResponse(HTML, headers={"Cache-Control": "no-cache"})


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


if __name__ == "__main__":
    log_to_file()
    if "--unpair" in sys.argv[1:]:
        AGENT_TOKEN_FILE.unlink(missing_ok=True)
        print(f"Ключ удалён ({AGENT_TOKEN_FILE}). При запуске агент покажет новый код привязки.")
        if os.environ.get("AGENT_TOKEN"):
            print("Внимание: задан AGENT_TOKEN — пока он задан, привязка по коду не работает.")
        sys.exit(0)
    # журнал запросов (backend проверяет стенд каждые 30 с) не нужен в файле установленного агента
    uvicorn.run(app, host="0.0.0.0", port=PORT, access_log=not FROZEN)
