targetScope = 'resourceGroup'

@minLength(3)
@maxLength(16)
param prefix string = 'memberflow'
param location string = resourceGroup().location
param image string
param registryName string
param storageName string
param runtimeStorageName string
@allowed(['mock', 'foundry-native'])
param agentMode string = 'mock'
param foundryProjectEndpoint string = ''
param foundryProjectResourceId string = ''
param agentVersions object = {}
@secure()
@minLength(32)
param operatorKey string
@secure()
@minLength(32)
param approverKey string
@secure()
@minLength(32)
param workflowKey string

resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = {
  name: '${prefix}-api-identity'
}
resource environment 'Microsoft.App/managedEnvironments@2024-03-01' existing = {
  name: '${prefix}-environment'
}
resource storage 'Microsoft.Storage/storageAccounts@2023-05-01' existing = {
  name: storageName
}
resource registry 'Microsoft.ContainerRegistry/registries@2023-07-01' existing = {
  name: registryName
}

resource runtimeStorage 'Microsoft.Storage/storageAccounts@2023-05-01' existing = {
  name: runtimeStorageName
}
resource workflowPlan 'Microsoft.Web/serverfarms@2023-12-01' existing = {
  name: '${prefix}-workflow-plan'
}

var workflowName = '${prefix}-workflows-${uniqueString(resourceGroup().id)}'
var workflowId = resourceId('Microsoft.Web/sites', workflowName)
var runtimeConnection = 'DefaultEndpointsProtocol=https;AccountName=${runtimeStorage.name};AccountKey=${runtimeStorage.listKeys().keys[0].value};EndpointSuffix=${az.environment().suffixes.storage}'
var agentNameSettings = [
  for role in ['investigation', 'policy', 'recommendation']: {
    name: 'FOUNDRY_${toUpper(role)}_NAME'
    value: contains(agentVersions, role) ? agentVersions[role].name : ''
  }
]
var agentVersionSettings = [
  for role in ['investigation', 'policy', 'recommendation']: {
    name: 'FOUNDRY_${toUpper(role)}_VERSION'
    value: contains(agentVersions, role) ? string(agentVersions[role].version) : ''
  }
]

resource api 'Microsoft.App/containerApps@2024-03-01' = {
  name: '${prefix}-api'
  location: location
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: { '${identity.id}': {} }
  }
  properties: {
    managedEnvironmentId: environment.id
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 8000
        allowInsecure: false
        transport: 'auto'
      }
      registries: [{ server: registry.properties.loginServer, identity: identity.id }]
      secrets: [
        { name: 'operator-key', value: operatorKey }
        { name: 'approver-key', value: approverKey }
        { name: 'workflow-key', value: workflowKey }
      ]
    }
    template: {
      containers: [{
        name: 'api'
        image: image
        resources: { cpu: json('0.5'), memory: '1Gi' }
        env: [
          { name: 'APP_ENV', value: 'azure' }
          { name: 'AGENT_MODE', value: agentMode }
          { name: 'ORCHESTRATOR', value: 'logicapps' }
          { name: 'AZURE_CLIENT_ID', value: identity.properties.clientId }
          { name: 'STORAGE_ACCOUNT_URL', value: storage.properties.primaryEndpoints.blob }
          { name: 'WORKFLOW_RESOURCE_ID', value: workflowId }
          { name: 'OPERATOR_KEY', secretRef: 'operator-key' }
          { name: 'APPROVER_KEY', secretRef: 'approver-key' }
          { name: 'WORKFLOW_KEY', secretRef: 'workflow-key' }
        ]
        probes: [
          {
            type: 'Liveness'
            httpGet: { path: '/health', port: 8000 }
            initialDelaySeconds: 10
            periodSeconds: 30
          }
          {
            type: 'Readiness'
            httpGet: { path: '/health', port: 8000 }
            initialDelaySeconds: 5
            periodSeconds: 10
          }
        ]
      }]
      scale: { minReplicas: 1, maxReplicas: 3 }
    }
  }
}

resource workflow 'Microsoft.Web/sites@2023-12-01' = {
  name: workflowName
  location: location
  kind: 'functionapp,workflowapp'
  identity: { type: 'SystemAssigned' }
  properties: {
    serverFarmId: workflowPlan.id
    httpsOnly: true
    publicNetworkAccess: 'Enabled'
    siteConfig: {
      minTlsVersion: '1.2'
      ftpsState: 'Disabled'
      alwaysOn: true
      use32BitWorkerProcess: false
      appSettings: concat([
        { name: 'APP_KIND', value: 'workflowApp' }
        { name: 'FUNCTIONS_EXTENSION_VERSION', value: '~4' }
        { name: 'FUNCTIONS_WORKER_RUNTIME', value: 'node' }
        { name: 'AzureWebJobsStorage', value: runtimeConnection }
        { name: 'WEBSITE_CONTENTAZUREFILECONNECTIONSTRING', value: runtimeConnection }
        { name: 'WEBSITE_CONTENTSHARE', value: '${prefix}-content' }
        { name: 'AGENT_BASE_URL', value: 'https://${api.properties.configuration.ingress.fqdn}' }
        { name: 'WORKFLOW_KEY', value: workflowKey }
        { name: 'FOUNDRY_PROJECT_ENDPOINT', value: foundryProjectEndpoint }
        { name: 'FOUNDRY_PROJECT_RESOURCE_ID', value: foundryProjectResourceId }
        { name: 'WORKFLOWS_TENANT_ID', value: tenant().tenantId }
        { name: 'WORKFLOWS_SUBSCRIPTION_ID', value: subscription().subscriptionId }
        { name: 'WORKFLOWS_RESOURCE_GROUP_NAME', value: resourceGroup().name }
        { name: 'WORKFLOWS_LOCATION_NAME', value: location }
      ], agentNameSettings, agentVersionSettings)
    }
  }
}

resource callbackRole 'Microsoft.Authorization/roleDefinitions@2022-04-01' = {
  name: guid(resourceGroup().id, prefix, 'workflow-dispatch')
  properties: {
    roleName: '${prefix}-dispatch-${uniqueString(resourceGroup().id)}'
    description: 'Resolve only this demo Logic Apps request trigger callback URL.'
    type: 'CustomRole'
    assignableScopes: [resourceGroup().id]
    permissions: [{
      actions: ['Microsoft.Web/sites/hostruntime/webhooks/api/workflows/triggers/listCallbackUrl/action']
      notActions: []
      dataActions: []
      notDataActions: []
    }]
  }
}

resource dispatchAccess 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(workflow.id, identity.id, 'dispatch')
  scope: workflow
  properties: {
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
    roleDefinitionId: callbackRole.id
  }
}

output dashboardUrl string = 'https://${api.properties.configuration.ingress.fqdn}'
output workflowResourceId string = workflow.id
output workflowSiteName string = workflow.name
output workflowPrincipalId string = workflow.identity.principalId
