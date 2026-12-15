"""Администрирование из консоли (внутри контейнера backend):

    python -m app.manage create-user <логин ТПУ> [--admin] [--name "Фамилия Имя Отчество"]
    python -m app.manage set-role <логин> student|admin
    python -m app.manage list-users
    python -m app.manage sync-boards   # платы из hosts.json -> таблица boards

Регистрации на сайте нет: учётные записи заводит администратор сервера. Логин и пароль —
от учётной записи ТПУ; в БД хранится только хеш пароля (Argon2). Пароль для create-user
спрашивается в терминале или читается из stdin (--password-stdin).
"""
import argparse
import getpass
import sys

import psycopg

from app.db import connect
from app.security import hash_password

# roles из миграции 0006
ROLES = {"student": 0, "admin": 1}
ROLE_NAMES = {"student": "студент", "admin": "администратор"}


def set_role(login: str, role: str) -> int:
    with connect() as conn:
        row = conn.execute(
            "UPDATE users SET role_id = %s WHERE login = %s RETURNING user_id", (ROLES[role], login.lower())
        ).fetchone()
    if row is None:
        print(f"Пользователь {login} не найден", file=sys.stderr)
        return 1
    print(f"{login}: роль {role}")
    return 0


def create_user(login: str, role: str, name: str, password_stdin: bool) -> int:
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
                (login.lower(), hash_password(password), ROLES[role], name.strip()),
            )
    except psycopg.errors.UniqueViolation:
        print(f"Логин {login} уже занят", file=sys.stderr)
        return 1
    print(f"Создан {ROLE_NAMES[role]} {login}")
    return 0


def list_users() -> int:
    with connect() as conn:
        rows = conn.execute(
            "SELECT u.login, r.role_name, u.full_name, u.is_active FROM users u "
            "JOIN roles r ON r.role_id = u.role_id ORDER BY u.role_id DESC, u.login"
        ).fetchall()
    for login, role, name, active in rows:
        print(f"{login:24} {role:8} {name}{'' if active else '  (отключён)'}")
    return 0


def sync_boards() -> int:
    """Добавляет в БД платы, описанные в hosts.json. Доступными их сделает проверка board-worker."""
    from app.accounts import sync_boards as sync
    from app.routes.board_dialog import HOSTS_FILE

    try:
        with connect() as conn:
            codes, added = sync(conn)
    except FileNotFoundError:
        print(f"Нет файла {HOSTS_FILE}", file=sys.stderr)
        return 1
    print(f"Плат в hosts.json: {len(codes)}, добавлено в БД: {len(added)} {' '.join(added)}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.manage")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("set-role", help="назначить роль")
    p.add_argument("login")
    p.add_argument("role", choices=list(ROLES))
    p = sub.add_parser("create-user", help="создать пользователя (логин и пароль ТПУ)")
    p.add_argument("login")
    p.add_argument("--admin", action="store_true", help="администратор (иначе студент)")
    p.add_argument("--name", default="", help="ФИО")
    p.add_argument("--password-stdin", action="store_true")
    sub.add_parser("list-users", help="список пользователей")
    sub.add_parser("sync-boards", help="добавить в БД платы из hosts.json")
    args = parser.parse_args(argv)
    if args.command == "set-role":
        return set_role(args.login, args.role)
    if args.command == "create-user":
        return create_user(args.login, "admin" if args.admin else "student", args.name, args.password_stdin)
    if args.command == "sync-boards":
        return sync_boards()
    return list_users()


if __name__ == "__main__":
    sys.exit(main())
