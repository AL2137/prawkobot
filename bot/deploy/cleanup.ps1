<#
.SYNOPSIS
    Usuwa wszystkie zasoby PrawkoBot (R-05: po ocenie projektu, żeby nie generować kosztów).

.DESCRIPTION
    Usuwa grupę zasobów, a potem trwale czyści Key Vault i konto Azure OpenAI z kosza
    (soft delete). Bez tego ponowne wdrożenie w tej samej grupie kończy się błędem,
    bo nazwy są zajęte przez usunięte zasoby.

.EXAMPLE
    .\deploy\cleanup.ps1 -ResourceGroup rg-prawkobot
#>
[CmdletBinding()]
param(
    [string]$ResourceGroup = "rg-prawkobot",
    [switch]$Force
)

$ErrorActionPreference = "Stop"

& az group show --name $ResourceGroup --output none 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Grupa $ResourceGroup nie istnieje. Nie ma czego usuwać."
    exit 0
}

$vaults = & az keyvault list --resource-group $ResourceGroup --query "[].name" --output tsv
$openAi = & az cognitiveservices account list --resource-group $ResourceGroup --query "[].{name:name, location:location}" --output json | ConvertFrom-Json

if (-not $Force) {
    $answer = Read-Host "Usunąć grupę $ResourceGroup ze wszystkimi zasobami? Tej operacji nie można cofnąć. [tak/nie]"
    if ($answer -ne "tak") {
        Write-Host "Przerwano."
        exit 0
    }
}

Write-Host "Usuwam grupę zasobów $ResourceGroup (kilka minut)..."
& az group delete --name $ResourceGroup --yes
if ($LASTEXITCODE -ne 0) { throw "Nie udało się usunąć grupy zasobów." }

foreach ($vault in $vaults) {
    if ($vault) {
        Write-Host "Czyszczę Key Vault $vault z kosza..."
        & az keyvault purge --name $vault
    }
}
foreach ($account in $openAi) {
    Write-Host "Czyszczę konto Azure OpenAI $($account.name) z kosza..."
    & az cognitiveservices account purge --name $account.name --resource-group $ResourceGroup --location $account.location
}
Write-Host "Gotowe. Wszystkie zasoby PrawkoBot zostały usunięte."
