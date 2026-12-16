"""hosts.json — единственный источник плат.

Формат — объект «код платы → настройки»:

    {"board-1": {"url": "http://10.0.0.11:9000", "token": "…", "enabled": true, "chip": "5CGXFC5C6F27C7"}}

url и token — адрес агента на компьютере стенда и его ключ (AGENT_TOKEN агента),
enabled — видят ли плату студенты, chip — маркировка ПЛИС (необязательно, см. app/chips.py). От платы в базе хранится только код (boards.board_code):
он связывает файл с сеансами и журналом; строка в boards создаётся сама (ensure_boards).

Файл меняют и сайт (администратор добавляет, включает и отключает платы), и человек руками,
поэтому он перечитывается при каждом изменении (по mtime), а пишется атомарно и под блокировкой.

Старый формат — список {"board_code", "board_url", "board_token", "is_enabled"} — читается;
при первом изменении с сайта файл переписывается в новом.
"""
import fcntl
import json
import logging
import os
import secrets
import tempfile
import threading
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlsplit

from app.chips import CHIP_RE

log = logging.getLogger(__name__)

HOSTS_FILE = Path(os.environ.get("HOSTS_FILE", "hosts.json"))
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}
READ_ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError)


def agent_address(url: str) -> str:
    """Адрес агента в одном виде, чтобы сравнивать: без схемы, регистра и «/» в конце,
    localhost = 127.0.0.1, порт по умолчанию — явно. «http://PC1:80/» и «http://pc1» — один адрес."""
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    if host in LOOPBACK_HOSTS:
        host = "localhost"
    port = parts.port or (443 if parts.scheme == "https" else 80)
    return f"{host}:{port}{parts.path.rstrip('/')}"


def host_conflicts(entries: list[dict]) -> dict[str, str]:
    """Ошибки в hosts.json: код платы → причина. Повторяющийся код или один адрес агента
    у разных плат (иначе два студента прошивали бы одну физическую плату), непонятная модель ПЛИС."""
    codes = Counter(e["board_code"] for e in entries)
    by_address: dict[str, list[str]] = {}
    for e in entries:
        by_address.setdefault(agent_address(e["board_url"]), []).append(e["board_code"])
    errors = {code: "Код платы повторяется в hosts.json" for code, n in codes.items() if n > 1}
    for e in entries:
        if e.get("chip") and not CHIP_RE.match(e["chip"]):
            errors.setdefault(e["board_code"], f"Непонятная модель ПЛИС «{e['chip']}» — нужна маркировка чипа из Quartus")
    for same in by_address.values():
        if len(same) > 1:
            for code in same:
                others = sorted({c for c in same if c != code})
                errors.setdefault(code, f"Тот же адрес агента у {', '.join(others)}" if others else "Адрес агента повторяется")
    return errors


def _entries(text: str) -> list[dict]:
    """Платы из текста файла (любого формата) в одном виде; повторы кодов сохраняются,
    чтобы host_conflicts их заметил (json.loads сам оставил бы только последний)."""
    raw = json.loads(text, object_pairs_hook=lambda pairs: pairs)
    if isinstance(raw, list) and all(isinstance(item, list) for item in raw):
        # старый формат: список объектов (объекты разобраны в списки пар)
        items = [dict(item) for item in raw]
        return [
            {
                "board_code": item["board_code"],
                "board_url": item["board_url"],
                "board_token": item.get("board_token") or "",
                "is_enabled": item.get("is_enabled", True) is not False,
                "chip": _chip(item.get("chip")),
            }
            for item in items
        ]
    if isinstance(raw, list):
        # объект верхнего уровня: список пар (код, настройки)
        return [
            {
                "board_code": code,
                "board_url": dict(value)["url"],
                "board_token": dict(value).get("token") or "",
                "is_enabled": dict(value).get("enabled", True) is not False,
                "chip": _chip(dict(value).get("chip")),
            }
            for code, value in raw
        ]
    raise ValueError("hosts.json: ожидается объект «код платы → настройки»")


def _chip(value) -> str | None:
    """Маркировка ПЛИС из файла; пусто — чип по умолчанию. Неверную отмечает host_conflicts."""
    if value in (None, ""):
        return None
    return str(value).strip().upper()


class Hosts(NamedTuple):
    #: все платы из файла (и с ошибками), код → {board_code, board_url, board_token, is_enabled, chip}
    boards: dict[str, dict]
    #: платы с ошибками: код → причина; такие платы не используются
    errors: dict[str, str]


_cache: dict = {"key": None, "value": None}
_cache_lock = threading.Lock()


def read() -> Hosts:
    """Содержимое hosts.json; перечитывается, только если файл изменился.
    FileNotFoundError — файла нет; ValueError/KeyError/TypeError — файл испорчен."""
    st = HOSTS_FILE.stat()
    key = (st.st_mtime_ns, st.st_size, st.st_ino)
    with _cache_lock:
        if _cache["key"] == key:
            return _cache["value"]
    entries = _entries(HOSTS_FILE.read_text(encoding="utf-8"))
    errors = host_conflicts(entries)
    for code, reason in sorted(errors.items()):
        log.error("%s: плата %s не используется — %s", HOSTS_FILE.name, code, reason)
    value = Hosts({e["board_code"]: e for e in entries}, errors)
    with _cache_lock:
        _cache.update(key=key, value=value)
    return value


def load_hosts() -> dict[str, dict]:
    """Платы, которые можно использовать: из hosts.json без ошибочных (включённые и отключённые)."""
    hosts = read()
    return {code: e for code, e in hosts.boards.items() if code not in hosts.errors}


def host_errors() -> dict[str, str]:
    """Ошибки hosts.json: код платы → причина (пусто, если файла нет или он не читается)."""
    try:
        return read().errors
    except READ_ERRORS:
        return {}


def listed_codes() -> list[str]:
    """Все коды плат из файла, и с ошибками (пусто, если файла нет или он не читается)."""
    try:
        return sorted(read().boards)
    except READ_ERRORS:
        return []


# ---------- запись ----------

_write_lock = threading.Lock()


@contextmanager
def editing() -> Iterator[dict[str, dict]]:
    """Изменить hosts.json: отдаёт словарь «код → {url, token, enabled[, chip]}», после блока пишет его.
    Блокировка — от одновременной записи из нескольких процессов; запись атомарная
    (временный файл и переименование), права 600 — в файле токены."""
    lock_path = HOSTS_FILE.with_name(HOSTS_FILE.name + ".lock")
    with _write_lock, open(lock_path, "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            try:
                entries = _entries(HOSTS_FILE.read_text(encoding="utf-8"))
            except FileNotFoundError:
                entries = []
            data = {
                e["board_code"]: {
                    "url": e["board_url"], "token": e["board_token"], "enabled": e["is_enabled"],
                    **({"chip": e["chip"]} if e["chip"] else {}),
                }
                for e in entries
            }
            yield data
            _write(data)
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def _write(data: dict[str, dict]) -> None:
    fd, tmp = tempfile.mkstemp(dir=HOSTS_FILE.parent, prefix=".hosts-", suffix=".json")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(dict(sorted(data.items())), f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, HOSTS_FILE)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    with _cache_lock:
        _cache.update(key=None, value=None)


def new_token() -> str:
    """Ключ агента: длинный случайный, придумывать руками не нужно."""
    return secrets.token_urlsafe(32)
