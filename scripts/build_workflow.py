"""Build a Standard Logic Apps deployment ZIP from the durable flow and native Agent template."""

import argparse
import copy
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from app.models import Finding, Recommendation

ROOT = Path(__file__).resolve().parents[1]
ROLES = {
    "Investigate": "investigation",
    "Check_policy": "policy",
    "Synthesize_recommendation": "recommendation",
}


def native_action(role, run_after):
    schema = (Recommendation if role == "recommendation" else Finding).model_json_schema()
    base = "@{appsetting('AGENT_BASE_URL')}/internal/cases/@{triggerBody()['case_id']}"
    secure = {"secureData": {"properties": ["inputs", "outputs"]}}
    return {
        "type": "Agent",
        "inputs": {
            "parameters": {
                "agentModelType": "FoundryAgentServiceV2",
                "foundryAgentName": f"@appsetting('FOUNDRY_{role.upper()}_NAME')",
                "foundryVersionName": f"@appsetting('FOUNDRY_{role.upper()}_VERSION')",
                "messages": [
                    {
                        "role": "user",
                        "content": f"Perform the {role} task for this synthetic case. "
                        "Use Get_case_context, then Record_finding. Never approve or finalize a case.",
                    }
                ],
            },
            "modelConfigurations": {"model1": {"referenceName": "foundry"}},
        },
        "tools": {
            "Get_case_context": {
                "description": "Retrieve the fixed case evidence, sample policy and prior findings.",
                "actions": {
                    f"Read_context_{role}": {
                        "type": "Http",
                        "inputs": {
                            "method": "GET",
                            "uri": base + "/context",
                            "headers": {"X-API-Key": "@appsetting('WORKFLOW_KEY')"},
                        },
                        "runtimeConfiguration": secure,
                    },
                },
            },
            "Record_finding": {
                "description": f"Validate and persist the structured {role} finding with citations.",
                "agentParameterSchema": {
                    "type": "object",
                    "properties": schema["properties"],
                    "required": schema["required"],
                },
                "actions": {
                    f"Validate_and_save_{role}": {
                        "type": "Http",
                        "inputs": {
                            "method": "POST",
                            "uri": base + f"/findings/{role}",
                            "headers": {"X-API-Key": "@appsetting('WORKFLOW_KEY')"},
                            "body": {key: f"@agentParameters('{key}')" for key in schema["properties"]},
                        },
                        "runtimeConfiguration": secure,
                    },
                },
            },
        },
        "runAfter": run_after,
        "limit": {"count": 8},
        "operationOptions": "FailWhenLimitsReached",
        "runtimeConfiguration": secure,
    }


def build(mode="native"):
    definition = json.loads((ROOT / "infra" / "workflow.json").read_text())
    definition.pop("parameters")

    def replace(value):
        if isinstance(value, dict):
            return {key: replace(item) for key, item in value.items()}
        if isinstance(value, list):
            return [replace(item) for item in value]
        if isinstance(value, str):
            return value.replace(
                "parameters('agentBaseUrl')", "appsetting('AGENT_BASE_URL')"
            ).replace("parameters('workflowKey')", "appsetting('WORKFLOW_KEY')")
        return value

    definition = replace(definition)
    if mode == "native":
        root = definition["actions"]
        scope = root["Process_case"]
        actions = scope["actions"]
        for action, role in ROLES.items():
            original = actions.pop(action)
            run_after = original["runAfter"] or {"Accepted": ["Succeeded"]}
            root[action] = native_action(role, copy.deepcopy(run_after))
        scope["runAfter"] = {"Synthesize_recommendation": ["Succeeded"]}
        actions["Request_human_approval"]["runAfter"] = {}
    return {"definition": definition, "kind": "Stateful"}


def package(output, mode):
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    workflow = build(mode)
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        archive.writestr("dispute-review/workflow.json", json.dumps(workflow, indent=2))
        archive.write(ROOT / "logicapps" / "host.json", "host.json")
        connections = (
            json.loads((ROOT / "logicapps" / "connections.json").read_text())
            if mode == "native"
            else {}
        )
        archive.writestr("connections.json", json.dumps(connections, indent=2))
    return workflow


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["native", "mock"], default="native")
    parser.add_argument("--output", default=".deploy/logicapps.zip")
    args = parser.parse_args()
    package(args.output, args.mode)
    print(f"Built {args.output} ({args.mode}, Standard/stateful)")
