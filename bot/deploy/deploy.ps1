<#
.SYNOPSIS
    Wdrożenie PrawkoBot na Azure jednym poleceniem (NFR-14).

.DESCRIPTION
    1. Loguje do Azure (az login), rejestruje dostawców zasobów i tworzy grupę zasobów.
    2. Tworzy infrastrukturę z pliku main.bicep (Bot Service, App Service, Azure OpenAI,
       Cosmos DB, Key Vault, Application Insights).
    3. Zapisuje sekret kanału Direct Line w Key Vault (strona demo wymienia go na token).
    4. Importuje pytania z data/questions.json do Cosmos DB.
    5. Pakuje kod i wdraża go do App Service (ZIP deploy, pakiety instaluje Oryx).
    6. Czeka, aż /health odpowie, i wypisuje adres strony demo.

    Uruchom z katalogu bot\ w PowerShell, z aktywnym środowiskiem .venv:
        .\deploy\deploy.ps1
    Ponowne uruchomienie jest bezpieczne: aktualizuje istniejące zasoby i kod.

.EXAMPLE
    .\deploy\deploy.ps1 -ResourceGroup rg-prawkobot -Location swedencentral

.EXAMPLE
    .\deploy\deploy.ps1 -SkipInfrastructure      # tylko nowa wersja kodu

.EXAMPLE
    .\deploy\deploy.ps1 -NoOpenAI                # bez Azure OpenAI (statyczne wyjaśnienia)
#>
[CmdletBinding()]
param(
    [string]$ResourceGroup = "rg-prawkobot",
    [string]$Location = "swedencentral",
    [string]$OpenAiLocation = "swedencentral",
    [ValidateSet("B1", "F1")]
    [string]$AppServiceSku = "B1",
    [string]$OpenAiModel = "gpt-4.1-mini",
    [string]$OpenAiModelVersion = "2025-04-14",
    [ValidateSet("GlobalStandard", "DataZoneStandard", "Standard")]
    [string]$OpenAiDeploymentSku = "GlobalStandard",
    [switch]$NoOpenAI,
    [switch]$EnableTeams,
    [int]$BudgetAmount = 0,
    [string]$BudgetEmail = "",
    [string]$Subscription = "",
    [switch]$SkipInfrastructure,
    [switch]$SkipImport,
    [switch]$SkipCode,
    [switch]$WriteEnv
)

$ErrorActionPreference = "Stop"
$BotDir = Split-Path -Parent $PSScriptRoot
$DeployDir = $PSScriptRoot

function Write-Step([string]$Text) {
    Write-Host ""
    Write-Host "==> $Text" -ForegroundColor Cyan
}

# Azure CLI nie rzuca wyjątków PowerShell, więc sprawdzamy kod wyjścia każdego wywołania.
# Komunikat błędu podaje tylko nazwę polecenia (np. "az webapp config appsettings set"), bez
# wartości parametrów, bo wśród nich bywają sekrety, np. DIRECT_LINE_SECRET (przegląd, Z-6).
# Szczegóły błędu Azure CLI wypisuje samo na stderr.
function Invoke-Az {
    $output = & az @args
    if ($LASTEXITCODE -ne 0) {
        $command = @()
        foreach ($arg in $args) {
            if ("$arg".StartsWith("-")) { break }
            $command += $arg
        }
        throw "Polecenie 'az $($command -join ' ')' zakończyło się błędem (kod $LASTEXITCODE)."
    }
    return $output
}

function Get-Python {
    $venvPython = Join-Path $BotDir ".venv\Scripts\python.exe"
    if (Test-Path $venvPython) { return $venvPython }
    $venvPythonPosix = Join-Path $BotDir ".venv/bin/python"
    if (Test-Path $venvPythonPosix) { return $venvPythonPosix }
    return "python"
}

# --- 0. Wymagania wstępne ---

Write-Step "Sprawdzam narzędzia"
if (-not (Get-Command az -ErrorAction SilentlyContinue)) {
    throw "Brak Azure CLI. Zainstaluj: winget install -e --id Microsoft.AzureCLI, a potem otwórz nowe okno PowerShell."
}
$Python = Get-Python
& $Python --version
if ($LASTEXITCODE -ne 0) { throw "Nie znaleziono Pythona. Utwórz środowisko: python -m venv .venv" }

Write-Step "Loguję do Azure"
& az account show --output none 2>$null
if ($LASTEXITCODE -ne 0) {
    Invoke-Az login --output none | Out-Null
}
if ($Subscription) {
    Invoke-Az account set --subscription $Subscription | Out-Null
}
$account = Invoke-Az account show --output json | ConvertFrom-Json
Write-Host "Subskrypcja: $($account.name) ($($account.id))"

if (-not $SkipInfrastructure) {
    # --- 1. Dostawcy zasobów i grupa ---

    Write-Step "Rejestruję dostawców zasobów (przy nowej subskrypcji trwa to kilka minut)"
    $providers = @(
        "Microsoft.Web", "Microsoft.BotService", "Microsoft.DocumentDB", "Microsoft.CognitiveServices",
        "Microsoft.KeyVault", "Microsoft.Insights", "Microsoft.OperationalInsights", "Microsoft.ManagedIdentity"
    )
    foreach ($provider in $providers) {
        $state = Invoke-Az provider show --namespace $provider --query registrationState --output tsv
        if ($state -ne "Registered") {
            Write-Host "  $provider ($state) -> rejestruję"
            Invoke-Az provider register --namespace $provider --wait | Out-Null
        }
    }

    Write-Step "Tworzę grupę zasobów $ResourceGroup ($Location)"
    Invoke-Az group create --name $ResourceGroup --location $Location --output none | Out-Null

    # --- 2. Infrastruktura (Bicep) ---

    $deployerId = ""
    try {
        $deployerId = Invoke-Az ad signed-in-user show --query id --output tsv
    } catch {
        Write-Warning "Nie udało się odczytać Twojego Object ID. Sekret Direct Line trafi do ustawień App Service zamiast do Key Vault."
    }

    Write-Step "Tworzę zasoby z main.bicep (pierwsze wdrożenie trwa ok. 5-10 minut)"
    $parameters = @(
        "location=$Location",
        "openAiLocation=$OpenAiLocation",
        "appServiceSku=$AppServiceSku",
        "deployOpenAI=$((-not $NoOpenAI).ToString().ToLower())",
        "openAiModelName=$OpenAiModel",
        "openAiModelVersion=$OpenAiModelVersion",
        "openAiDeploymentSku=$OpenAiDeploymentSku",
        "enableTeams=$($EnableTeams.IsPresent.ToString().ToLower())",
        "deployerPrincipalId=$deployerId",
        "budgetAmount=$BudgetAmount",
        "budgetAlertEmail=$BudgetEmail"
    )
    Invoke-Az deployment group create `
        --resource-group $ResourceGroup `
        --name prawkobot `
        --template-file (Join-Path $DeployDir "main.bicep") `
        --parameters $parameters `
        --output none | Out-Null
}

$outputsJson = Invoke-Az deployment group show --resource-group $ResourceGroup --name prawkobot `
    --query properties.outputs --output json
$o = ($outputsJson | Out-String) | ConvertFrom-Json
$webApp = $o.webAppName.value
$webUrl = $o.webAppUrl.value
$botName = $o.botName.value
$keyVault = $o.keyVaultName.value
$cosmosAccount = $o.cosmosAccountName.value
$cosmosEndpoint = $o.cosmosEndpoint.value
Write-Host "Aplikacja: $webUrl"

if (-not $SkipInfrastructure) {
    # --- 3. Sekret Direct Line -> Key Vault ---

    Write-Step "Zapisuję sekret kanału Direct Line w Key Vault"
    $directLineSecret = Invoke-Az bot directline show --resource-group $ResourceGroup --name $botName `
        --with-secrets --query "properties.properties.sites[0].key" --output tsv
    if (-not $directLineSecret) { throw "Nie udało się odczytać sekretu Direct Line." }

    $saved = $false
    if ($deployerId) {
        # Nadanie roli w Key Vault może potrzebować chwili, zanim zacznie działać.
        for ($attempt = 1; $attempt -le 8 -and -not $saved; $attempt++) {
            & az keyvault secret set --vault-name $keyVault --name direct-line-secret `
                --value $directLineSecret --output none 2>$null
            if ($LASTEXITCODE -eq 0) {
                $saved = $true
            } else {
                Write-Host "  Uprawnienia do Key Vault jeszcze się propagują, ponawiam za 15 s ($attempt/8)"
                Start-Sleep -Seconds 15
            }
        }
    }
    if (-not $saved) {
        Write-Warning "Zapisuję sekret Direct Line bezpośrednio w ustawieniach App Service (bez Key Vault)."
        Invoke-Az webapp config appsettings set --resource-group $ResourceGroup --name $webApp `
            --settings "DIRECT_LINE_SECRET=$directLineSecret" --output none | Out-Null
    }
}

# --- 4. Import pytań do Cosmos DB (FR-14) ---

$cosmosKey = $null
if (-not $SkipImport) {
    Write-Step "Importuję pytania do Cosmos DB"
    $cosmosKey = Invoke-Az cosmosdb keys list --resource-group $ResourceGroup --name $cosmosAccount `
        --query primaryMasterKey --output tsv
    $env:COSMOS_ENDPOINT = $cosmosEndpoint
    $env:COSMOS_KEY = $cosmosKey
    $env:COSMOS_DATABASE = "prawkobot"
    Push-Location $BotDir
    try {
        & $Python -m tools.import_questions data/questions.json --strict
        if ($LASTEXITCODE -ne 0) { throw "Import pytań nie powiódł się." }
    } finally {
        Pop-Location
        Remove-Item Env:COSMOS_KEY -ErrorAction SilentlyContinue
    }
}

# --- 5. Wdrożenie kodu ---

if (-not $SkipCode) {
    Write-Step "Pakuję i wdrażam kod (App Service instaluje pakiety z requirements.txt, ok. 3-5 minut)"
    $zip = Join-Path $DeployDir "app.zip"
    & $Python (Join-Path $DeployDir "package.py") $zip
    if ($LASTEXITCODE -ne 0) { throw "Pakowanie nie powiodło się." }
    Invoke-Az webapp deploy --resource-group $ResourceGroup --name $webApp --src-path $zip --type zip `
        --timeout 900000 --output none | Out-Null
}

# Zmiana ustawień wymusza ponowne pobranie referencji Key Vault i restart aplikacji.
Invoke-Az webapp config appsettings set --resource-group $ResourceGroup --name $webApp `
    --settings "DEPLOYED_AT=$((Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ'))" --output none | Out-Null

# --- 6. Health-check ---

Write-Step "Czekam na odpowiedź $webUrl/health"
$health = $null
for ($attempt = 1; $attempt -le 30 -and -not $health; $attempt++) {
    try {
        $health = Invoke-RestMethod -Uri "$webUrl/health" -TimeoutSec 20
    } catch {
        Start-Sleep -Seconds 10
    }
}
if ($health) {
    Write-Host "Stan: $($health.status), dane: $($health.storage), AI: $($health.ai), telemetria: $($health.telemetry)" -ForegroundColor Green
} else {
    Write-Warning "Aplikacja jeszcze nie odpowiada. Podgląd logów: az webapp log tail -g $ResourceGroup -n $webApp"
}

# --- Opcjonalnie: plik .env do testów na żywo (tests/live) i lokalnego uruchomienia z usługami Azure ---

if ($WriteEnv) {
    Write-Step "Zapisuję plik .env z danymi dostępowymi (nie trafia do repozytorium)"
    if (-not $cosmosKey) {
        $cosmosKey = Invoke-Az cosmosdb keys list --resource-group $ResourceGroup --name $cosmosAccount `
            --query primaryMasterKey --output tsv
    }
    $openAiKey = ""
    if ($o.openAiAccountName.value) {
        $openAiKey = Invoke-Az cognitiveservices account keys list --resource-group $ResourceGroup `
            --name $o.openAiAccountName.value --query key1 --output tsv
    }
    $envFile = Join-Path $BotDir ".env"
    if (Test-Path $envFile) { Copy-Item $envFile "$envFile.bak" -Force }
    $lines = @(
        "# Wygenerowane przez deploy.ps1 -WriteEnv. Poprzednia wersja: .env.bak",
        "PORT=3978",
        "MicrosoftAppType=MultiTenant",
        "MicrosoftAppId=",
        "MicrosoftAppPassword=",
        "COSMOS_ENDPOINT=$cosmosEndpoint",
        "COSMOS_KEY=$cosmosKey",
        "COSMOS_DATABASE=prawkobot",
        "AZURE_OPENAI_ENDPOINT=$($o.openAiEndpoint.value)",
        "AZURE_OPENAI_API_KEY=$openAiKey",
        "AZURE_OPENAI_DEPLOYMENT=$($o.openAiDeploymentName.value)",
        "AZURE_OPENAI_API_VERSION=2024-10-21",
        "BOT_BASE_URL=$webUrl"
    )
    # UTF-8 bez BOM, żeby python-dotenv poprawnie odczytał pierwszą linię.
    [System.IO.File]::WriteAllLines($envFile, $lines, (New-Object System.Text.UTF8Encoding($false)))
    Write-Host "Zapisano $envFile"
}

Write-Step "Gotowe"
Write-Host "Strona demo (Web Chat):  $webUrl"
Write-Host "Health-check:            $webUrl/health"
Write-Host "Test w portalu:          Azure Portal > $botName > Test in Web Chat"
Write-Host "Logi na żywo:            az webapp log tail -g $ResourceGroup -n $webApp"
Write-Host "Usunięcie zasobów:       .\deploy\cleanup.ps1 -ResourceGroup $ResourceGroup"
