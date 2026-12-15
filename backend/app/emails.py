"""Вход по почте ТПУ: в базе хранится часть адреса до @ (users.login), домен всегда @tpu.ru.

Пользователь может ввести почту целиком (ivanov@tpu.ru) или только её начало (ivanov).
"""

EMAIL_DOMAIN = "tpu.ru"


def to_login(value: str) -> str:
    """'Ivanov@TPU.ru', ' ivanov ' → 'ivanov'. ValueError — почта не @tpu.ru или пустая."""
    value = value.strip().lower()
    local, at, domain = value.partition("@")
    if at and domain != EMAIL_DOMAIN:
        raise ValueError(f"Значение «Адрес электронной почты» должно оканчиваться на @{EMAIL_DOMAIN}.")
    if not local or "@" in domain or any(c.isspace() for c in local):
        raise ValueError("Значение «Адрес электронной почты» указано неверно.")
    return local


def to_email(login: str) -> str:
    return f"{login}@{EMAIL_DOMAIN}"


def search_login(q: str) -> str:
    """Строка поиска в админ-панели: «ivanov@tp…» ищет по логину ivanov."""
    local, at, domain = q.partition("@")
    return local if at and EMAIL_DOMAIN.startswith(domain.lower()) else q
