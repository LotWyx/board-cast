"""Привязка агента стенда по коду: сервер создаёт ключ и передаёт его агенту (POST /pair)
вместе с шестизначным кодом, который агент показывает на компьютере стенда.

Используется админ-панелью (app/routes/admin.py) и консольной утилитой (app/manage.py).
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
    """Передаёт агенту новый ключ; возвращает его (для hosts.json) или бросает PairError."""
    token = hosts.new_token()
    try:
        with httpx.Client(timeout=PAIR_TIMEOUT) as client:
            resp = client.post(f"{url.rstrip('/')}/pair", json={"code": code, "token": token})
    except httpx.HTTPError:
        raise PairError(502, f"Агент не отвечает по адресу {url}. Проверьте адрес и что агент запущен.") from None
    if resp.status_code == 200:
        return token
    try:
        detail = str(resp.json().get("output") or "")
    except (ValueError, AttributeError):
        detail = ""
    if resp.status_code == 403:
        raise PairError(400, f"{detail or 'Неверный код привязки'}.")
    if resp.status_code == 409:
        raise PairError(409, "Стенд уже привязан к серверу. Чтобы привязать заново, запустите агент "
                             "с параметром --unpair — он покажет новый код.")
    if resp.status_code in (404, 405):
        raise PairError(502, "Агент на стенде не поддерживает привязку по коду — обновите его.")
    raise PairError(502, f"Агент отказал: {detail or f'HTTP {resp.status_code}'}")
