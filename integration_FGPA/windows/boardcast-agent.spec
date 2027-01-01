# Сборка агента в boardcast-agent.exe без консоли (папка dist/boardcast-agent), из корня репозитория:
#   pip install -r integration_FGPA/requirements.txt -r integration_FGPA/windows/requirements-build.txt
#   pyinstaller --noconfirm --distpath dist --workpath build integration_FGPA/windows/boardcast-agent.spec
# Затем установщик: integration_FGPA/windows/installer.iss. Всё вместе делает .github/workflows/agent-windows.yml.
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

agent = Path(SPECPATH).parent  # noqa: F821 — SPECPATH задаёт PyInstaller

a = Analysis(
    [str(agent / "main.py")],
    pathex=[str(agent)],
    datas=[(str(agent / "index.html"), "."), (str(agent / "static"), "static")],  # страница агента, шрифт, логотип
    # uvicorn выбирает протоколы и цикл событий по имени; список камер Windows — модуль на C в cv2_enumerate_cameras
    hiddenimports=collect_submodules("uvicorn") + collect_submodules("cv2_enumerate_cameras"),
    excludes=["tkinter"],
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="boardcast-agent",
    console=False,  # без чёрного окна; вывод — в журнал agent-<порт>.log (см. log_to_file в main.py)
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="boardcast-agent", upx=False)  # noqa: F821
