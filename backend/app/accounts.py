"""Синхронизация плат с hosts.json.

Используется админ-панелью (app/routes/admin.py) и консольной утилитой (app/manage.py).
"""


def sync_boards(conn) -> tuple[list[str], list[str]]:
    """Добавляет в БД платы из hosts.json. Возвращает (все коды в файле, добавленные).

    Новая плата включена, если в hosts.json у неё не указано "is_enabled": false; дальше
    включает и отключает её администратор. Доступной плату сделает проверка board-worker.
    FileNotFoundError, если файла нет.
    """
    from app.routes.board_dialog import load_hosts

    hosts = load_hosts()
    added = [
        code for code in sorted(hosts)
        if conn.execute(
            "INSERT INTO boards (board_code, is_enabled) VALUES (%s, %s) "
            "ON CONFLICT (board_code) DO NOTHING RETURNING board_id",
            (code, hosts[code].get("is_enabled", True) is not False),
        ).fetchone()
    ]
    return sorted(hosts), added
