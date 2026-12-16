"""hosts.json: только ключи агентов «код → ключ»; платы — в базе. Перенос из старого формата."""
import json

from _fakedb import FakeConn, hosts_on_disk, use_hosts

from app import db, hosts


def test_agent_address_normalized():
    same = ["http://PC1:80/", "http://pc1", "http://pc1/"]
    assert len({hosts.agent_address(u) for u in same}) == 1
    assert hosts.agent_address("http://localhost:9000") == hosts.agent_address("http://127.0.0.1:9000/")
    assert hosts.agent_address("http://pc1:9000") != hosts.agent_address("http://pc1:9001")


def test_board_needs_address_and_key(monkeypatch):
    use_hosts(monkeypatch, {
        "board-1": {"url": "http://pc1:9000", "token": "a"},
        "board-2": {"url": "http://pc2:9000", "token": ""},    # агент не привязан
        "board-3": {"url": None, "token": "c"},                # нет адреса
    })
    assert set(hosts.load_hosts()) == {"board-1"}
    assert hosts.load_hosts()["board-1"]["board_token"] == "a"
    assert hosts.host_errors() == {"board-2": hosts.NOT_PAIRED, "board-3": "Не задан адрес агента"}


def test_keys_reread_after_change(monkeypatch):
    path = use_hosts(monkeypatch, {"board-1": {"url": "http://pc1:9000", "token": "a"}})
    assert hosts.tokens() == {"board-1": "a"}
    path.write_text('{"board-1": "b"}')
    assert hosts.tokens() == {"board-1": "b"}


def test_set_and_drop_token(monkeypatch):
    path = use_hosts(monkeypatch, {"board-1": {"url": "http://pc1:9000", "token": "a"}})
    hosts.set_token("board-2", "b")
    assert hosts_on_disk(path) == {"board-1": "a", "board-2": "b"}
    assert oct(path.stat().st_mode & 0o777) == "0o600"
    hosts.drop_token("board-1")
    assert hosts_on_disk(path) == {"board-2": "b"}


def test_missing_file_means_no_keys(monkeypatch, tmp_path):
    monkeypatch.setattr(hosts, "HOSTS_FILE", tmp_path / "hosts.json")
    hosts._cache.update(key=None, value=None)
    assert hosts.tokens() == {}
    hosts.set_token("board-1", "a")
    assert hosts_on_disk(tmp_path / "hosts.json") == {"board-1": "a"}


def test_bad_key_type_is_error(monkeypatch):
    path = use_hosts(monkeypatch, {})
    path.write_text('{"board-1": 5}')
    try:
        hosts.tokens()
    except TypeError:
        pass
    else:
        raise AssertionError("ключ — не строка, а ошибки нет")


def _legacy(monkeypatch, text):
    path = use_hosts(monkeypatch, {})
    path.write_text(text)
    conn = FakeConn()
    monkeypatch.setattr(db, "connect", lambda: conn)
    return path, conn


def test_import_legacy_object(monkeypatch):
    """hosts.json прошлой версии: адреса, enabled и chip — в базу, в файле остаются ключи."""
    path, conn = _legacy(monkeypatch, json.dumps({
        "board-1": {"url": "http://PC1:9000/", "token": "a", "enabled": False},
        "board-2": {"url": "http://pc2:9001", "token": "b", "chip": "ep3c25f324c6"},
    }))
    # пока не перенесено, ключи из старого файла уже читаются
    assert hosts.tokens() == {"board-1": "a", "board-2": "b"}
    assert hosts.import_legacy() == 2
    inserted = [p for s, p in conn.ran("INSERT INTO boards")]
    assert inserted == [("board-1", "http://PC1:9000", "pc1:9000", False, None),
                        ("board-2", "http://pc2:9001", "pc2:9001", True, "EP3C25F324C6")]
    assert conn.ran("DELETE FROM boards")[0][1] == (["board-1", "board-2"],)
    assert hosts_on_disk(path) == {"board-1": "a", "board-2": "b"}
    assert hosts.import_legacy() == 0   # второй раз переносить нечего


def test_import_legacy_list(monkeypatch):
    path, conn = _legacy(monkeypatch, json.dumps([
        {"board_code": "board-1", "board_url": "http://agent:9000/", "board_token": "t", "is_enabled": True},
    ]))
    assert hosts.import_legacy() == 1
    assert conn.ran("INSERT INTO boards")[0][1] == ("board-1", "http://agent:9000", "agent:9000", True, None)
    assert hosts_on_disk(path) == {"board-1": "t"}


def test_import_legacy_skips_duplicate_address(monkeypatch):
    path, conn = _legacy(monkeypatch, json.dumps({
        "board-1": {"url": "http://pc1:9000", "token": "a"},
        "board-2": {"url": "http://PC1:9000/", "token": "b"},   # тот же агент
    }))
    hosts.import_legacy()
    assert [p[0] for s, p in conn.ran("INSERT INTO boards")] == ["board-1"]
    assert hosts_on_disk(path) == {"board-1": "a", "board-2": "b"}   # ключи не теряются


def test_import_does_nothing_for_new_format(monkeypatch):
    path, conn = _legacy(monkeypatch, '{"board-1": "a"}')
    assert hosts.import_legacy() == 0
    assert conn.queries == [] and hosts_on_disk(path) == {"board-1": "a"}


# ---------- консоль: add-board ----------

def _manage_db(monkeypatch, existing=None):
    from app import manage

    def handler(sql, params):
        if sql.startswith("SELECT 1 FROM boards WHERE board_code"):
            return (1,) if params[0] == existing else None
        if sql.startswith("INSERT INTO boards"):
            return (7,)
        return None
    conn = FakeConn(handler=handler)
    monkeypatch.setattr(manage, "connect", lambda: conn)
    return conn


def test_manage_add_board_with_manual_token(monkeypatch, capsys):
    """Агенту задан AGENT_TOKEN — стенд заводится без привязки, ключ из stdin."""
    import io

    from app import manage
    path = use_hosts(monkeypatch, {})
    conn = _manage_db(monkeypatch)
    monkeypatch.setattr("sys.stdin", io.StringIO("k" * 43 + "\n"))
    assert manage.main(["add-board", "board-7", "http://pc7:9000/", "--token-stdin", "--chip", "ep3c25f324c6"]) == 0
    assert conn.ran("INSERT INTO boards")[0][1] == ("board-7", "http://pc7:9000", "pc7:9000", "EP3C25F324C6")
    assert hosts_on_disk(path) == {"board-7": "k" * 43}
    assert "k" * 43 not in capsys.readouterr().out   # ключ не печатается


def test_manage_add_board_needs_pair_code(monkeypatch, capsys):
    from app import manage
    path = use_hosts(monkeypatch, {})
    conn = _manage_db(monkeypatch)
    assert manage.main(["add-board", "board-7", "http://pc7:9000"]) == 1
    assert "код привязки" in capsys.readouterr().err and conn.queries == [] and hosts_on_disk(path) == {}


def test_manage_add_board_duplicate_code(monkeypatch, capsys):
    import io

    from app import manage
    path = use_hosts(monkeypatch, {})
    conn = _manage_db(monkeypatch, existing="board-7")
    monkeypatch.setattr("sys.stdin", io.StringIO("k" * 43 + "\n"))
    assert manage.main(["add-board", "board-7", "http://pc7:9000", "--token-stdin"]) == 1
    assert "уже есть" in capsys.readouterr().err
    assert not conn.ran("INSERT INTO boards") and hosts_on_disk(path) == {}
