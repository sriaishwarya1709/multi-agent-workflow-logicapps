"""Create immutable Foundry prompt-agent versions; no project or model provisioning."""

import argparse
import json
from pathlib import Path

from azure.ai.projects import AIProjectClient
from azure.ai.projects.models import PromptAgentDefinition
from azure.identity import DefaultAzureCredential

from app.models import Finding, Recommendation

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--model", default="gpt-4.1-mini")
    parser.add_argument("--prefix", default="memberflow")
    parser.add_argument("--output", default=".deploy/agents.json")
    args = parser.parse_args()
    agents = {}
    with (
        DefaultAzureCredential() as credential,
        AIProjectClient(endpoint=args.endpoint, credential=credential) as client,
    ):
        for role in ("investigation", "policy", "recommendation"):
            schema = (Recommendation if role == "recommendation" else Finding).model_json_schema()
            instructions = (ROOT / "app" / "prompts" / f"{role}.txt").read_text()
            instructions += (
                "\nWhen called from Logic Apps, first use Get_case_context to retrieve evidence, "
                "policy and prior findings. Then use Record_finding exactly once with the complete "
                "structured finding as individual tool arguments. Do not wrap it in a finding object. "
                "Do not finish without successfully recording your finding. "
                "These are your only permitted actions. You cannot approve or finalize a case."
                "\nThe finding must match this JSON schema:\n" + json.dumps(schema)
            )
            agent = client.agents.create_version(
                agent_name=f"{args.prefix}-{role}",
                definition=PromptAgentDefinition(model=args.model, instructions=instructions),
            )
            agents[role] = {"name": agent.name, "version": agent.version}
            print(f"Created {agent.name} version {agent.version}")
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(agents, indent=2))


if __name__ == "__main__":
    main()
