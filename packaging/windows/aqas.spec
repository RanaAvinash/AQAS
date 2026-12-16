# PyInstaller spec for the standalone AQAS app. Build from the repo root, after
# `npm run build` in frontend/ and `pip install ./backend pyinstaller`:
#   pyinstaller --noconfirm packaging/windows/aqas.spec
# The result is dist/AQAS/ (AQAS.exe plus its files), which aqas.iss turns into a
# single Setup.exe. Local transcription (faster-whisper) is not bundled.
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

root = Path(SPECPATH).resolve().parents[1]
backend = root / "backend"

a = Analysis(
    [str(root / "packaging" / "windows" / "launcher.py")],
    pathex=[str(backend)],
    datas=[
        # Alembic reads migration scripts from disk, so ship them as files.
        (str(backend / "app" / "migrations"), "app/migrations"),
        (str(root / "frontend" / "dist"), "web"),
    ],
    hiddenimports=collect_submodules("uvicorn") + collect_submodules("app"),
    excludes=["faster_whisper", "ctranslate2", "tkinter", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="AQAS",
    console=True,
    icon=str(root / "packaging" / "windows" / "aqas.ico"),
)
coll = COLLECT(exe, a.binaries, a.datas, name="AQAS")
