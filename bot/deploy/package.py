"""Pakuje kod bota do pliku ZIP dla App Service (ZIP deploy z budowaniem Oryx).

Uruchomienie z katalogu bot/:  python deploy/package.py [plik_wyjściowy.zip]

Pakowanie w Pythonie zamiast Compress-Archive, bo Windows PowerShell 5.1 zapisuje w ZIP
ścieżki z ukośnikiem odwrotnym, których Linux w App Service nie rozpakowuje poprawnie.
"""

from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXCLUDED_DIRS = {
    ".venv",
    "venv",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".mypy_cache",
    ".git",
    ".vscode",
    ".idea",
    "tests",
    "deploy",
    "htmlcov",
}
EXCLUDED_FILES = {".coverage"}
# Pliki .env i ich kopie (.env.bak z deploy.ps1 -WriteEnv) zawierają klucze, więc nie trafiają na serwer.
ALLOWED_ENV_FILES = {".env.example"}
EXCLUDED_SUFFIXES = {".pyc", ".zip", ".log"}


def files_to_package(root: Path = ROOT):
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if any(part in EXCLUDED_DIRS for part in relative.parts):
            continue
        if path.is_dir() or path.name in EXCLUDED_FILES or path.suffix in EXCLUDED_SUFFIXES:
            continue
        if path.name.startswith(".env") and path.name not in ALLOWED_ENV_FILES:
            continue
        yield path, relative.as_posix()


def build(output: Path, root: Path = ROOT) -> int:
    count = 0
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path, name in files_to_package(root):
            archive.write(path, name)
            count += 1
    return count


def main(argv: list[str]) -> int:
    output = Path(argv[1]) if len(argv) > 1 else ROOT / "deploy" / "app.zip"
    count = build(output.resolve())
    print(f"Spakowano {count} plików do {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
