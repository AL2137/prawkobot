"""Pakowanie kodu dla App Service: sekrety lokalne nie mogą trafić na serwer (NFR-05)."""

import importlib.util
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("package", ROOT / "deploy" / "package.py")
package = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(package)


def test_package_excludes_secrets_tests_and_venv(tmp_path):
    root = tmp_path / "bot"
    for name in [
        "app.py",
        ".env",
        ".env.bak",
        ".env.local",
        ".env.example",
        "tests/test_x.py",
        ".venv/lib/x.py",
        "deploy/main.bicep",
        "static/index.html",
        "services/__pycache__/x.pyc",
    ]:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")
    output = tmp_path / "app.zip"
    package.build(output, root)
    with zipfile.ZipFile(output) as archive:
        names = sorted(archive.namelist())
    assert names == [".env.example", "app.py", "static/index.html"]
