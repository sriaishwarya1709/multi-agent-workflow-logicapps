# MemberFlow: Foundry agents + Azure Logic Apps

MemberFlow is a **synthetic credit-union card-dispute sample** for showing how
Microsoft Foundry agents and Azure Logic Apps Standard can work together in an
enterprise-style process. It follows the architecture described in
[Automate Microsoft Foundry agents with workflows](https://learn.microsoft.com/azure/logic-apps/automate-foundry-agents-with-workflows).

> **Sample, not production:** There are no real members, card numbers, banking
> connections, actual Patelco policies, or money movement. The agents recommend;
> a human approves or rejects; the final action only creates a simulated case
> reference. The native Logic Apps–Foundry integration is **preview**. This sample
> does not use the retired Foundry workflow designer or deploy Foundry *hosted*
> agents. Microsoft’s retirement guidance points to Microsoft Agent Framework
> orchestration on hosted agents; this repository shows Logic Apps as a
> separate enterprise integration option, not as a like-for-like replacement.

## Quick start: use the deployed Azure environment

**Dashboard:** [Open MemberFlow](https://memberflow-api.redbeach-c25b20f5.eastus2.azurecontainerapps.io)

On the same Windows account that deployed it, open PowerShell in the cloned
repository folder and run this to open Edge and automatically fill the operator
and reviewer keys:

```powershell
.\scripts\open-dashboard.ps1
```

From another directory, use `& 'C:\path\to\multi-agent-workflow-logicapps\scripts\open-dashboard.ps1'`.
It works in Windows PowerShell 5.1 and PowerShell 7; Edge must be installed.
Leave the terminal open while using the dashboard. The launcher uses an isolated Edge
profile, does not put keys in URLs or browser storage, and never sends the
workflow key to the browser. It installs its optional Python dependency on
first use if missing. The saved credentials are Windows DPAPI-encrypted and
cannot simply be copied to a different user or machine.

If you prefer to open the dashboard manually, expand **Access credentials**,
enter the operator and reviewer keys from the saved deployment credentials, and
click **Load scenarios**. The workflow key is for Logic Apps only.

## Business use case

A credit-union member reports a questionable card charge. A service team needs
to understand the transaction, compare it with policy, identify missing evidence,
and route the case for a human decision. This sample shows how those responsibilities
can be separated without letting a model authorize financial action.

| Sample scenario | Synthetic facts | What to highlight |
|---|---|---|
| **Unrecognized card transaction** — $248.75 | A member reports they still have their card; the transaction location differs from their profile. | An investigation recommendation is not a fraud determination. |
| **Possible duplicate merchant charge** — $86.40 | Two equal grocery charges appear; no receipt has been supplied. | Matching amounts are not proof; the sample mock requests more information. |
| **Conflicting evidence / specialist escalation** — $1,250.00 | Authorization and settlement details conflict; merchant agreement and receipt are missing. | Conflicting or missing evidence should be surfaced, not invented away. |

The live Foundry agents can vary in wording and disposition. The application
still enforces structured output, known evidence citations, stage prerequisites,
and the approval gate. Mock mode is deterministic and useful for rehearsals.

## What the sample shows

| Step | Owner | Behavior |
|---|---|---|
| Intake | Dashboard + API | Select one of three fictional member requests |
| Parallel analysis | Logic Apps | Investigation and policy agents run independently |
| Agent tools | Foundry + Logic Apps | Each agent reads case context and records a structured finding |
| Synthesis | Recommendation agent | Combines findings with evidence citations and a draft message |
| Human decision | Reviewer + Logic Apps | Workflow durably waits; approve, reject, or expire |
| Finalization | Deterministic API | Only an approved case gets an idempotent, simulated handoff |

```mermaid
flowchart LR
  UI[MemberFlow dashboard] --> API[Case and approval API<br/>Azure Container Apps]
  API -->|Request trigger| LA[Logic Apps Standard<br/>stateful workflow]
  LA --> I[Foundry investigation agent]
  LA --> P[Foundry policy agent]
  I --> R[Foundry recommendation agent]
  P --> R
  I -. case context / finding tools .-> API
  P -. case context / finding tools .-> API
  R -. case context / finding tools .-> API
  R --> H[Durable human approval wait]
  UI -->|Reviewer decision| API
  H --> F[Deterministic approval check<br/>simulated case update]
  F --> API
  API --> B[(Blob state<br/>ETag concurrency)]
```

## User walkthrough: end to end

1. Open the Azure dashboard using the launcher above. Confirm the badge says
   **Azure Logic Apps / Foundry agents (preview)**. Select **Unrecognized card
   transaction** and click **Run agentic workflow**.
2. In a separate Azure Portal tab, open **rg-memberflow →
   memberflow-workflows-eazp6gbcqlxcq → Workflows → dispute-review → Designer**.
   Show the `Investigate` and `Check_policy` Agent actions running independently.
3. Expand an Agent action. Show the two tools: **Get_case_context** (read fixed
   case evidence and policy) and **Record_finding** (save a validated structured
   finding). The API controls the case ID, endpoint, and role; the agent cannot
   choose an arbitrary URL or call approval/finalization.
4. Return to the dashboard. Wait for **awaiting approval**. Show the investigation,
   policy, and recommendation outputs, plus their evidence IDs. Expand **Inspect
   structured output** and **Source evidence and sample policy** to show the
   distinction between the model’s response and the fixed source facts.
5. Enter a fictional reviewer alias and rationale, for example:
   `Reviewed synthetic evidence; approve the simulated specialist handoff.`
   Click **Approve simulated handoff**. Azure checks for a decision about every
   10 seconds; the dashboard also polls, so completion can take a little longer.
6. Show **completed** and a `SYN-…` reference. No account was changed, no refund
   was issued, and no message was actually sent to a member. The member message
   in the recommendation is a draft only.
7. For a second run, select **Possible duplicate merchant charge** or **Conflicting
   evidence / specialist escalation**. You can also click **Reject recommendation**
   to verify that no simulated handoff happens. The Azure approval deadline
   is 30 minutes; no decision means no action.

To verify durability, close and reopen the dashboard while a case is
awaiting approval. Keep the case UUID and use **Resume a case by ID**. The Azure
workflow continues waiting even when the browser is closed. In the portal, open
**Run history** for the same workflow to see action status and wait behavior.

**Key takeaway:** “Foundry provides the reasoning; Logic Apps owns
orchestration and tools; deterministic application code enforces approval. The
model cannot authorize a financial action.”

## Run locally

Prerequisites: **Python 3.12+** and PowerShell. The local launcher and test
commands work in Windows PowerShell 5.1 or PowerShell 7. From this folder:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\scripts\run-local.ps1
```

Open **http://127.0.0.1:8000**. Choose a scenario, run it, inspect the findings,
enter a rationale, and approve or reject. Local mode requires no keys.
Use **Resume a case by ID** after a browser refresh.

```powershell
# With the server running, in another terminal:
.\scripts\smoke.ps1
.\.venv\Scripts\python.exe -m pytest -q
```

Local SQLite state persists in `.data\cases.db`. Analysis runs in a background
thread and is **not restart-durable**. A case already awaiting approval can be
reopened after restart; interrupted analysis must be restarted with a new case.
Only the Azure stateful workflow shows durable execution and resumption.
Never expose the keyless local server beyond loopback.

## Deploy the native Azure sample

This creates billable Azure resources. Nothing is deployed by cloning or running
the local sample. The deployment script is Windows-specific because it uses DPAPI
for locally saved sample credentials.

### 1. Prerequisites and access

- Azure CLI, Bicep CLI, PowerShell 7, Python 3.12+, and the Logic Apps CLI extension.
- Sign in yourself with `az login`; explicitly supply the target subscription.
- Deployment rights for resources, **custom role definitions and role assignments**.
  Contributor alone cannot create all the RBAC resources.
- A **Foundry project**, not a hub project, with a compatible deployed model,
  for example `gpt-4.1-mini`. The setup operator needs Foundry User (or equivalent
  agent-authoring data-plane permissions) on the project.
- A region where **Logic Apps Standard**, its preview Foundry Agent integration,
  Container Apps, and ACR Tasks are available. Model quota and availability are
  separate; the sample defaults are not a capacity guarantee.
- Register `Microsoft.Web`, `Microsoft.App`, `Microsoft.Storage`,
  `Microsoft.OperationalInsights`, `Microsoft.ContainerRegistry`,
  `Microsoft.ManagedIdentity`, and `Microsoft.CognitiveServices` if not registered.
- This hosting configuration requires Shared Key and public network access on
  the dedicated Standard runtime/content storage account. The separate case
  account also requires public network access for the Container Apps dashboard,
  but remains keyless and disallows anonymous Blob access. The approved
  `SecurityControl: Ignore` tag is applied only to these two dedicated sample
  accounts so their declared network settings are retained. The script checks
  runtime Shared Key before building images.

```powershell
az bicep install
az extension add --name logicapp
.\.venv\Scripts\python.exe -m pip install -e ".[azure,dev]"
```

### 2. Use an existing Foundry project, or provision a sample project

Reuse an existing project when possible. Obtain its **ARM resource ID** and
**project endpoint** from the portal, and its **model deployment name** (not just
the model family). Project endpoints look like
`https://<account>.services.ai.azure.com/api/projects/<project>`.

Alternatively, explicitly provision new sample Foundry infrastructure:

```powershell
az group create --subscription "<subscription-id>" --name "rg-memberflow" --location eastus2
az deployment group create --subscription "<subscription-id>" `
  --resource-group "rg-memberflow" --name memberflow-foundry `
  --template-file .\infra\foundry.bicep `
  --parameters accountName="<globally-unique-name>" location=eastus2
```

Read `projectResourceId`, `projectEndpoint`, and `modelDeployment` from the returned
outputs. The template creates an AI Services account, a project, and a model
deployment. Adjust `modelName`, `modelVersion`, `modelSku`, and `capacity` to an
available, tool-capable model in your subscription. The default `GlobalStandard`
model SKU is **not** a data-residency guarantee.

### 3. Deploy

```powershell
.\scripts\deploy.ps1 `
  -SubscriptionId "<subscription-id>" `
  -ResourceGroup "rg-memberflow" `
  -Location "eastus2" `
  -FoundryProjectResourceId "<projectResourceId-from-Azure>" `
  -FoundryProjectEndpoint "<projectEndpoint-from-Azure>" `
  -ModelDeployment "gpt-4.1-mini"
```

The script provisions foundational infrastructure, builds the dashboard image
with **ACR Tasks** (no local Docker daemon required), creates three immutable
Foundry agent versions, deploys the Standard workflow app and dashboard, assigns
the workflow's **system-assigned identity** Foundry User on the project, packages
and ZIP-deploys the workflow, and runs an approved synthetic smoke journey.
It prints the dashboard URL and Standard workflow app name.

The Bicep resource deployments and state updates are repeatable. Each deployment
creates new agent versions and a new image tag; this is intentional versioning,
not strict artifact-level idempotency. Avoid deploying while using active
cases. RBAC can take several minutes to propagate; if the smoke check fails, inspect
the failure, wait for propagation if applicable, then rerun `smoke.ps1` with keys
loaded. Failed cases remain visible; failures are not relabeled as successes.

### 4. Unlock the dashboard

Use the [quick-start launcher](#quick-start-use-the-deployed-azure-environment) if
this is the same Windows user and machine that ran deployment. The script below
is only for manual key access when that launcher is not available.

Three distinct random keys separate **operator**, **reviewer**, and internal
**workflow/tool** access. They are saved as Windows DPAPI-encrypted SecureStrings
in ignored `.deploy\credentials.xml`; do not commit, share, or copy that file.
On the same Windows account/computer, open the Azure dashboard with both sample
keys automatically filled and scenarios loaded:

```powershell
.\scripts\open-dashboard.ps1
```

From the project directory, simply run `.\scripts\open-dashboard.ps1`. The launcher
supports Windows PowerShell 5.1 and PowerShell 7. It starts Microsoft Edge, uses
an isolated browser profile, and keeps the terminal open
until you close the browser. It installs the optional Playwright Python package
on first use if missing; Microsoft Edge must already be installed. The workflow
key is never sent to the browser. No clipboard, URL parameters, or browser
storage are used for credentials. For a manual launch, expand **Access
credentials** and use the keys from `.deploy\credentials.xml` as described in
`docs\walkthrough.md`.

The browser retains entered keys only in page memory, not local/session storage.
Keys identify a **sample role**, not an individual. The reviewer alias is
self-declared and must not be presented as verified enterprise identity.

For manual access only, run the following in PowerShell and paste the clipboard
into **Operator key**, click **Load scenarios**, then repeat for **Reviewer key**:

```powershell
$keys = Import-Clixml .\.deploy\credentials.xml
[System.Net.NetworkCredential]::new('', $keys.operator).Password | Set-Clipboard
# Paste into Operator key, then run this line for the reviewer:
[System.Net.NetworkCredential]::new('', $keys.approver).Password | Set-Clipboard
# After pasting the reviewer key, clear the clipboard:
Set-Clipboard -Value ''
```

### 5. Show the real workflow designer

In Azure Portal, open the printed Standard logic app → **Workflows** →
**dispute-review** → **Designer**. Show the parallel **Investigate** and
**Check policy** Agent actions, their two tools, the synthesis join, and the
durable approval loop. In Foundry, show the three named agents and their
instructions/versions. Keep the dashboard open for the member journey and reviewer
decision. The API journal is a sample case history, not an immutable compliance audit.

If the preview is unavailable in your region/runtime, do **not** present the mock
path as native Foundry integration. Follow the [designer setup guide](https://learn.microsoft.com/azure/logic-apps/automate-foundry-agents-with-workflows)
to verify the connection and agent selection, or choose another supported region.
The [implementation notes](docs/architecture.md) list the exact preview schema sources.

## Alternative execution modes

| Mode | Command | What actually runs |
|---|---|---|
| Local, no Azure | `.\scripts\run-local.ps1` | SQLite + Python parallel simulator + deterministic mock outputs |
| Azure, no LLM | Deploy with `-AgentMode mock` and no project parameters | Real Standard workflow; HTTP actions call deterministic mock stages |
| Azure, native (default) | Deploy with a Foundry project | Native Agent actions invoke versioned Foundry agents and workflow tools |

For local experimentation only, `run-local.ps1 -Foundry` enables direct model
calls using `FOUNDRY_ENDPOINT` (account inference endpoint) and `MODEL_DEPLOYMENT`,
with your Azure CLI identity. This is **not** the native Foundry-agent integration
and is not the primary customer reference implementation.

## Architecture and responsibilities

| Component | Responsibility |
|---|---|
| **Microsoft Foundry** | Stores three versioned prompt agents: `memberflow-investigation`, `memberflow-policy`, and `memberflow-recommendation`. They receive their role instructions and the same deployed model, `gpt-4.1-mini` in this sample. |
| **Azure Logic Apps Standard** | Owns the HTTP trigger, native Agent actions, parallel branches, synthesis join, retries, human-approval wait, and finalization call. The workflow is stateful. |
| **Azure Container Apps** | Hosts the FastAPI dashboard/API. It serves synthetic evidence, validates and stores agent findings, records reviewer decisions, and permits only an approved simulated handoff. It does **not** invoke the Azure agents. |
| **Azure Blob Storage** | Stores one JSON object per case. ETag concurrency checks prevent lost parallel updates. Case storage is keyless and disallows anonymous Blob access. |
| **Azure Container Registry** | Builds and stores the dashboard image. The deployment script uses ACR Tasks; no local Docker daemon is required. |
| **Managed identities / RBAC** | The workflow’s system identity gets Foundry User on the project. The API’s user-assigned identity gets case-container Blob access and workflow trigger-callback permission. No model API key is stored in code. |

The agent tools are intentionally narrow. The API verifies that evidence IDs
belong to the current synthetic case or sample policy, and that recommendation
cannot precede both specialist findings. Approval is a separate reviewer-key
endpoint; finalization checks persisted approval and is idempotent. The sample
keys identify roles, not verified people. The reviewer alias is self-declared.

## Repository map

| Path | Purpose |
|---|---|
| `app\static\` | Responsive, dependency-free user dashboard |
| `app\prompts\` | Investigation, policy, and recommendation instructions |
| `app\` | Case state, schemas, API, local simulator, and approval enforcement |
| `logicapps\` | Standard host configuration and managed-identity Foundry connection |
| `infra\workflow.json` | Durable control-flow template |
| `scripts\build_workflow.py` | Produces native Agent actions, tools, and deployment ZIP |
| `scripts\create_agents.py` | Creates versioned Foundry prompt agents from source prompts |
| `infra\foundation.bicep` | ACR, identities, Blob state, Standard runtime storage/plan, ACA environment |
| `infra\main.bicep` | Dashboard/API, Standard workflow app, settings, scoped dispatch RBAC |
| `infra\foundry*.bicep` | Optional Foundry infrastructure and workflow-to-project RBAC |
| `scripts\deploy.ps1` | Explicit-subscription, staged deployment and smoke execution |
| `scripts\open-dashboard.ps1` | Windows launcher that opens Edge and automatically fills the sample keys |
| `scripts\open_dashboard.py` | Browser automation used by the launcher; keys are supplied through stdin |
| `scripts\smoke.ps1` | Creates a synthetic case, waits for approval, approves, and verifies completion |
| `tests\` | Approval safety, concurrency, schema/citation checks, packaging, and launcher tests |
| `docs\walkthrough.md` | Walkthrough and three customer scenarios |
| `docs\architecture.md` | Trust boundaries, durability, limitations, and production roadmap |

To inspect the generated native definition without deploying:

```powershell
.\.venv\Scripts\python.exe -m scripts.build_workflow
Expand-Archive .\.deploy\logicapps.zip -DestinationPath .\.deploy\inspect -Force
# Open .deploy\inspect\dispute-review\workflow.json
```

## Costs, troubleshooting, and cleanup

**Costs:** WS1 runs continuously, the API keeps one minimum replica, and storage,
ACR/ACR Tasks, logging, and model tokens incur additional charges. This is not a
zero-cost or scale-to-zero deployment. Remove sample resources after use if you do
not need them running.

| Symptom | What to check |
|---|---|
| Dashboard shows `401` or scenarios will not load | Use the launcher; verify the saved operator key is for this deployment. The reviewer key cannot load scenarios. |
| `409` when approving or finalizing | The case may already be decided, expired, or still waiting for prerequisites. Refresh or resume the case by UUID. |
| `422` from a workflow tool | The agent finding did not match the expected schema or used an unknown evidence ID. Inspect the failed action and API logs. |
| `502` when starting a case | The workflow trigger could not be reached; check workflow health, callback RBAC, and the Container Apps logs. |
| Workflow is not registered or appears unhealthy | In Azure Portal, inspect Standard workflow health and host logs; confirm the ZIP was deployed and the Foundry project connection has managed-identity access. |
| Browser launcher says credentials are missing | The `.deploy\credentials.xml` file belongs to the Windows user that deployed the sample. Deploy again as that user or ask that user to run the launcher. |

Secure inputs/outputs intentionally hide credential-bearing actions. No automatic
fallback from a live-agent failure to mock output exists. The local simulator
is separate and should be clearly labeled if used as a backup.

**Cleanup:** delete the dedicated sample resource group in the portal only after
checking that it contains no shared resources. If you reused a Foundry project,
its agent versions and the Foundry User assignment created by
`infra\foundry-access.bicep` are outside the sample resource group's lifecycle;
remove those named sample agents/versions and the corresponding assignment
separately. Purge `.deploy\credentials.xml` and rotate/revoke keys when retiring
the sample. No cleanup script deletes Azure resources automatically.

## Microsoft references

- [Automate Microsoft Foundry agents with workflows](https://learn.microsoft.com/azure/logic-apps/automate-foundry-agents-with-workflows)
- [Create autonomous AI agentic workflows in Azure Logic Apps](https://learn.microsoft.com/azure/logic-apps/create-autonomous-agent-workflows)
- [Foundry workflow retirement and migration guidance](https://learn.microsoft.com/azure/foundry/agents/concepts/workflow)
