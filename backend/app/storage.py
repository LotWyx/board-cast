"""Файл прошивки (.sof) на время прошивки: backend сохраняет его, flash-worker отправляет
агенту и удаляет. Каталог общий для backend и flash-worker (том firmware)."""
import os
import uuid
from pathlib import Path

FIRMWARE_DIR = Path(os.environ.get("FIRMWARE_DIR", "/data/firmware"))


def save_firmware(content: bytes) -> str:
    """Сохраняет файл и возвращает его имя в хранилище (в jobs.payload_json хранится только оно)."""
    FIRMWARE_DIR.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}.sof"
    tmp = FIRMWARE_DIR / f".{name}.tmp"
    tmp.write_bytes(content)
    tmp.replace(FIRMWARE_DIR / name)
    return name


def firmware_path(name: str) -> Path:
    """Путь к сохранённому файлу. Имя берётся из БД, но проверяем, что оно не выходит из каталога."""
    path = (FIRMWARE_DIR / name).resolve()
    if path.parent != FIRMWARE_DIR.resolve():
        raise ValueError("Недопустимое имя файла")
    return path


def delete_firmware(name: str | None) -> None:
    """Удалить файл после прошивки. Ошибки не мешают: файла может уже не быть."""
    if not name:
        return
    try:
        firmware_path(name).unlink(missing_ok=True)
    except (OSError, ValueError):
        pass
