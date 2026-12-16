"""Платы: настройки — в базе, ключи агентов — в hosts.json.

В таблице boards у платы: код (уникальный), адрес агента (уникальный), включена ли,
модель ПЛИС. В hosts.json — только ключи агентов, «код платы → ключ»:

    {"board-1": "…", "board-2": "…"}

Ключ сервер создаёт сам при привязке агента по коду (app/pairing.py), руками его
вписывать не нужно. Ключи — отдельно от базы, чтобы дамп базы не содержал секретов.
Плата в базе без ключа в файле — «агент не привязан»: её не используют, пока
администратор не привяжет агента заново. Ключ в файле без платы в базе не используется.

Старый формат файла (объект «код → {url, token, enabled, chip}» или список
{board_code, board_url, board_token, is_enabled}) читается: ключи из него берутся сразу,
а адреса и прочее при запуске сервера переносятся в базу (import_legacy), после чего
файл переписывается в новом виде.
"""
import fcntl
import json
import logging
import os
import secrets
import tempfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import NamedTuple
from urllib.parse import urlsplit

import psycopg

from app.chips import CHIP_RE

log = logging.getLogger(__name__)

HOSTS_FILE = Path(os.environ.get("HOSTS_FILE", "hosts.json"))
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}
# Файл ключей испорчен или база недоступна
READ_ERRORS = (OSError, ValueError, KeyError, TypeError, AttributeError, psycopg.Error)

NOT_PAIRED = "Агент не привязан: нет ключа в hosts.json. Удалите стенд и добавьте заново с кодом привязки."


def agent_address(url: str) -> str:
    """Адрес агента в одном виде, чтобы сравнивать: без схемы, регистра и «/» в конце,
    localhost = 127.0.0.1, порт по умолчанию — явно. «http://PC1:80/» и «http://pc1» — один адрес."""
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    if host in LOOPBACK_HOSTS:
        host = "localhost"
    port = parts.port or (443 if parts.scheme == "https" else 80)
    return f"{host}:{port}{parts.path.rstrip('/')}"


def new_token() -> str:
    """Ключ агента: длинный случайный, придумывать руками не нужно."""
    return secrets.token_urlsafe(32)


# ---------- hosts.json: ключи агентов ----------

def _legacy_entry(code, url, token, enabled, chip) -> dict:
    return {
        "board_code": str(code),
        "board_url": str(url),
        "board_token": str(token or ""),
        "is_enabled": enabled is not False,
        "chip": (str(chip).strip().upper() or None) if chip else None,
    }


def _parse(text: str) -> tuple[dict[str, str], list[dict] | None]:
    """Текст файла → (код → ключ, записи старого формата с адресами или None)."""
    raw = json.loads(text)
    if isinstance(raw, list):
        # самый старый формат: список объектов
        entries = [
            _legacy_entry(i["board_code"], i["board_url"], i.get("board_token"), i.get("is_enabled", True), i.get("chip"))
            for i in raw
        ]
    elif not isinstance(raw, dict):
        raise TypeError("hosts.json: ожидается объект «код платы → ключ агента»")
    elif any(isinstance(value, dict) for value in raw.values()):
        # формат прошлой версии: код → {url, token, enabled, chip}
        entries = [
            _legacy_entry(code, v["url"], v.get("token"), v.get("enabled", True), v.get("chip"))
            for code, v in raw.items()
        ]
    else:
        if not all(isinstance(value, str) for value in raw.values()):
            raise TypeError("hosts.json: ключ агента — строка")
        return {str(code): value for code, value in raw.items() if value}, None
    return {e["board_code"]: e["board_token"] for e in entries if e["board_token"]}, entries


_cache: dict = {"key": None, "value": None}
_cache_lock = threading.Lock()


def _read_file() -> tuple[dict[str, str], list[dict] | None]:
    """Содержимое файла (перечитывается, только если файл изменился). Нет файла — ключей нет.
    ValueError/TypeError/KeyError — файл испорчен."""
    try:
        st = HOSTS_FILE.stat()
    except FileNotFoundError:
        return {}, None
    key = (st.st_mtime_ns, st.st_size, st.st_ino)
    with _cache_lock:
        if _cache["key"] == key:
            return _cache["value"]
    value = _parse(HOSTS_FILE.read_text(encoding="utf-8"))
    with _cache_lock:
        _cache.update(key=key, value=value)
    return value


def tokens() -> dict[str, str]:
    """Ключи агентов: код платы → ключ."""
    return _read_file()[0]


_write_lock = threading.Lock()


@contextmanager
def editing_tokens() -> Iterator[dict[str, str]]:
    """Изменить ключи: отдаёт словарь «код → ключ», после блока пишет файл в новом формате.
    Блокировка — от одновременной записи из нескольких процессов; запись атомарная
    (временный файл и переименование), права 600 — в файле секреты."""
    lock_path = HOSTS_FILE.with_name(HOSTS_FILE.name + ".lock")
    with _write_lock, open(lock_path, "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            try:
                data = dict(_parse(HOSTS_FILE.read_text(encoding="utf-8"))[0])
            except FileNotFoundError:
                data = {}
            yield data
            _write(data)
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def set_token(code: str, token: str) -> None:
    with editing_tokens() as data:
        data[code] = token


def drop_token(code: str) -> None:
    with editing_tokens() as data:
        data.pop(code, None)


def _write(data: dict[str, str]) -> None:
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


# ---------- платы: база + ключи ----------

def _board_rows() -> list[tuple]:
    """(код, адрес агента, включена, чип) всех плат из базы. В тестах подменяется."""
    from app.db import connect

    with connect() as conn:
        return conn.execute(
            "SELECT board_code, agent_url, is_enabled, chip FROM boards ORDER BY board_code"
        ).fetchall()


def board_error(code: str, url: str | None, chip: str | None, keys: dict[str, str]) -> str | None:
    """Почему плату нельзя использовать; None — можно."""
    if not url:
        return "Не задан адрес агента"
    if chip and not CHIP_RE.match(chip):
        return f"Непонятная модель ПЛИС «{chip}» — нужна маркировка чипа из Quartus"
    if code not in keys:
        return NOT_PAIRED
    return None


class Hosts(NamedTuple):
    #: все платы, код → {board_code, board_url, board_token, is_enabled, chip}
    boards: dict[str, dict]
    #: платы, которые нельзя использовать: код → причина (нет адреса или ключа, неверный чип)
    errors: dict[str, str]


def read() -> Hosts:
    """Платы из базы вместе с ключами из hosts.json. psycopg.Error — база недоступна,
    ValueError/TypeError/KeyError — файл ключей испорчен."""
    keys = tokens()
    boards: dict[str, dict] = {}
    errors: dict[str, str] = {}
    for code, url, enabled, chip in _board_rows():
        boards[code] = {
            "board_code": code,
            "board_url": url or "",
            "board_token": keys.get(code, ""),
            "is_enabled": bool(enabled),
            "chip": chip,
        }
        error = board_error(code, url, chip, keys)
        if error:
            errors[code] = error
    return Hosts(boards, errors)


def load_hosts() -> dict[str, dict]:
    """Платы, которые можно использовать: с адресом агента и ключом (включённые и отключённые)."""
    hosts = read()
    return {code: e for code, e in hosts.boards.items() if code not in hosts.errors}


def host_errors() -> dict[str, str]:
    """Почему плату нельзя использовать: код → причина (пусто, если база или файл недоступны)."""
    try:
        return read().errors
    except READ_ERRORS:
        return {}


def listed_codes() -> list[str]:
    """Коды всех плат из базы (пусто, если база или файл ключей недоступны)."""
    try:
        return sorted(read().boards)
    except READ_ERRORS:
        return []


# ---------- перенос из старого hosts.json ----------

def import_legacy() -> int:
    """Старый hosts.json (с адресами) → база: адрес, включена ли и чип каждой платы
    записываются в boards, затем файл переписывается в виде «код → ключ». Платы, которых
    не было в файле и на которых нет сеанса, удаляются (раньше список плат задавал файл,
    а строки в базе создавались сами). Возвращает, сколько плат перенесено; 0 — нечего."""
    from app.db import connect

    try:
        keys, entries = _parse(HOSTS_FILE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return 0
    if entries is None:
        return 0
    with connect() as conn:   # commit при выходе — до того, как файл потеряет адреса
        conn.execute(
            "DELETE FROM boards b WHERE NOT (b.board_code = ANY(%s)) "
            "AND NOT EXISTS (SELECT 1 FROM board_sessions s WHERE s.board_id = b.board_id)",
            ([e["board_code"] for e in entries],),
        )
        seen: set[str] = set()
        for e in entries:
            address = agent_address(e["board_url"])
            if e["board_code"] in seen or address in seen:
                log.error("%s: плата %s пропущена — повторяется код или адрес агента", HOSTS_FILE.name, e["board_code"])
                continue
            seen.update((e["board_code"], address))
            conn.execute(
                "INSERT INTO boards (board_code, agent_url, agent_address, is_enabled, chip) "
                "VALUES (%s, %s, %s, %s, %s) "
                "ON CONFLICT (board_code) DO UPDATE SET agent_url = EXCLUDED.agent_url, "
                "agent_address = EXCLUDED.agent_address, is_enabled = EXCLUDED.is_enabled, chip = EXCLUDED.chip",
                (e["board_code"], e["board_url"].rstrip("/"), address, e["is_enabled"], e["chip"]),
            )
    with editing_tokens() as data:
        data.clear()
        data.update(keys)
    log.info("%s: %d плат перенесено в базу, в файле остались только ключи", HOSTS_FILE.name, len(entries))
    return len(entries)
