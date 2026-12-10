// PrawkoBot: infrastruktura Azure (NFR-14, rozdz. 4.1 dokumentu 01).
//
// Tworzy w jednej grupie zasobów: tożsamość zarządzaną (User-Assigned Managed Identity, ADR-05),
// App Service (Linux, Python 3.11), Azure AI Bot Service z kanałem Direct Line, Azure OpenAI
// z wdrożeniem modelu, Cosmos DB (serverless) z kontenerami, Key Vault na sekrety (NFR-05),
// Application Insights z Log Analytics (NFR-15) i opcjonalnie budżet z alertem (NFR-16).
//
// Uruchamiane przez deploy.ps1; ręcznie:
//   az deployment group create -g <grupa> -f deploy/main.bicep -p deployerPrincipalId=<id>

targetScope = 'resourceGroup'

@description('Region zasobów (UE, ADR-06).')
param location string = resourceGroup().location

@description('Region Azure OpenAI. Model musi być dostępny w tym regionie (az cognitiveservices model list -l <region>).')
param openAiLocation string = 'swedencentral'

@description('Prefiks nazw zasobów (małe litery i cyfry).')
@minLength(3)
@maxLength(12)
param baseName string = 'prawkobot'

@description('Plan App Service: B1 (zalecany, Always On) albo F1 (darmowy, usypia aplikację).')
@allowed(['B1', 'F1'])
param appServiceSku string = 'B1'

@description('Czy tworzyć Azure OpenAI. false = bot działa ze statycznymi wyjaśnieniami (NFR-17).')
param deployOpenAI bool = true

@description('Model Azure OpenAI. gpt-4o-mini (2024-07-18) został wycofany 1.10.2026, następcą jest gpt-4.1-mini.')
param openAiModelName string = 'gpt-4.1-mini'
param openAiModelVersion string = '2025-04-14'

@description('Typ wdrożenia modelu: GlobalStandard (najczęściej dostępny), DataZoneStandard (dane w UE) albo Standard.')
@allowed(['GlobalStandard', 'DataZoneStandard', 'Standard'])
param openAiDeploymentSku string = 'GlobalStandard'

@description('Limit przepustowości modelu w tysiącach tokenów na minutę.')
param openAiCapacity int = 10

@description('Czy włączyć kanał Microsoft Teams (FR-16).')
param enableTeams bool = false

@description('Object ID osoby wdrażającej (az ad signed-in-user show --query id). Dostaje prawo zapisu sekretów w Key Vault.')
param deployerPrincipalId string = ''

@description('Po ilu dniach historia odpowiedzi wygasa (TTL, NFR-08). 0 = bez wygasania.')
param attemptsTtlDays int = 365

@description('Miesięczny budżet w walucie subskrypcji; 0 = bez budżetu (NFR-16).')
param budgetAmount int = 0

@description('Adres e-mail dla alertu budżetowego.')
param budgetAlertEmail string = ''

@description('Pierwszy dzień miesiąca, od którego liczy się budżet.')
param budgetStartDate string = utcNow('yyyy-MM-01')

@secure()
@description('Sól pseudonimizacji identyfikatorów użytkowników. Pusta = wartość wyliczona z identyfikatora grupy zasobów.')
param userIdSalt string = ''

var suffix = take(uniqueString(resourceGroup().id), 6)
var names = {
  identity: 'id-${baseName}-${suffix}'
  logs: 'log-${baseName}-${suffix}'
  insights: 'appi-${baseName}-${suffix}'
  cosmos: 'cosmos-${baseName}-${suffix}'
  keyVault: 'kv-${baseName}-${suffix}'
  openAi: 'oai-${baseName}-${suffix}'
  plan: 'plan-${baseName}-${suffix}'
  webApp: 'app-${baseName}-${suffix}'
  bot: 'bot-${baseName}-${suffix}'
}
var databaseName = 'prawkobot'
var openAiDeploymentName = openAiModelName
var saltValue = empty(userIdSalt) ? uniqueString(subscription().id, resourceGroup().id, 'user-id-salt') : userIdSalt

// Identyfikatory ról wbudowanych.
var roles = {
  keyVaultSecretsUser: '4633458b-17de-408a-b874-0445c86b69e6'
  keyVaultSecretsOfficer: 'b86a8fe4-44ce-4948-aee5-eccb2c155cd7'
  cognitiveServicesOpenAIUser: '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd'
  cosmosDataContributor: '00000000-0000-0000-0000-000000000002'
}

// --- Tożsamość bota i aplikacji (ADR-05): jedna tożsamość zarządzana zamiast rejestracji aplikacji z hasłem ---

resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: names.identity
  location: location
}

// --- Monitoring (NFR-15) ---

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: names.logs
  location: location
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
  }
}

resource insights 'Microsoft.Insights/components@2020-02-02' = {
  name: names.insights
  location: location
  kind: 'web'
  properties: {
    Application_Type: 'web'
    WorkspaceResourceId: logs.id
  }
}

// --- Cosmos DB for NoSQL, tryb serverless (ADR-03, rozdz. 5.4) ---

resource cosmos 'Microsoft.DocumentDB/databaseAccounts@2024-05-15' = {
  name: names.cosmos
  location: location
  kind: 'GlobalDocumentDB'
  properties: {
    databaseAccountOfferType: 'Standard'
    capabilities: [{ name: 'EnableServerless' }]
    consistencyPolicy: { defaultConsistencyLevel: 'Session' }
    locations: [{ locationName: location, failoverPriority: 0, isZoneRedundant: false }]
    minimalTlsVersion: 'Tls12'
    publicNetworkAccess: 'Enabled'
  }
}

resource database 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases@2024-05-15' = {
  parent: cosmos
  name: databaseName
  properties: {
    resource: { id: databaseName }
  }
}

var containers = [
  { name: 'questions', key: '/category', ttl: null }
  { name: 'users', key: '/userId', ttl: null }
  { name: 'attempts', key: '/userId', ttl: attemptsTtlDays > 0 ? attemptsTtlDays * 86400 : null }
  // Stan rozmowy Bot Framework (CosmosDbPartitionedStorage wymaga klucza partycji /id).
  { name: 'botstate', key: '/id', ttl: null }
]

resource cosmosContainers 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases/containers@2024-05-15' = [
  for c in containers: {
    parent: database
    name: c.name
    properties: {
      resource: union(
        {
          id: c.name
          partitionKey: { paths: [c.key], kind: 'Hash' }
        },
        c.ttl == null ? {} : { defaultTtl: c.ttl }
      )
    }
  }
]

// Dostęp do danych przez tożsamość zarządzaną (wariant bez klucza opisany w README).
resource cosmosDataRole 'Microsoft.DocumentDB/databaseAccounts/sqlRoleAssignments@2024-05-15' = {
  parent: cosmos
  name: guid(cosmos.id, identity.id, roles.cosmosDataContributor)
  properties: {
    roleDefinitionId: '${cosmos.id}/sqlRoleDefinitions/${roles.cosmosDataContributor}'
    principalId: identity.properties.principalId
    scope: cosmos.id
  }
}

// --- Key Vault na sekrety (NFR-05) ---

resource keyVault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: names.keyVault
  location: location
  properties: {
    tenantId: tenant().tenantId
    sku: { family: 'A', name: 'standard' }
    enableRbacAuthorization: true
    enableSoftDelete: true
    softDeleteRetentionInDays: 7
    publicNetworkAccess: 'Enabled'
  }
}

resource cosmosKeySecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: keyVault
  name: 'cosmos-key'
  properties: { value: cosmos.listKeys().primaryMasterKey }
}

resource saltSecret 'Microsoft.KeyVault/vaults/secrets@2023-07-01' = {
  parent: keyVault
  name: 'user-id-salt'
  properties: { value: saltValue }
}

resource kvAppRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  scope: keyVault
  name: guid(keyVault.id, identity.id, roles.keyVaultSecretsUser)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.keyVaultSecretsUser)
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// Osoba wdrażająca zapisuje sekret Direct Line (deploy.ps1 robi to po utworzeniu kanału).
resource kvDeployerRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (!empty(deployerPrincipalId)) {
  scope: keyVault
  name: guid(keyVault.id, deployerPrincipalId, roles.keyVaultSecretsOfficer)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.keyVaultSecretsOfficer)
    principalId: deployerPrincipalId
    principalType: 'User'
  }
}

// --- Azure OpenAI z filtrami treści (NFR-09) ---

resource openAi 'Microsoft.CognitiveServices/accounts@2024-10-01' = if (deployOpenAI) {
  name: names.openAi
  location: openAiLocation
  kind: 'OpenAI'
  sku: { name: 'S0' }
  properties: {
    customSubDomainName: names.openAi
    publicNetworkAccess: 'Enabled'
  }
}

resource openAiDeployment 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = if (deployOpenAI) {
  parent: openAi
  name: openAiDeploymentName
  sku: {
    name: openAiDeploymentSku
    capacity: openAiCapacity
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: openAiModelName
      version: openAiModelVersion
    }
    // Domyślne filtry Azure AI Content Safety.
    raiPolicyName: 'Microsoft.DefaultV2'
    versionUpgradeOption: 'OnceCurrentVersionExpired'
  }
}

resource openAiRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = if (deployOpenAI) {
  scope: openAi
  name: guid(names.openAi, identity.id, roles.cognitiveServicesOpenAIUser)
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', roles.cognitiveServicesOpenAIUser)
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

// --- App Service (Linux, Python 3.11) ---

resource plan 'Microsoft.Web/serverfarms@2023-12-01' = {
  name: names.plan
  location: location
  kind: 'linux'
  sku: { name: appServiceSku }
  properties: { reserved: true }
}

var kvRef = 'https://${names.keyVault}${environment().suffixes.keyvaultDns}/secrets'

resource webApp 'Microsoft.Web/sites@2023-12-01' = {
  name: names.webApp
  location: location
  kind: 'app,linux'
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identity.id}': {} }
  }
  properties: {
    serverFarmId: plan.id
    httpsOnly: true
    keyVaultReferenceIdentity: identity.id
    siteConfig: {
      linuxFxVersion: 'PYTHON|3.11'
      appCommandLine: 'python -m aiohttp.web -H 0.0.0.0 -P 8000 app:init_func'
      alwaysOn: appServiceSku != 'F1'
      healthCheckPath: '/health'
      minTlsVersion: '1.2'
      ftpsState: 'Disabled'
      http20Enabled: true
      appSettings: [
        { name: 'SCM_DO_BUILD_DURING_DEPLOYMENT', value: 'true' }
        { name: 'WEBSITES_PORT', value: '8000' }
        // Bot Service <-> aplikacja: tożsamość zarządzana, bez hasła (NFR-06, ADR-05).
        { name: 'MicrosoftAppType', value: 'UserAssignedMSI' }
        { name: 'MicrosoftAppId', value: identity.properties.clientId }
        { name: 'MicrosoftAppTenantId', value: tenant().tenantId }
        { name: 'MicrosoftAppPassword', value: '' }
        // DefaultAzureCredential (Azure OpenAI, Cosmos DB bez klucza) używa tej tożsamości.
        { name: 'AZURE_CLIENT_ID', value: identity.properties.clientId }
        { name: 'COSMOS_ENDPOINT', value: cosmos.properties.documentEndpoint }
        { name: 'COSMOS_KEY', value: '@Microsoft.KeyVault(SecretUri=${kvRef}/cosmos-key)' }
        { name: 'COSMOS_DATABASE', value: databaseName }
        { name: 'AZURE_OPENAI_ENDPOINT', value: deployOpenAI ? openAi!.properties.endpoint : '' }
        { name: 'AZURE_OPENAI_DEPLOYMENT', value: openAiDeploymentName }
        { name: 'AZURE_OPENAI_API_VERSION', value: '2024-10-21' }
        { name: 'APPLICATIONINSIGHTS_CONNECTION_STRING', value: insights.properties.ConnectionString }
        // Sekret Direct Line zapisuje do Key Vault skrypt deploy.ps1 po utworzeniu kanału.
        { name: 'DIRECT_LINE_SECRET', value: '@Microsoft.KeyVault(SecretUri=${kvRef}/direct-line-secret)' }
        { name: 'DIRECT_LINE_ENDPOINT', value: 'https://directline.botframework.com' }
        { name: 'USER_ID_SALT', value: '@Microsoft.KeyVault(SecretUri=${kvRef}/user-id-salt)' }
      ]
    }
  }
  dependsOn: [kvAppRole, cosmosKeySecret, saltSecret]
}

// --- Azure AI Bot Service (F0: kanały standardowe bezpłatne) ---

resource bot 'Microsoft.BotService/botServices@2022-09-15' = {
  name: names.bot
  location: 'global'
  kind: 'azurebot'
  sku: { name: 'F0' }
  properties: {
    displayName: 'PrawkoBot'
    description: 'Nauka do egzaminu teoretycznego na prawo jazdy kat. B'
    endpoint: 'https://${webApp.properties.defaultHostName}/api/messages'
    msaAppType: 'UserAssignedMSI'
    msaAppId: identity.properties.clientId
    msaAppTenantId: tenant().tenantId
    msaAppMSIResourceId: identity.id
    developerAppInsightsApplicationId: insights.properties.AppId
  }
}

resource directLine 'Microsoft.BotService/botServices/channels@2022-09-15' = {
  parent: bot
  name: 'DirectLineChannel'
  location: 'global'
  properties: {
    channelName: 'DirectLineChannel'
    properties: {
      sites: [
        {
          siteName: 'Strona demo'
          isEnabled: true
          isV1Enabled: false
          isV3Enabled: true
          isSecureSiteEnabled: false
        }
      ]
    }
  }
}

resource teams 'Microsoft.BotService/botServices/channels@2022-09-15' = if (enableTeams) {
  parent: bot
  name: 'MsTeamsChannel'
  location: 'global'
  properties: {
    channelName: 'MsTeamsChannel'
    properties: { isEnabled: true }
  }
}

// --- Budżet z alertem przy 80% (NFR-16, R-05) ---

resource budget 'Microsoft.Consumption/budgets@2023-11-01' = if (budgetAmount > 0 && !empty(budgetAlertEmail)) {
  name: 'budget-${baseName}'
  properties: {
    category: 'Cost'
    amount: budgetAmount
    timeGrain: 'Monthly'
    timePeriod: { startDate: budgetStartDate }
    notifications: {
      actual80: {
        enabled: true
        operator: 'GreaterThanOrEqualTo'
        threshold: 80
        contactEmails: [budgetAlertEmail]
        thresholdType: 'Actual'
      }
    }
  }
}

output webAppName string = webApp.name
output webAppUrl string = 'https://${webApp.properties.defaultHostName}'
output botName string = bot.name
output keyVaultName string = keyVault.name
output cosmosAccountName string = cosmos.name
output cosmosEndpoint string = cosmos.properties.documentEndpoint
output openAiAccountName string = deployOpenAI ? openAi!.name : ''
output openAiEndpoint string = deployOpenAI ? openAi!.properties.endpoint : ''
output openAiDeploymentName string = openAiDeploymentName
output appInsightsName string = insights.name
output identityClientId string = identity.properties.clientId
