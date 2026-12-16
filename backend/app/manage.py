"""Администрирование из консоли (внутри контейнера backend):

    python -m app.manage create-user <почта ТПУ> [--admin] [--name "Фамилия Имя Отчество"]
    python -m app.manage set-role <почта> student|admin
    python -m app.manage list-users
    python -m app.manage add-board <код> <адрес агента> <код привязки> [--chip EP3C25F324C8]
    python -m app.manage list-boards   # платы и ошибки в их настройке (например, нет ключа)

Регистрации на сайте нет: учётные записи заводит администратор сервера. Почта (@tpu.ru,
можно без домена: ivanov или ivanov@tpu.ru) и пароль — от учётной записи ТПУ; в БД хранится только хеш пароля (Argon2). Пароль для create-user
спрашивается в терминале или читается из stdin (--password-stdin).
"""
import argparse
import getpass
import sys

import psycopg

from app.db import connect
from app.emails import to_email, to_login
from app.security import hash_password

# roles из миграции 0006
ROLES = {"student": 0, "admin": 1}
ROLE_NAMES = {"student": "студент", "admin": "администратор"}


def email_login(value: str) -> str | None:
    """Почта из командной строки → логин в БД; ошибка — печатает и возвращает None."""
    try:
        return to_login(value)
    except ValueError as e:
        print(e, file=sys.stderr)
        return None


def set_role(email: str, role: str) -> int:
    login = email_login(email)
    if login is None:
        return 1
    with connect() as conn:
        row = conn.execute(
            "UPDATE users SET role_id = %s WHERE login = %s RETURNING user_id", (ROLES[role], login)
        ).fetchone()
    if row is None:
        print(f"Пользователь {to_email(login)} не найден", file=sys.stderr)
        return 1
    print(f"{to_email(login)}: роль {role}")
    return 0


def create_user(email: str, role: str, name: str, password_stdin: bool) -> int:
    login = email_login(email)
    if login is None:
        return 1
    if password_stdin:
        password = sys.stdin.readline().rstrip("\n")
    else:
        password = getpass.getpass("Пароль ТПУ: ")
        if password != getpass.getpass("Ещё раз: "):
            print("Пароли не совпадают", file=sys.stderr)
            return 1
    if not password:
        print("Пустой пароль", file=sys.stderr)
        return 1
    try:
        with connect() as conn:
            conn.execute(
                "INSERT INTO users (login, password_hash, role_id, full_name) VALUES (%s, %s, %s, %s)",
                (login, hash_password(password), ROLES[role], name.strip()),
            )
    except psycopg.errors.UniqueViolation:
        print(f"Почта {to_email(login)} уже занята", file=sys.stderr)
        return 1
    print(f"Создан {ROLE_NAMES[role]} {to_email(login)}")
    return 0


def list_users() -> int:
    with connect() as conn:
        rows = conn.execute(
            "SELECT u.login, r.role_name, u.full_name, u.is_active FROM users u "
            "JOIN roles r ON r.role_id = u.role_id ORDER BY u.role_id DESC, u.login"
        ).fetchall()
    for login, role, name, active in rows:
        print(f"{to_email(login):32} {role:8} {name}{'' if active else '  (отключён)'}")
    return 0


def add_board(code: str, url: str, pair_code: str | None, chip: str | None = None, token_stdin: bool = False) -> int:
    """Привязывает агента по коду с экрана стенда: плата — в базу, ключ — в hosts.json.
    С token_stdin — без привязки: ключ, заданный агенту в AGENT_TOKEN, читается из stdin."""
    import re

    from app.chips import DEFAULT_CHIP, normalize_chip
    from app.pairing import PairError, normalize_code
    from app.pairing import add_board as pair_and_add

    url = url.strip().rstrip("/")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", code):
        print("Код платы — латиница, цифры, «.», «_», «-»", file=sys.stderr)
        return 1
    if not url.startswith(("http://", "https://")):
        print("Адрес агента — вида http://10.0.0.11:9000", file=sys.stderr)
        return 1
    token = sys.stdin.readline().strip() if token_stdin else None
    if token_stdin and len(token) < 16:
        print("Ключ — не короче 16 символов", file=sys.stderr)
        return 1
    if not token_stdin and not pair_code:
        print("Нужен код привязки с экрана стенда (или --token-stdin)", file=sys.stderr)
        return 1
    try:
        pair_code = normalize_code(pair_code) if pair_code else None
        chip = normalize_chip(chip) if chip else DEFAULT_CHIP
    except ValueError as e:
        print(e, file=sys.stderr)
        return 1
    try:
        with connect() as conn:
            pair_and_add(conn, code, url, pair_code, chip, token)
    except PairError as e:
        print(e.message, file=sys.stderr)
        return 1
    print(f"Плата {code} ({chip}) добавлена, агент привязан.")
    return 0


def list_boards() -> int:
    """Платы из базы: код, адрес, чип, включена ли; платы без ключа и т. п. — в stderr."""
    from app import hosts
    from app.chips import board_chip

    data = hosts.read()
    for code, e in sorted(data.boards.items()):
        print(f"{code:16} {e['board_url']:40} {board_chip(e):16} {'включена' if e['is_enabled'] else 'отключена'}")
    for code, reason in sorted(data.errors.items()):
        print(f"Ошибка: {code} не используется — {reason}", file=sys.stderr)
    return 1 if data.errors else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.manage")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("set-role", help="назначить роль")
    p.add_argument("login", metavar="email", help="почта @tpu.ru (можно без домена)")
    p.add_argument("role", choices=list(ROLES))
    p = sub.add_parser("create-user", help="создать пользователя (почта и пароль ТПУ)")
    p.add_argument("login", metavar="email", help="почта @tpu.ru (можно без домена)")
    p.add_argument("--admin", action="store_true", help="администратор (иначе студент)")
    p.add_argument("--name", default="", help="ФИО")
    p.add_argument("--password-stdin", action="store_true")
    sub.add_parser("list-users", help="список пользователей")
    p = sub.add_parser("add-board", help="привязать агента по коду и добавить плату")
    p.add_argument("code", help="код платы, например board-7")
    p.add_argument("url", help="адрес агента, например http://10.0.0.17:9000")
    p.add_argument("pair_code", nargs="?", help="код привязки, который агент показывает на компьютере стенда")
    p.add_argument("--token-stdin", action="store_true",
                   help="без привязки: ключ, заданный агенту в AGENT_TOKEN, — из stdin")
    p.add_argument("--chip", help="маркировка ПЛИС из Quartus (по умолчанию BOARD_DEFAULT_CHIP)")
    sub.add_parser("list-boards", help="платы и ошибки в их настройке")
    args = parser.parse_args(argv)
    if args.command == "set-role":
        return set_role(args.login, args.role)
    if args.command == "create-user":
        return create_user(args.login, "admin" if args.admin else "student", args.name, args.password_stdin)
    if args.command == "add-board":
        return add_board(args.code, args.url, args.pair_code, args.chip, args.token_stdin)
    if args.command == "list-boards":
        return list_boards()
    return list_users()


if __name__ == "__main__":
    sys.exit(main())
