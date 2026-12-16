import copy
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from zipfile import ZipFile

import httpx
import pytest
from fastapi.testclient import TestClient

from app.agents import Agents
from app.config import Settings
from app.main import create_app
from app.models import Approval
from app.service import WorkflowService, now
from app.store import Conflict, SqliteStore
from scripts.build_workflow import build, package


@pytest.fixture
def client(tmp_path):
    settings = Settings(database=str(tmp_path / "cases.db"))
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def new_case(client, scenario="unauthorized"):
    response = client.post("/api/cases", json={"scenario": scenario})
    assert response.status_code == 202
    return response.json()["case_id"]


def decision(value="approved"):
    return {
        "decision": value,
        "reviewer": "Demo Reviewer",
        "comment": "Reviewed synthetic evidence.",
    }


@pytest.mark.parametrize(
    "scenario,disposition",
    [
        ("unauthorized", "investigate"),
        ("duplicate", "request_information"),
        ("complex", "escalate"),
    ],
)
def test_full_journey_requires_human_and_records_citations(client, scenario, disposition):
    case_id = new_case(client, scenario)
    case = client.get(f"/api/cases/{case_id}").json()
    assert case["status"] == "awaiting_approval"
    assert case["result"] is None
    assert set(case["stages"]) == {"investigation", "policy", "recommendation"}
    assert case["stages"]["recommendation"]["disposition"] == disposition
    blocked = client.post(f"/internal/cases/{case_id}/complete")
    assert blocked.status_code == 409
    assert client.post(f"/api/cases/{case_id}/approval", json=decision()).status_code == 200
    final = client.get(f"/api/cases/{case_id}").json()
    assert final["status"] == "completed"
    assert final["result"]["simulated"] is True
    assert final["result"]["case_reference"].startswith("SYN-")
    assert final["result"]["disposition"] == disposition
    assert client.post(f"/internal/cases/{case_id}/complete").json() == final
    assert sum(e["name"] == "simulated_case_updated" for e in final["events"]) == 1


def test_rejection_prevents_finalization(client):
    case_id = new_case(client)
    response = client.post(f"/api/cases/{case_id}/approval", json=decision("rejected"))
    assert response.status_code == 200
    final = client.post(f"/internal/cases/{case_id}/complete").json()
    assert final["status"] == "rejected"
    assert final["result"] is None
    assert client.post(f"/api/cases/{case_id}/approval", json=decision()).status_code == 409


def test_expired_decision_cannot_be_approved(client):
    case_id = new_case(client)
    store = client.app.state.service.store
    store.mutate(
        case_id,
        lambda case: case.update(approval_deadline=(now() - timedelta(seconds=1)).isoformat()),
    )
    assert client.post(f"/api/cases/{case_id}/approval", json=decision()).status_code == 409
    expired = client.get(f"/api/cases/{case_id}").json()
    assert expired["status"] == "expired"
    assert expired["approval"] is None
    assert expired["result"] is None
    assert client.post(f"/internal/cases/{case_id}/complete").json()["status"] == "expired"


def test_parallel_decisions_only_one_wins(client):
    case_id = new_case(client)
    service = client.app.state.service

    def approve():
        try:
            service.approve(case_id, Approval(**decision()))
            return "accepted"
        except Conflict:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: approve(), range(2)))
    assert sorted(results) == ["accepted", "conflict"]


def test_stage_prerequisites_and_idempotent_parallel_storage(client):
    service = client.app.state.service
    case_id = service.create("duplicate")["id"]
    with pytest.raises(Conflict, match="Both specialist"):
        service.stage(case_id, "recommendation")
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(service.stage, case_id, role) for role in ("investigation", "policy")
        ]
        for future in futures:
            future.result()
    before = service.get(case_id)
    service.stage(case_id, "policy")
    assert service.get(case_id) == before
    assert set(before["stages"]) == {"policy", "investigation"}


def test_legacy_policy_citation_is_normalized_to_synthetic_identifier(client):
    service = client.app.state.service
    case_id = service.create("unauthorized")["id"]
    case = service.get(case_id)
    finding = Agents._mock("policy", case)
    finding["evidence_ids"] = ["DEMO-POLICY-001"]
    result = service.record_finding(case_id, "policy", finding)
    assert result["evidence_ids"] == ["SYN-POLICY-001"]


def test_invented_citations_rejected_before_human_review(client):
    service = client.app.state.service
    case_id = service.create("unauthorized")["id"]
    finding = Agents._mock("investigation", service.get(case_id))
    finding["evidence_ids"] = ["INVENTED-ID"]
    response = client.post(f"/internal/cases/{case_id}/findings/investigation", json=finding)
    assert response.status_code == 422
    assert service.get(case_id)["stages"] == {}
    assert client.post(f"/internal/cases/{case_id}/request-approval").status_code == 409


def test_native_tool_payloads_enforce_schema_order_and_case_scope(client):
    service = client.app.state.service
    case_id = service.create("complex")["id"]
    case = service.get(case_id)
    recommendation = Agents._mock("recommendation", case)
    path = f"/internal/cases/{case_id}/findings"
    assert client.post(f"{path}/recommendation", json=recommendation).status_code == 409
    for role in ("investigation", "policy"):
        payload = Agents._mock(role, case)
        assert client.post(f"{path}/{role}", json=payload).status_code == 200
    assert client.post(f"{path}/recommendation", json=recommendation).status_code == 200
    assert client.post(f"/internal/cases/{case_id}/request-approval").status_code == 200
    assert client.post(f"/internal/cases/{case_id}/complete").status_code == 409


def test_agent_failure_is_visible_and_cannot_finalize(client):
    service = client.app.state.service
    case_id = service.create("unauthorized")["id"]

    def fail(*args):
        raise ValueError("Simulated malformed model output")

    service.agents.run = fail
    service.run_local(case_id)
    assert service.get(case_id)["status"] == "failed"
    assert service.get(case_id)["events"][-1]["name"] == "workflow_failed"
    assert client.post(f"/internal/cases/{case_id}/complete").status_code == 409


def test_role_keys_are_separate_and_required(tmp_path):
    settings = Settings(
        database=str(tmp_path / "auth.db"),
        operator_key="operator",
        approver_key="reviewer",
        workflow_key="workflow",
    )
    with TestClient(create_app(settings)) as client:
        assert client.get("/api/scenarios").status_code == 401
        assert client.get("/api/scenarios", headers={"X-API-Key": "reviewer"}).status_code == 401
        case_id = client.post(
            "/api/cases", json={"scenario": "duplicate"}, headers={"X-API-Key": "operator"}
        ).json()["case_id"]
        path = f"/api/cases/{case_id}/approval"
        assert (
            client.post(path, json=decision(), headers={"X-API-Key": "operator"}).status_code == 401
        )
        assert (
            client.post(
                f"/internal/cases/{case_id}/complete", headers={"X-API-Key": "reviewer"}
            ).status_code
            == 401
        )
        assert (
            client.post(path, json=decision(), headers={"X-API-Key": "reviewer"}).status_code == 200
        )


@pytest.mark.parametrize(
    "payload",
    [
        {"scenario": "real-member"},
        {"scenario": "unauthorized", "card_number": "NEVER-ACCEPT-PII"},
    ],
)
def test_only_curated_synthetic_inputs_are_accepted(client, payload):
    assert client.post("/api/cases", json=payload).status_code == 422


def test_case_id_cannot_be_used_as_path_traversal(client):
    assert client.get("/api/cases/not-a-uuid").status_code == 422


def test_sqlite_state_survives_service_restart(tmp_path):
    settings = Settings(database=str(tmp_path / "persistent.db"))
    service = WorkflowService(settings, SqliteStore(settings.database), Agents(settings))
    case_id = service.create("complex")["id"]
    service.run_local(case_id)
    restarted = WorkflowService(settings, SqliteStore(settings.database), Agents(settings))
    assert restarted.get(case_id)["status"] == "awaiting_approval"
    restarted.approve(case_id, Approval(**decision()))
    assert restarted.complete(case_id)["status"] == "completed"


def test_native_workflow_agents_have_no_approval_tools_and_join_before_review():
    workflow = build("native")
    assert workflow["kind"] == "Stateful"
    actions = workflow["definition"]["actions"]
    steps = actions["Process_case"]["actions"]
    for name in ("Investigate", "Check_policy", "Synthesize_recommendation"):
        agent = actions[name]
        assert agent["type"] == "Agent"
        assert agent["inputs"]["parameters"]["agentModelType"] == "FoundryAgentServiceV2"
        assert set(agent["tools"]) == {"Get_case_context", "Record_finding"}
        serialized = json.dumps(agent["tools"])
        assert "/approval" not in serialized and "/complete" not in serialized
    assert actions["Investigate"]["runAfter"] == actions["Check_policy"]["runAfter"] == {"Accepted": ["Succeeded"]}
    assert set(actions["Synthesize_recommendation"]["runAfter"]) == {"Investigate", "Check_policy"}
    assert actions["Process_case"]["runAfter"] == {"Synthesize_recommendation": ["Succeeded"]}
    assert steps["Request_human_approval"]["runAfter"] == {}
    assert steps["Finalize_if_approved"]["runAfter"] == {"Wait_for_decision": ["Succeeded"]}
    # A successful scope must skip failure termination, not report a false failed run.
    assert "Skipped" not in actions["Terminate_failed_run"]["runAfter"]["Record_failure"]


def test_all_native_tool_action_names_are_globally_unique():
    actions = build("native")["definition"]["actions"]
    names = []
    for action in actions.values():
        for tool in action.get("tools", {}).values():
            names.extend(tool["actions"])
    assert len(names) == len(set(names)) == 6


def test_native_tool_arguments_are_flat_supported_types():
    actions = build("native")["definition"]["actions"]
    for action in actions.values():
        if action.get("type") != "Agent":
            continue
        tool = action["tools"]["Record_finding"]
        fields = tool["agentParameterSchema"]["properties"]
        assert set(fields) >= {"summary", "evidence_ids"}
        assert all(value["type"] in {"string", "array", "integer", "number", "boolean"} for value in fields.values())
        body = next(iter(tool["actions"].values()))["inputs"]["body"]
        assert set(body) == set(fields)


def test_built_zip_is_standard_deployable_and_does_not_contain_secrets(tmp_path):
    path = tmp_path / "workflow.zip"
    package(path, "native")
    with ZipFile(path) as archive:
        assert set(archive.namelist()) == {
            "host.json",
            "connections.json",
            "dispute-review/workflow.json",
        }
        connection = json.loads(archive.read("connections.json"))["agentConnections"]["foundry"]
        assert connection["authentication"] == {"type": "ManagedServiceIdentity"}
        assert "appsetting" in connection["endpoint"]
        workflow = json.loads(archive.read("dispute-review/workflow.json"))
        assert "parameters('workflowKey')" not in json.dumps(workflow)


def test_settings_prevent_unsafe_cloud_defaults():
    with pytest.raises(ValueError, match="distinct keys"):
        Settings(environment="azure")
    with pytest.raises(ValueError, match="between 1 and 30"):
        Settings(approval_minutes=31)


def test_status_read_does_not_modify_an_accepted_decision(client):
    service = client.app.state.service
    case_id = new_case(client)
    service.approve(case_id, Approval(**decision()))
    before = copy.deepcopy(service.get(case_id))
    service.store.mutate(
        case_id,
        lambda case: case.update(approval_deadline=(now() - timedelta(seconds=5)).isoformat()),
    )
    after = service.get(case_id)
    assert after["status"] == "approved"
    assert after["approval"] == before["approval"]
    assert service.complete(case_id)["status"] == "completed"


def test_standard_trigger_dispatch_keeps_callback_out_of_case_data(client, monkeypatch):
    service = client.app.state.service
    case_id = service.create("unauthorized")["id"]
    calls = []

    class Credential:
        def get_token(self, scope):
            assert scope == "https://management.azure.com/.default"
            return type("Token", (), {"token": "test-token"})()

    class HttpClient:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def post(self, url, **kwargs):
            calls.append((url, kwargs))
            payload = (
                {"value": "https://example.invalid/invoke?sig=SECRET"} if len(calls) == 1 else {}
            )
            return httpx.Response(200, json=payload, request=httpx.Request("POST", url))

    service.settings = Settings(
        workflow_resource_id="/subscriptions/demo/providers/Microsoft.Web/sites/test"
    )
    service.credential = Credential()
    monkeypatch.setattr("app.service.httpx.Client", HttpClient)
    service.dispatch(case_id)
    assert "/hostruntime/runtime/webhooks/workflow/api/management/" in calls[0][0]
    assert calls[1][1]["json"] == {"case_id": case_id}
    assert "SECRET" not in json.dumps(service.get(case_id))


def test_dispatch_authentication_failure_is_explicit_and_persisted(client):
    from azure.core.exceptions import ClientAuthenticationError

    service = client.app.state.service
    case_id = service.create("complex")["id"]

    class Credential:
        def get_token(self, scope):
            raise ClientAuthenticationError("No demo managed identity")

    service.credential = Credential()
    with pytest.raises(RuntimeError, match="case marked failed"):
        service.dispatch(case_id)
    assert service.get(case_id)["status"] == "failed"
