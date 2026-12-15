import logging
from dataclasses import dataclass
from datetime import datetime

import psycopg
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.db import connect
from app.security import hash_token

log = logging.getLogger(__name__)

# auto_error=False: ошибку 401 формируем сами, с правильным заголовком WWW-Authenticate
bearer = HTTPBearer(auto_error=False)
MAX_TOKEN_LENGTH = 128  # настоящий токен — 43 символа, всё длиннее отбрасываем сразу


@dataclass
class CurrentUser:
    user_id: int
    login: str
    token_hash: bytes
    role: str = "student"  # roles.role_name: student или admin
    full_name: str = ""

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


def _unauthorized() -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED,
        "Требуется вход в систему",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer),
    x_session_id: str | None = Header(None, alias="X-Session-Id"),
) -> CurrentUser:
    """Проверяет заголовок `Authorization: Bearer <токен>` и возвращает пользователя.

    Подключается к любому эндпоинту, который доступен только после входа:
    `user: CurrentUser = Depends(get_current_user)`.
    """
    token = creds.credentials if creds is not None else x_session_id
    try:
        user = user_from_token(token)
    except psycopg.Error:
        log.exception("Ошибка БД при проверке токена")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "База данных недоступна")

    if user is None:
        # Токена нет, он просрочен, пользователь отключён — снаружи это неразличимо
        raise _unauthorized()
    return user


def user_from_token(token: str | None) -> CurrentUser | None:
    """Пользователь по токену входа или None. Ошибки БД пробрасываются (psycopg.Error).

    Отдельно от get_current_user: WebSocket передаёт токен сообщением, а не заголовком.
    """
    if not token or len(token) > MAX_TOKEN_LENGTH:
        return None
    token_hash = hash_token(token)
    with connect() as conn:
        row = conn.execute(
            "SELECT u.user_id, u.login, r.role_name, u.full_name "
            "FROM user_sessions s JOIN users u ON u.user_id = s.user_id "
            "JOIN roles r ON r.role_id = u.role_id "
            "WHERE s.token_hash = %s AND s.expires_at > now() AND u.is_active",
            (token_hash,),
        ).fetchone()
    if row is None:
        return None
    return CurrentUser(user_id=row[0], login=row[1], token_hash=token_hash, role=row[2], full_name=row[3])


def require_admin(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    """Только для администратора: управление платами, журналы подключений и входов."""
    if not user.is_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Доступно только администратору")
    return user


@dataclass
class ActiveBoardSession:
    board_session_id: int
    board_id: int
    board_code: str
    expires_at: datetime
    seconds_left: int


def get_board_session(user: CurrentUser = Depends(get_current_user)) -> ActiveBoardSession:
    """Пользователь вошёл И сейчас подключён к плате (срок сессии не истёк).

    Подключается к эндпоинтам «работы с платой» (прошивка, камера): так
    нельзя прошить плату, которую пользователь не занимал или время которой вышло.
    """
    try:
        with connect() as conn:
            row = conn.execute(
                "SELECT bs.board_session_id, bs.board_id, b.board_code, bs.expires_at, "
                "EXTRACT(EPOCH FROM (bs.expires_at - now()))::int "
                "FROM board_sessions bs JOIN boards b ON b.board_id = bs.board_id "
                "WHERE bs.user_id = %s AND bs.expires_at > now() AND b.is_available",
                (user.user_id,),
            ).fetchone()
    except psycopg.Error:
        log.exception("Ошибка БД при проверке сессии платы")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "База данных недоступна")

    # включена ли плата — решает hosts.json
    if row is None or not _board_enabled(row[2]):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Необходимо подключиться к плате.")
    return ActiveBoardSession(*row)


def _board_enabled(board_code: str) -> bool:
    from app.hosts import READ_ERRORS, load_hosts

    try:
        return bool(load_hosts().get(board_code, {}).get("is_enabled"))
    except READ_ERRORS:
        return False