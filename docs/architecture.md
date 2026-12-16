# Architecture and implementation notes

## Runtime boundaries

The default Azure build uses **Logic Apps Standard stateful** orchestration, not
`Microsoft.Logic/workflows` Consumption resources. The control-flow source is
`infra\workflow.json`; `scripts\build_workflow.py` substitutes three native
`Agent` actions and packages the Standard host, connection, and workflow files.
The resulting `.deploy\logicapps.zip` contains:

```text
host.json
connections.json
dispute-review/workflow.json
```

Each Agent action selects `agentModelType: FoundryAgentServiceV2`, an agent name,
and a pinned agent version. The Foundry project connection uses the **workflow
app's system-assigned managed identity**, not the dashboard's user-assigned
identity. Foundry owns the prompts/model/version; workflow tool definitions
remain in Logic Apps.

**No Container Apps agent bridge exists in native mode.** Container Apps serves
only the browser UI, fixed scenario/evidence data, typed finding persistence,
approval APIs, status, and final simulated handoff. Its optional mock stage
endpoints are not used in the native workflow. The Python `Agents` class is for
local/direct-model experimentation and the explicit Azure mock alternative.

## Agent tools

Each native agent has exactly these tools:

- **Get_case_context:** a fixed HTTP GET action returning the current synthetic
  request, sample policy, and persisted prior findings.
- **Record_finding:** a fixed HTTP POST action using an agent-generated `finding`
  argument with a role-specific JSON Schema.

Case identifiers, endpoint hosts, authentication headers, and destination role
are fixed by workflow code, not selected by the agent. The API validates the
Pydantic schema, evidence-ID membership, stage prerequisites, and case state
before persistence. If an agent fails to call Record_finding, downstream
recommendation/approval checks fail closed. There is no "approval" tool.

The schema makes findings inspectable, not necessarily correct. A valid citation
ID does not establish that its associated claim is grounded. Human review remains
necessary. This is not a prompt-injection defense certification or legal policy
engine.

## Persistence, concurrency, and retries

The Azure API stores one JSON blob per case. Conditional ETag writes with bounded
retries prevent lost updates from parallel agent branches or concurrent reviewer
decisions. SQLite uses `BEGIN IMMEDIATE` for the local equivalent.

Stage recording is first-write-wins and returns a previously stored result for
retries. Concurrent duplicate agent invocations may still consume model tokens;
this is not exactly-once agent execution. Finalization atomically records one
simulated result/event. A real external system would additionally need a stable
idempotency key and transactional outbox/inbox or equivalent delivery guarantee.

The browser sends a create request; the API stores the case, obtains a signed
trigger callback through ARM using a tightly scoped custom role, and invokes
the Standard request trigger. The trigger returns `202` before analysis. The SAS
is not sent to the browser or logged. A dispatch failure marks the case failed.
There is **no durable submission outbox**: process loss between persistence and
dispatch can strand a created case. Production needs reconciliation and a queue.

Workflow HTTP actions retry transient failures. Agent actions have an eight-step
bound. The two specialist branches join before synthesis. A persisted approval
deadline starts only after recommendation; the workflow checks status every ten
seconds with a bounded `Until` loop. Approvals received before the deadline remain
valid even if finalization runs after it. Late approval, rejection, expiration,
missing evidence, malformed output, or workflow failure never authorizes a
financial action.

Expiration is evaluated on status reads/finalization, not by a separate local
scheduler. In Azure the workflow performs the reads even if no browser is open.
If the API or state store is unavailable, the workflow may fail; there is no
guarantee that a human can review an outage-affected case. Failure-recording
failure is visible in the failed Logic Apps run rather than hidden.

## Identities and secrets

| Caller | Access |
|---|---|
| Browser operator key | Synthetic scenario read, case creation and case read |
| Browser reviewer key | Approve or reject a case awaiting a decision |
| Workflow/tool key | Case context, validated findings, status, approval request, finalization |
| Dashboard user-assigned managed identity | Its case container (Blob Data Contributor), ACR pull, callback lookup on this workflow app |
| Logic Apps system-assigned managed identity | Foundry User on the chosen project |

There are no model API keys. Sample role keys are secure Bicep parameters and
Container Apps secrets; the workflow key is also an app setting required by the
workflow actions. Inputs/outputs for credential-bearing HTTP actions are secured.
The Standard runtime uses its own Storage connection string for runtime/content;
it is separate from case Blob storage, where shared-key authentication is disabled.

The operator can read all sample cases if they know a UUID; there is no tenant/member
authorization model. Reviewer identity is a typed alias, not a verified principal.
Public endpoints plus role keys are a **sample-only simplification**. Before real
data: Entra-protected API/APIM, app roles, verified distinct requester/reviewer
principals, private ingress/egress where appropriate, Key Vault, credential rotation,
rate limits, and institution-approved authorization policies.

## Observability and operations

The UI shows the case event journal and structured findings. Native execution,
tool activity, and durable waits are inspected in Standard workflow run history.
Container Apps logs go to the deployed Log Analytics workspace. The case journal
is mutable JSON, not tamper-evident audit storage; implement append-only audit,
correlated OpenTelemetry, retention/redaction policies, alerting, dead-letter
handling, and operational dashboards before production.

The provided deployment assumes Azure public cloud and public service endpoints,
a single subscription, and an existing Foundry project or explicitly provisioned
sample project. Sovereign clouds, restricted networks, cross-tenant/subscription
authorization, and organization policy restrictions require additional design.
Network isolation is not solved by disabling public access on these templates:
all dependent routes, DNS, connector access, storage, and deployment paths must
be designed together.

## Production backlog, deliberately not represented as implemented

1. Replace sample keys with enterprise identity and enforce separation of duties.
2. Add durable event intake/outbox and idempotent enterprise connector delivery.
3. Move to governed, permission-aware retrieval and approved institution policies.
4. Add threat modeling, PII handling, formal audit, retention, recovery, and load tests.
5. Establish task-specific agent evaluations, adversarial tests, and release gates.
6. Validate preview availability, support commitments, residency, quotas, and costs.

## Verified design references

- [Requested integration architecture and preview notice](https://learn.microsoft.com/azure/logic-apps/automate-foundry-agents-with-workflows)
- [Agent tools, stateful requirements, and managed identity](https://learn.microsoft.com/azure/logic-apps/create-autonomous-agent-workflows)
- [Foundry workflow retirement and migration guidance](https://learn.microsoft.com/azure/foundry/agents/concepts/workflow)
- [Standard trigger callback management API](https://learn.microsoft.com/rest/api/appservice/workflow-triggers/list-callback-url)
- [Microsoft designer Agent manifest](https://github.com/Azure/LogicAppsUX/blob/main/libs/logic-apps-shared/src/designer-client-services/lib/standard/manifest/agentloop.ts)
- [Microsoft connection serialization](https://github.com/Azure/LogicAppsUX/blob/main/libs/logic-apps-shared/src/designer-client-services/lib/standard/connection.ts)
- [Microsoft reference Agent/tool workflow shape](https://github.com/Azure/logicapps/blob/master/agentic-sap-workflows/Workflows/AgenticIDocFilteringWorkflow.json)

The preview source schema can evolve. Local tests validate generated structure and
application invariants; they do not prove that a subscription/region supports the
native runtime. An actual deployment plus native smoke journey is the Azure
acceptance gate, and must be run against the intended project.
