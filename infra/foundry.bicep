targetScope = 'resourceGroup'

@description('Globally unique Foundry account name. Check model availability and quota before deploying.')
@minLength(3)
@maxLength(40)
param accountName string
param location string = resourceGroup().location
param modelName string = 'gpt-4.1-mini'
param modelVersion string = '2025-04-14'
param deploymentName string = 'gpt-4.1-mini'
param modelSku string = 'GlobalStandard'
@minValue(1)
param capacity int = 10

resource account 'Microsoft.CognitiveServices/accounts@2025-06-01' = {
  name: accountName
  location: location
  kind: 'AIServices'
  sku: { name: 'S0' }
  identity: { type: 'SystemAssigned' }
  properties: {
    customSubDomainName: accountName
    allowProjectManagement: true
    disableLocalAuth: true
    publicNetworkAccess: 'Enabled'
  }
}

resource project 'Microsoft.CognitiveServices/accounts/projects@2025-06-01' = {
  parent: account
  name: 'memberflow'
  location: location
  identity: { type: 'SystemAssigned' }
  properties: { displayName: 'MemberFlow synthetic dispute demo' }
}

resource deployment 'Microsoft.CognitiveServices/accounts/deployments@2025-06-01' = {
  parent: account
  dependsOn: [project]
  name: deploymentName
  sku: { name: modelSku, capacity: capacity }
  properties: {
    model: { format: 'OpenAI', name: modelName, version: modelVersion }
    versionUpgradeOption: 'OnceCurrentVersionExpired'
  }
}

output accountResourceId string = account.id
output accountEndpoint string = account.properties.endpoint
output modelDeployment string = deployment.name
output projectResourceId string = project.id
output projectEndpoint string = project.properties.endpoints['AI Foundry API']
