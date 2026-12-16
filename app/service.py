import copy
import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import httpx

from app.agents import validate_finding
from app.fixtures import SCENARIOS
from app.store import Conflict

logger = logging.getLogger(__name__)
TERMINAL = {"completed", "rejected", "expired", "failed"}


def now():
    return datetime.now(UTC)


def event(case, name, detail):
    case["events"].append({"at": now().isoformat(), "name": name, "detail": detail})


def expire(case):
    if case["status"] == "awaiting_approval" and now() >= datetime.fromisoformat(
        case["approval_deadline"]
    ):
        case["status"] = "expired"
        event(case, "approval_expired", "No action taken; create a new case to review again.")


class WorkflowService:
    def __init__(self, settings, store, agents, credential=None):
        self.settings, self.store, self.agents = settings, store, agents
        self.credential = credential

    def create(self, scenario):
        case = {
            "id": str(uuid.uuid4()),
            "scenario": scenario,
            "request": copy.deepcopy(SCENARIOS[scenario]),
            "status": "created",
            "agent_mode": self.settings.agent_mode,
            "orchestrator": self.settings.orchestrator,
            "created_at": now().isoformat(),
            "approval_deadline": None,
            "approval": None,
            "stages": {},
            "events": [],
            "result": None,
        }
        event(case, "case_created", "Synthetic case accepted; no real member data.")
        self.store.create(case)
        return case

    def get(self, case_id):
        case = self.store.get(case_id)
        if case["status"] == "awaiting_approval" and now() >= datetime.fromisoformat(
            case["approval_deadline"]
        ):
            return self.store.mutate(case_id, expire)
        return case

    def stage(self, case_id, role):
        if self.settings.agent_mode == "foundry-native":
            raise Conflict("Azure agents must run in the native Logic Apps Agent action")
        if role not in {"investigation", "policy", "recommendation"}:
            raise Conflict("Unknown agent stage")
        case = self.get(case_id)
        if role in case["stages"]:
            return case["stages"][role]
        if case["status"] not in {"created", "analyzing"}:
            raise Conflict("Case is not accepting agent stages")
        if role == "recommendation" and not {"investigation", "policy"} <= case["stages"].keys():
            raise Conflict("Both specialist findings are required")
        result = self.agents.run(role, case)
        return self.record_finding(case_id, role, result)

    def record_finding(self, case_id, role, payload):
        if role not in {"investigation", "policy", "recommendation"}:
            raise Conflict("Unknown agent stage")
        case = self.get(case_id)
        if role in case["stages"]:
            return case["stages"][role]
        if role == "recommendation" and not {"investigation", "policy"} <= case["stages"].keys():
            raise Conflict("Both specialist findings are required")
        result = validate_finding(role, payload, case)

        def save(current):
            if role in current["stages"]:
                return
            if current["status"] not in {"created", "analyzing"}:
                raise Conflict("Case is no longer accepting agent stages")
            current["status"] = "analyzing"
            current["stages"][role] = result
            event(current, f"{role}_completed", result["summary"])

        return self.store.mutate(case_id, save)["stages"][role]

    def request_approval(self, case_id):
        def save(case):
            if case["approval_deadline"] is not None:
                return
            if case["status"] in TERMINAL or "recommendation" not in case["stages"]:
                raise Conflict("Recommendation required before approval")
            case["status"] = "awaiting_approval"
            case["approval_deadline"] = (
                now() + timedelta(minutes=self.settings.approval_minutes)
            ).isoformat()
            event(case, "approval_requested", "Workflow paused for a human reviewer.")

        return self.store.mutate(case_id, save)

    def approve(self, case_id, approval):
        # Expiration is persisted even when the subsequent approval attempt is rejected.
        self.get(case_id)

        def save(case):
            if case["status"] != "awaiting_approval":
                raise Conflict("Case is not awaiting approval (already decided or expired)")
            if now() >= datetime.fromisoformat(case["approval_deadline"]):
                raise Conflict("Approval deadline has passed")
            case["approval"] = approval.model_dump() | {"at": now().isoformat()}
            case["status"] = approval.decision
            event(case, f"human_{approval.decision}", f"Reviewer: {approval.reviewer}")

        return self.store.mutate(case_id, save)

    def complete(self, case_id):
        def save(case):
            expire(case)
            if case["status"] in {"completed", "rejected", "expired"}:
                return
            if case["status"] != "approved" or not case["approval"]:
                raise Conflict("A human approval is required; no side effect performed")
            case["result"] = {
                "simulated": True,
                "case_reference": f"SYN-{case['id'][:8].upper()}",
                "disposition": case["stages"]["recommendation"]["disposition"],
                "action": "Prepared a simulated specialist case; no account or money changed.",
            }
            case["status"] = "completed"
            event(case, "simulated_case_updated", case["result"]["action"])

        return self.store.mutate(case_id, save)

    def fail(self, case_id):
        def save(case):
            if case["status"] in TERMINAL:
                return
            case["status"] = "failed"
            event(
                case, "workflow_failed", "Execution failed. Review server or Logic Apps run logs."
            )

        return self.store.mutate(case_id, save)

    def run_local(self, case_id):
        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [
                    pool.submit(self.stage, case_id, role) for role in ("investigation", "policy")
                ]
                for future in futures:
                    future.result()
            self.stage(case_id, "recommendation")
            self.request_approval(case_id)
        except Exception:
            logger.exception("Local workflow failed for case %s", case_id)
            self.fail(case_id)

    def dispatch(self, case_id):
        """Resolve the trigger SAS at runtime; it is never sent to the browser or logged."""
        from azure.core.exceptions import AzureError

        try:
            token = self.credential.get_token("https://management.azure.com/.default").token
            resource = self.settings.workflow_resource_id
            with httpx.Client(timeout=30) as client:
                response = client.post(
                    f"https://management.azure.com{resource}/hostruntime/runtime/webhooks/"
                    "workflow/api/management/workflows/dispute-review/triggers/manual/listCallbackUrl",
                    params={"api-version": "2022-03-01"},
                    headers={"Authorization": f"Bearer {token}"},
                )
                response.raise_for_status()
                invoked = client.post(response.json()["value"], json={"case_id": case_id})
                invoked.raise_for_status()
        except (httpx.HTTPError, AzureError, KeyError, ValueError):
            # Do not log request URLs: Logic Apps trigger URLs contain SAS credentials.
            logger.error("Logic Apps dispatch failed for case %s", case_id)
            self.fail(case_id)
            raise RuntimeError("Logic Apps dispatch failed; case marked failed") from None
