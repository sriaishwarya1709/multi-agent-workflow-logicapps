import json
from pathlib import Path

from app.fixtures import POLICY
from app.models import Finding, Recommendation

PROMPTS = Path(__file__).parent / "prompts"


class Agents:
    def __init__(self, settings, credential=None):
        self.mode = settings.agent_mode
        self.deployment = settings.model_deployment
        self.client = None
        if self.mode == "foundry":
            from azure.identity import get_bearer_token_provider
            from openai import AzureOpenAI

            self.client = AzureOpenAI(
                azure_endpoint=settings.model_endpoint,
                api_version="2024-10-21",
                azure_ad_token_provider=get_bearer_token_provider(
                    credential, "https://cognitiveservices.azure.com/.default"
                ),
                timeout=60,
                max_retries=2,
            )

    def run(self, role: str, case: dict) -> dict:
        output_type = Recommendation if role == "recommendation" else Finding
        if self.mode == "mock":
            result = output_type.model_validate(self._mock(role, case))
        else:
            context = {"request": case["request"], "policy": POLICY}
            if role == "recommendation":
                context["findings"] = case["stages"]
            completion = self.client.beta.chat.completions.parse(
                model=self.deployment,
                messages=[
                    {"role": "system", "content": (PROMPTS / f"{role}.txt").read_text()},
                    {"role": "user", "content": json.dumps(context)},
                ],
                response_format=output_type,
                temperature=0,
            )
            result = completion.choices[0].message.parsed
            if result is None:
                raise ValueError("Model refused or did not return a structured result")
        return validate_finding(role, result.model_dump(), case)

    @staticmethod
    def _mock(role, case):
        scenario = case["scenario"]
        ids = [item["id"] for item in case["request"]["evidence"]]
        if role == "recommendation":
            dispositions = {
                "unauthorized": "investigate",
                "duplicate": "request_information",
                "complex": "escalate",
            }
            return {
                "summary": {
                    "unauthorized": "Location anomaly and member report merit human-led investigation.",
                    "duplicate": "Possible duplicate; obtain the receipt and merchant evidence.",
                    "complex": "Conflicting authorization facts require a dispute specialist.",
                }[scenario],
                "disposition": dispositions[scenario],
                "evidence_ids": ids + [POLICY["id"]],
                "member_message": (
                    "We have prepared a request for review by a dispute specialist. "
                    "No reimbursement or account change has been made."
                ),
            }
        return {
            "summary": (
                "Synthetic evidence reviewed; unresolved facts require a human decision."
                if role == "investigation"
                else "Sample policy requires approval and prohibits automatic financial action."
            ),
            "evidence_ids": ids if role == "investigation" else [POLICY["id"]],
            "signals": {
                "unauthorized": ["location anomaly", "member reports card possession"],
                "duplicate": ["matching amounts", "receipt needed"],
                "complex": ["conflicting evidence", "specialist review needed"],
            }[scenario]
            if role == "investigation"
            else ["human approval mandatory", "no money movement"],
            "confidence": "low" if scenario == "complex" else "medium",
        }


def validate_finding(role, payload, case):
    output_type = Recommendation if role == "recommendation" else Finding
    result = output_type.model_validate(payload)
    allowed = {item["id"] for item in case["request"]["evidence"]} | {POLICY["id"]}
    result.evidence_ids = [
        POLICY["id"] if evidence_id == "DEMO-POLICY-001" else evidence_id
        for evidence_id in result.evidence_ids
    ]
    if not set(result.evidence_ids).issubset(allowed):
        raise ValueError("Agent returned an unknown evidence citation")
    return result.model_dump()
