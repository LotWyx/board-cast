"""Агент компьютера с платой: прошивка через quartus_pgm, камера.

Принимает запросы только от backend (Bearer-токен AGENT_TOKEN). Локальная страница
отладки (index.html, POST /flash) включается через LOCAL_UI=1.
"""
import hmac
import json
import os
import queue
import re
import shlex
import subprocess
import tempfile
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse

AGENT_TOKEN = os.environ.get("AGENT_TOKEN")
QUARTUS = os.environ.get("QUARTUS_PGM", r"D:\quartus\bin64\quartus_pgm.exe")
CABLE = os.environ.get("CABLE", "")
PORT = int(os.environ.get("AGENT_PORT", "9000"))
MAX_SIZE = 50 * 1024 * 1024
TIMEOUT = 120
# Камера: аргументы входа ffmpeg, например "-f v4l2 -i /dev/video0"
# или на Windows "-f dshow -i video=USB Camera". Пусто — камеры нет.
CAMERA_INPUT = os.environ.get("CAMERA_INPUT", "")
CAMERA_FPS = os.environ.get("CAMERA_FPS", "2")
FFMPEG = os.environ.get("FFMPEG", "ffmpeg")
FRAME_PATH = Path(tempfile.gettempdir()) / f"boardcast-frame-{PORT}.jpg"
FRAME_MAX_AGE = 10  # кадр старше этого — камера считается недоступной
# Локальная страница отладки (index.html + /flash) только для запросов с 127.0.0.1/::1.
# Выключена по умолчанию: за reverse proxy на той же машине все запросы выглядят локальными.
LOCAL_UI = os.environ.get("LOCAL_UI", "0") == "1"
HTML = Path(__file__).parent / "index.html"


def camera_loop():
    """ffmpeg постоянно перезаписывает один JPEG-кадр; при сбое перезапускается."""
    cmd = [
        FFMPEG, "-loglevel", "error", "-nostdin", *shlex.split(CAMERA_INPUT),
        "-vf", f"fps={CAMERA_FPS},scale='min(1280,iw)':-2", "-q:v", "6",
        "-f", "image2", "-update", "1", "-atomic_writing", "1", "-y", str(FRAME_PATH),
    ]
    while True:
        try:
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass
        time.sleep(5)


@asynccontextmanager
async def lifespan(_app):
    if CAMERA_INPUT:
        threading.Thread(target=camera_loop, daemon=True).start()
    yield


app = FastAPI(lifespan=lifespan)
lock = threading.Lock()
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


def run(args):
    try:
        r = subprocess.run([QUARTUS, *args], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=TIMEOUT)
        return r.returncode, r.stdout + r.stderr
    except subprocess.TimeoutExpired:
        return -1, "Превышено время ожидания quartus_pgm"
    except Exception as e:
        return -1, str(e)


def run_streaming(cmd, workdir, emit, timeout, track=False):
    """Запускает процесс и отдаёт его вывод построчно через emit. Возвращает (код, вывод, таймаут).

    Вывод пишется в файл, а не в PIPE: wait() не зависнет, если у quartus_pgm
    остались дочерние процессы, и буфер канала не переполнится. Файл читается по мере записи.
    track=True — процесс доступен для /abort.
    """
    global proc
    log_path = Path(workdir) / f"out-{uuid.uuid4().hex}.log"
    collected: list[str] = []
    pos = 0
    tail = b""

    def pump(final=False):
        nonlocal pos, tail
        with open(log_path, "rb") as f:
            f.seek(pos)
            chunk = f.read()
        pos += len(chunk)
        tail += chunk
        *lines, tail = tail.split(b"\n")
        if final and tail:
            lines.append(tail)
            tail = b""
        for raw in lines:
            text = raw.decode("utf-8", errors="replace").rstrip("\r")
            collected.append(text)
            emit(text)

    with open(log_path, "wb") as log_file:
        try:
            p = subprocess.Popen(cmd, stdout=log_file, stderr=subprocess.STDOUT, cwd=workdir)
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
    return p.returncode, "\n".join(collected), timed_out


def get_cables():
    _, out = run(["-l"])
    return re.findall(r"^\s*\d+\)\s+(.+?)\s*$", out, flags=re.M), out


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
                if not cables:
                    error_message = "Программатор не найден\n\n" + out
                    result.update(output=error_message, http_status=503)
                    return
                cable = cables[0]
            with tempfile.TemporaryDirectory() as d:
                sof = Path(d) / "design.sof"
                sof.write_bytes(self.data)
                abort_requested = False
                t0 = time.time()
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
        return reply(400, False, "Нужен файл .sof")
    data = file.file.read(MAX_SIZE + 1)
    if not data:
        return reply(400, False, "Пустой файл")
    if len(data) > MAX_SIZE:
        return reply(413, False, "Файл слишком большой")

    with status_lock:
        if not lock.acquire(blocking=False):
            return reply(409, False, "Плата занята, попробуйте через несколько секунд")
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
    return {"ok": bool(cables), "cables": cables, "output": out, "camera": camera_ok()}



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
        return reply(409, False, "Прошивка не идёт")
    abort_requested = True
    p.terminate()   # на Windows это сразу жёсткое завершение
    return {"ok": True}


# ---------- Камера ----------

def camera_ok() -> bool:
    try:
        return bool(CAMERA_INPUT) and time.time() - FRAME_PATH.stat().st_mtime < FRAME_MAX_AGE
    except OSError:
        return False


@app.get("/snapshot", dependencies=[Depends(require_token_or_local)])
def snapshot():
    if not CAMERA_INPUT:
        return reply(404, False, "Камера не настроена")
    if not camera_ok():
        return reply(503, False, "Нет кадров с камеры")
    try:
        data = FRAME_PATH.read_bytes()
    except OSError:
        return reply(503, False, "Нет кадров с камеры")
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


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
    return FileResponse(HTML)


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=PORT)
