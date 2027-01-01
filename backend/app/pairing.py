"""Привязка агента стенда по коду: сервер создаёт ключ и передаёт его агенту (POST /pair)
вместе с шестизначным кодом, который агент показывает на компьютере стенда.

Используется админ-панелью (app/routes/admin.py) и консольной утилитой (app/manage.py).
Плата — в базе (код, адрес агента, чип), ключ — в hosts.json.
"""
import re

import httpx

from app import hosts

PAIR_TIMEOUT = 10   # агент после неверного кода отвечает с паузой в 1 секунду


class PairError(Exception):
    """Привязка не удалась; status — HTTP-код для сайта, message — что показать администратору."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def normalize_code(code: str) -> str:
    """«482 913», «482-913» → «482913»; не шесть цифр — ValueError."""
    digits = re.sub(r"[\s-]", "", code)
    if not re.fullmatch(r"\d{6}", digits):
        raise ValueError("Код привязки — шесть цифр")
    return digits


def pair_agent(url: str, code: str) -> str:
    """Передаёт агенту новый ключ; возвращает его или бросает PairError."""
    token = hosts.new_token()
    try:
        with httpx.Client(timeout=PAIR_TIMEOUT) as client:
            resp = client.post(f"{url.rstrip('/')}/pair", json={"code": code, "token": token})
    except httpx.HTTPError:
        raise PairError(502, f"Агент не отвечает по адресу {url}. Проверьте адрес и что агент запущен.") from None
    if resp.status_code == 200:
        return token
    try:
        body = resp.json()
        detail = str(body.get("output") or "")
        missing = "Стенда с таким номером нет" in str(body.get("detail") or "")
    except (ValueError, AttributeError):
        detail, missing = "", False
    if resp.status_code == 403:
        raise PairError(400, f"{detail or 'Неверный код привязки'}.")
    if resp.status_code == 409:
        raise PairError(409, "Стенд уже привязан к серверу. Чтобы привязать заново, на странице агента нажмите "
                             "«Отвязать от сервера» (или запустите агент с параметром --unpair) — он покажет новый код.")
    if missing:
        raise PairError(400, "На этом компьютере нет стенда с таким номером. Проверьте адрес агента: "
                             "его можно скопировать на странице агента, на вкладке нужного стенда.")
    if resp.status_code in (404, 405):
        raise PairError(502, "Агент на стенде не поддерживает привязку по коду — обновите его.")
    raise PairError(502, f"Агент отказал: {detail or f'HTTP {resp.status_code}'}")


def add_board(conn, code: str, url: str, pair_code: str | None, chip: str, token: str | None = None) -> int:
    """Новая плата: привязывает агента и записывает плату в базу, а ключ — в hosts.json.
    Возвращает board_id. Повторяющийся код или адрес агента — PairError(409).
    token — ключ, заданный агенту вручную (AGENT_TOKEN): тогда без привязки по коду.

    Всё в транзакции conn: если ключ не записался, плата в базу не попадёт. Добавления идут
    по очереди (advisory-блокировка), чтобы два администратора не завели одну плату дважды."""
    address = hosts.agent_address(url)
    conn.execute("SELECT pg_advisory_xact_lock(hashtext('boardcast.add_board'))")
    if conn.execute("SELECT 1 FROM boards WHERE board_code = %s", (code,)).fetchone():
        raise PairError(409, f"Плата {code} уже есть.")
    same = conn.execute("SELECT board_code FROM boards WHERE agent_address = %s", (address,)).fetchone()
    if same:
        raise PairError(409, f"Этот адрес агента уже у {same[0]}.")
    if token is None:
        token = pair_agent(url, pair_code)
    board_id = conn.execute(
        "INSERT INTO boards (board_code, agent_url, agent_address, is_enabled, chip) "
        "VALUES (%s, %s, %s, true, %s) RETURNING board_id",
        (code, url.rstrip("/"), address, chip),
    ).fetchone()[0]
    hosts.set_token(code, token)
    return board_id
