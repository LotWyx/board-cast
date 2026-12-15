"""create-user / set-role принимают почту @tpu.ru (целиком или без домена), в БД — часть до @."""
import io

import pytest

from app import manage


class FakeConn:
    def __init__(self, row=(1,)):
        self.row, self.queries = row, []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, params=()):
        self.queries.append(params)
        return self

    def fetchone(self):
        return self.row


@pytest.fixture
def conn(monkeypatch):
    c = FakeConn()
    monkeypatch.setattr(manage, "connect", lambda: c)
    monkeypatch.setattr(manage, "hash_password", lambda p: b"hash")
    return c


@pytest.mark.parametrize("email", ["Ivanov@tpu.ru", "ivanov"])
def test_create_user_by_email(conn, monkeypatch, capsys, email):
    monkeypatch.setattr("sys.stdin", io.StringIO("secret\n"))
    assert manage.main(["create-user", email, "--password-stdin", "--name", "Иванов"]) == 0
    assert conn.queries[0][0] == "ivanov"
    assert "ivanov@tpu.ru" in capsys.readouterr().out


def test_create_user_rejects_other_domain(conn, capsys):
    assert manage.main(["create-user", "ivanov@gmail.com", "--password-stdin"]) == 1
    assert conn.queries == [] and "@tpu.ru" in capsys.readouterr().err


def test_set_role_by_email(conn, capsys):
    assert manage.main(["set-role", "Ivanov@TPU.ru", "admin"]) == 0
    assert conn.queries[0] == (1, "ivanov")
    assert "ivanov@tpu.ru: роль admin" in capsys.readouterr().out
