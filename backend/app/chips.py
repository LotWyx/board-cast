"""Модели ПЛИС на стендах.

У платы в базе (boards.chip) поле chip — маркировка чипа, как в Quartus (Assignments → Device),
например 5CGXFC5C6F27C7 (Cyclone V GX Starter Kit) или EP3C25F324C8 (Cyclone III).
Нет поля — BOARD_DEFAULT_CHIP (по умолчанию чип Cyclone V GX Starter Kit).

По маркировке определяется семейство: его видят студенты на карточке, по нему же
проверяется, что файл .sof собран для чипа этой платы (иначе quartus_pgm ответит
непонятной «Unexpected JTAG ID»).
"""
import os
import re

DEFAULT_CHIP = os.environ.get("BOARD_DEFAULT_CHIP", "5CGXFC5C6F27C7").strip().upper()
CHIP_RE = re.compile(r"^[A-Z0-9]{4,32}$")

# Семейство по началу маркировки; длинные префиксы раньше коротких
FAMILIES = (
    ("EP4CGX", "Cyclone IV GX"),
    ("EP4CE", "Cyclone IV E"),
    ("EP3C", "Cyclone III"),
    ("EP2C", "Cyclone II"),
    ("EP1C", "Cyclone"),
    ("10CL", "Cyclone 10 LP"),
    ("10M", "MAX 10"),
    ("5C", "Cyclone V"),
    ("5M", "MAX V"),
    ("EPM", "MAX II"),
    ("5S", "Stratix V"),
    ("EP4S", "Stratix IV"),
    ("5A", "Arria V"),
    ("EP2AGX", "Arria II GX"),
)

# Маркировка чипа в заголовке .sof — ASCII-строка рядом с версией Quartus и именем проекта
_SOF_CHIP = re.compile(rb"(?<![A-Z0-9])((?:EP[1-4]C|EP4S|EP2AGX|EPM|10CL|10M|5[CMSA])[A-Z0-9]{5,24})(?![A-Z0-9])")
# Заголовок короткий; дальше — сам битстрим, в нём случайные совпадения не нужны
_SOF_HEADER_BYTES = 16 * 1024


def normalize_chip(value: str) -> str:
    """« ep3c25f324c8 » → «EP3C25F324C8»; ValueError, если это не похоже на маркировку."""
    chip = value.strip().upper()
    if not CHIP_RE.match(chip):
        raise ValueError("Модель ПЛИС — маркировка чипа из Quartus, например 5CGXFC5C6F27C7")
    return chip


def family(chip: str | None) -> str | None:
    """«EP3C25F324C8» → «Cyclone III»; None — неизвестное семейство."""
    if not chip:
        return None
    chip = chip.upper()
    return next((name for prefix, name in FAMILIES if chip.startswith(prefix)), None)


def board_chip(entry: dict | None) -> str:
    """Чип платы из её записи (или чип по умолчанию)."""
    return (entry or {}).get("chip") or DEFAULT_CHIP


def sof_chip(data: bytes) -> str | None:
    """Маркировка чипа, для которого собран .sof; None — не нашлась."""
    for match in _SOF_CHIP.finditer(data[:_SOF_HEADER_BYTES]):
        chip = match.group(1).decode("ascii")
        if family(chip):
            return chip
    return None


def sof_mismatch(data: bytes, chip: str) -> str | None:
    """Текст ошибки, если .sof собран для другого семейства ПЛИС; None — можно прошивать.
    Если чип в файле не нашёлся, решает quartus_pgm."""
    built_for = sof_chip(data)
    if not built_for:
        return None
    file_family, board_family = family(built_for), family(chip)
    if not board_family or file_family == board_family:
        return None
    return (f"Файл собран для {file_family} ({built_for}), а на стенде {board_family} ({chip}). "
            f"Соберите проект в Quartus под чип стенда.")
