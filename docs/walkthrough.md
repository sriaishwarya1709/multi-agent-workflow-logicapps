# Walkthrough: MemberFlow

## Positioning (one minute)

"We separate intelligence from process. Foundry owns each specialist agent.
Logic Apps owns triggers, parallel work, durable waits, and enterprise actions.
Neither an LLM's confidence nor its instructions can bypass our approval gate."

This is a fictional credit-union scenario inspired by a customer discussion.
It contains no customer-provided data, actual institution policy, regulatory
interpretation, production integration, or automated financial decision.

Use the **Azure native** mode for the linked Microsoft Learn architecture. In
local or Azure mock mode, point out the mode badge and call it a simulator.
The Foundry connection is preview; do not describe the entire stack as GA.

## Main journey (five minutes)

1. Open the dashboard and select **Unrecognized card transaction**. Point to the
   synthetic member alias, merchant, and fixed evidence rather than real PII.
2. Select **Run agentic workflow**. In the Azure designer, open that run and show
   **Investigate** and **Check policy** on independent branches.
3. Expand an Agent action in the designer. Show **Get case context** and
   **Record finding** as workflow actions exposed to the Foundry agent as tools.
   The LLM decides tool use; deterministic application code validates saved data.
4. Return to the dashboard. Inspect each structured finding, its citations,
   unresolved facts, and the recommendation's draft member message.
5. At **awaiting approval**, explain that no case update has occurred. In Azure,
   the Standard stateful runtime persists the workflow while it waits. Close and
   reopen the dashboard if useful; retain the case ID and enter it to resume.
6. Enter a fictional reviewer alias and a rationale. Select **Approve simulated
   handoff**. Azure checks the decision every ten seconds; the final dashboard
   update might take a little longer. Show the `SYN-` case reference.
7. Emphasize: the final operation is a **simulated specialist handoff**, not a
   reimbursement, fraud finding, account change, or message actually sent.

## Branches and expected outcomes

| Journey | Explain | Expected local mock result |
|---|---|---|
| Unauthorized | Member report and location anomaly are evidence, not proof | Investigate → human approval |
| Duplicate | Two equal settled amounts are not enough to conclude duplication | Request information → human approval |
| Complex | Inconsistent evidence should be surfaced, not guessed away | Escalate → human approval |
| Reject | Humans can disagree; no simulated handoff occurs | Rejected, no result |
| Expire | No response must never mean consent | Expired, no result |

Live Foundry wording and dispositions can vary; schema, citation membership,
stage ordering, and the human gate are enforced independently of model output.
Confidence is qualitative and uncalibrated.

For a quick local expiration test, set `$env:APPROVAL_MINUTES='1'` before
starting the server and wait one minute **after** the approval request. Reset
it to `30` afterward. The Azure default is 30 minutes. The loop has an independent
35-minute execution bound.

## Questions to anticipate

**"Can this update our case-management system?"**
Replace only the final simulated update with an approved, idempotent enterprise
connector or integration. Add verified reviewer identity, business authorization,
and transactional controls first. Do not expose that action as an agent tool.

**"Can an agent use our other systems?"**
Yes, the same native Agent action can expose connector actions or workflows as
tools. In this POC the allowed tools are intentionally narrow and case-bound.
Add scoped, governed integrations instead of a generic arbitrary-URL tool.

**"Why not use only a prompt that says 'ask a human'?"**
Instructions can influence a model but cannot authorize a business action.
The finalization endpoint reads persisted approval state and rejects bypasses.

**"Is this production ready?"**
No. It proves orchestration and integration patterns. Preview availability,
networking, identity, data governance, formal audit, resilience, and banking
controls need a separate production design. See `architecture.md`.

**"Is this a Foundry hosted agent?"**
No. These are ordinary versioned Foundry prompt agents called through Standard's
native Agent action, matching the article. Hosted-agent/code-first orchestration
is a different option, not something silently implemented by this sample.
