from app.chips import board_chip, family, sof_chip, sof_mismatch
from app.hosts import host_conflicts


def _sof(chip: bytes) -> bytes:
    # как в настоящем .sof: двоичный заголовок, версия Quartus, чип, затем битстрим
    return b"SOF\x00\x00\x02" + b"Quartus Prime Version 21.1.0\x00" + chip + b"\x00top\x00" + bytes(range(256)) * 4


def test_family():
    assert family("5CGXFC5C6F27C7") == "Cyclone V"
    assert family("EP3C25F324C8") == "Cyclone III"
    assert family("EP4CE22F17C6") == "Cyclone IV E"
    assert family("XC7A35T") is None
    assert family(None) is None


def test_board_chip_default():
    assert board_chip({"chip": "EP3C25F324C8"}) == "EP3C25F324C8"
    assert board_chip({}) == board_chip(None) == "5CGXFC5C6F27C7"


def test_sof_chip():
    assert sof_chip(_sof(b"EP3C25F324C8")) == "EP3C25F324C8"
    assert sof_chip(b"SOF-test") is None


def test_sof_mismatch():
    message = sof_mismatch(_sof(b"EP3C25F324C8"), "5CGXFC5C6F27C7")
    assert message and "Cyclone III" in message and "Cyclone V" in message
    # то же семейство (другой корпус или скорость) — решает quartus_pgm
    assert sof_mismatch(_sof(b"5CGXFC5C6F27C6"), "5CGXFC5C6F27C7") is None
    # чип в файле не найден — не мешаем
    assert sof_mismatch(b"SOF-test", "EP3C25F324C8") is None


def test_bad_chip_is_board_error():
    entries = [
        {"board_code": "a", "board_url": "http://pc1:9000", "chip": "CYCLONE III"},
        {"board_code": "b", "board_url": "http://pc2:9000", "chip": "EP3C25F324C8"},
    ]
    assert list(host_conflicts(entries)) == ["a"]
