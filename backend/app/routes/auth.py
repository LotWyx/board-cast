import ipaddress
import logging
import os

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from app.db import connect
from app.deps import CurrentUser, get_current_user
from app.emails import to_login
from app.ratelimit import FailureLimiter
from app.security import hash_password, new_session_token, verify_password

router = APIRouter()
log = logging.getLogger(__name__)

# Сколько живёт токен входа. Можно переопределить переменной окружения.
# Срок входа: без «Запомнить меня» — SESSION_TTL_MINUTES (12 часов; в браузере вход ещё и
# живёт только до закрытия вкладки), с галочкой — SESSION_REMEMBER_DAYS (30 дней)
SESSION_TTL_MINUTES = int(os.environ.get("SESSION_TTL_MINUTES", "720"))
SESSION_REMEMBER_DAYS = int(os.environ.get("SESSION_REMEMBER_DAYS", "30"))

# Не больше 5 неудач за 5 минут для пары (IP, логин) и 30 для одного IP
login_limiter = FailureLimiter(max_failures=5, window_seconds=300)
ip_limiter = FailureLimiter(max_failures=30, window_seconds=300)

WRONG_CREDENTIALS = "Неверный адрес электронной почты или пароль."

# Хеш для несуществующего пользователя: чтобы ответ «нет такого логина»
# занимал столько же времени, сколько «неверный пароль»
_DUMMY_HASH = hash_password("dummy-password-for-timing-only")


class LoginRequest(BaseModel):
    # почта @tpu.ru целиком или только часть до @
    login: str = Field(min_length=1, max_length=80)
    # Верхний предел защищает от запросов с огромным паролем: Argon2 на них тратит ресурсы
    password: str = Field(min_length=1, max_length=128)
    # «Запомнить меня»: вход на SESSION_REMEMBER_DAYS вместо SESSION_TTL_MINUTES
    remember: bool = False


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int  # секунды


class MeResponse(BaseModel):
    user_id: int
    login: str
    role: str  # student или admin
    full_name: str


def _client(request: Request) -> tuple[str | None, str]:
    """IP (None, если адрес не похож на IP) и User-Agent для журнала входов."""
    ip = request.client.host if request.client else None
    try:
        ip = str(ipaddress.ip_address(ip)) if ip else None
    except ValueError:
        ip = None
    return ip, request.headers.get("user-agent", "")[:300]


def _log_login(conn, user_id: int | None, login: str, event: str, request: Request) -> None:
    """Журнал входов (login_log): login, failed, logout."""
    ip, agent = _client(request)
    conn.execute(
        "INSERT INTO login_log (user_id, login, event, ip, user_agent) VALUES (%s, %s, %s, %s, %s)",
        (user_id, login[:64], event, ip, agent),
    )


def _log_failure(login: str, user_id: int | None, request: Request) -> None:
    try:
        with connect() as conn:
            _log_login(conn, user_id, login, "failed", request)
    except psycopg.Error:
        log.exception("Не удалось записать неудачный вход в журнал")


# Обычные функции (не async): FastAPI сам запускает такие в отдельном потоке,
# поэтому блокирующий psycopg и тяжёлое хеширование не вешают весь сервер.
@router.post("/login", response_model=LoginResponse)
def sign_in(data: LoginRequest, request: Request, response: Response) -> LoginResponse:
    # почта не @tpu.ru или с ошибкой — такого пользователя быть не может: отвечаем как на
    # неверный пароль (без отдельного сообщения), в журнал и счётчик неудач — то, что ввели
    try:
        login, valid = to_login(data.login), True
    except ValueError:
        login, valid = data.login.strip().lower()[:64], False
    ip = request.client.host if request.client else "unknown"
    pair_key = f"{ip}|{login}"

    # 1. Не слишком ли много неудач. Проверка идёт до пароля, поэтому
    #    во время блокировки даже верный пароль не принимается.
    wait = max(login_limiter.retry_after(pair_key), ip_limiter.retry_after(ip))
    if wait:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Слишком много неудачных попыток входа. Попробуйте позже.",
            headers={"Retry-After": str(wait)},
        )

    # 2. Ищем пользователя
    try:
        with connect() as conn:
            row = conn.execute(
                "SELECT user_id, password_hash, is_active FROM users WHERE login = %s",
                (login,),
            ).fetchone() if valid else None
    except psycopg.Error:
        log.exception("Ошибка БД при входе")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Сервер недоступен. Попробуйте позже.")

    # 3. Проверяем пароль. Хеш считается и для несуществующего логина.
    user_id = None
    if row is None:
        verify_password(data.password, _DUMMY_HASH)
        password_ok = False
    else:
        user_id, password_hash, is_active = row
        password_ok = verify_password(data.password, password_hash)

    if not password_ok:
        login_limiter.register_failure(pair_key)
        ip_limiter.register_failure(ip)
        _log_failure(login, user_id, request)
        # Одинаковый ответ для «нет логина» и «неверный пароль»: нельзя узнать, какие логины есть
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, WRONG_CREDENTIALS)

    if not is_active:
        _log_failure(login, user_id, request)
        # отдельного сообщения нет: для пользователя — как неверный пароль
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, WRONG_CREDENTIALS)

    # 4. Выдаём токен. В БД попадает только его хеш.
    token, token_hash = new_session_token()
    ttl_minutes = SESSION_REMEMBER_DAYS * 24 * 60 if data.remember else SESSION_TTL_MINUTES
    try:
        with connect() as conn:  # все команды — одна транзакция
            conn.execute(
                "DELETE FROM user_sessions WHERE user_id = %s AND expires_at <= now()",
                (user_id,),
            )
            conn.execute(
                "INSERT INTO user_sessions (user_id, token_hash, expires_at) "
                "VALUES (%s, %s, now() + make_interval(mins => %s::int))",
                (user_id, token_hash, ttl_minutes),
            )
            conn.execute("UPDATE users SET last_login_at = now() WHERE user_id = %s", (user_id,))
            _log_login(conn, user_id, login, "login", request)
    except psycopg.Error:
        log.exception("Ошибка БД при создании сессии")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "База данных недоступна")

    login_limiter.reset(pair_key)
    response.headers["Cache-Control"] = "no-store"  # токен не должен кэшироваться
    return LoginResponse(access_token=token, expires_in=ttl_minutes * 60)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def sign_out(request: Request, user: CurrentUser = Depends(get_current_user)) -> None:
    """Выход: токен перестаёт работать сразу, а не когда истечёт срок."""
    try:
        with connect() as conn:
            conn.execute("DELETE FROM user_sessions WHERE token_hash = %s", (user.token_hash,))
            _log_login(conn, user.user_id, user.login, "logout", request)
    except psycopg.Error:
        log.exception("Ошибка БД при выходе")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "База данных недоступна")


@router.get("/me", response_model=MeResponse)
def me(user: CurrentUser = Depends(get_current_user)) -> MeResponse:
    """Кто я. Удобно для проверки токена и для фронтенда."""
    return MeResponse(user_id=user.user_id, login=user.login, role=user.role, full_name=user.full_name)
