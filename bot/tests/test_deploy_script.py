"""Skrypt wdrożenia: komunikaty błędów nie mogą ujawniać sekretów (przegląd bezpieczeństwa, Z-6).

Test wycina funkcję Invoke-Az z deploy.ps1 i uruchamia ją w PowerShell z atrapą `az`, która
kończy się błędem. Bez PowerShell (np. Linux bez pwsh) test jest pomijany.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

DEPLOY_SCRIPT = Path(__file__).resolve().parent.parent / "deploy" / "deploy.ps1"
POWERSHELL = shutil.which("pwsh") or shutil.which("powershell")


def _function_source(name: str) -> str:
    text = DEPLOY_SCRIPT.read_text(encoding="utf-8-sig")
    match = re.search(rf"^function {name} \{{.*?^\}}", text, re.MULTILINE | re.DOTALL)
    assert match, f"Nie znaleziono funkcji {name} w deploy.ps1"
    return match.group(0)


@pytest.mark.skipif(not DEPLOY_SCRIPT.exists(), reason="brak deploy.ps1 (skryptu nie ma w repozytorium)")
@pytest.mark.skipif(POWERSHELL is None, reason="brak PowerShell")
def test_invoke_az_error_does_not_reveal_argument_values():
    script = "\n".join(
        [
            "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8",
            "function az { $global:LASTEXITCODE = 1 }",
            _function_source("Invoke-Az"),
            "try {",
            "    Invoke-Az webapp config appsettings set --resource-group rg-x --name app-x "
            '--settings "DIRECT_LINE_SECRET=TAJNY-SEKRET-123" --output none',
            "} catch { Write-Output $_.Exception.Message }",
        ]
    )
    result = subprocess.run(
        [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    message = (result.stdout or "").strip()
    assert "az webapp config appsettings set" in message
    assert "kod 1" in message
    assert "TAJNY-SEKRET-123" not in message + result.stderr
