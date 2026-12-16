import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    environment: str = "local"
    agent_mode: str = "mock"
    orchestrator: str = "local"
    database: str = ".data/cases.db"
    storage_url: str = ""
    model_endpoint: str = ""
    model_deployment: str = "gpt-4.1-mini"
    workflow_resource_id: str = ""
    operator_key: str = ""
    approver_key: str = ""
    workflow_key: str = ""
    approval_minutes: int = 30

    def __post_init__(self):
        if self.environment not in {"local", "azure"}:
            raise ValueError("APP_ENV must be local or azure")
        if self.agent_mode not in {"mock", "foundry", "foundry-native"}:
            raise ValueError("AGENT_MODE must be mock, foundry or foundry-native")
        if self.orchestrator not in {"local", "logicapps"}:
            raise ValueError("ORCHESTRATOR must be local or logicapps")
        if not 1 <= self.approval_minutes <= 30:
            raise ValueError("APPROVAL_MINUTES must be between 1 and 30")
        if self.agent_mode == "foundry" and not self.model_endpoint:
            raise ValueError("FOUNDRY_ENDPOINT is required for foundry mode")
        if self.orchestrator == "logicapps" and not self.workflow_resource_id:
            raise ValueError("WORKFLOW_RESOURCE_ID is required for logicapps mode")
        if self.environment == "azure":
            keys = [self.operator_key, self.approver_key, self.workflow_key]
            if any(len(key) < 32 for key in keys) or len(set(keys)) != 3:
                raise ValueError("Azure requires three distinct keys of at least 32 characters")
            if not self.storage_url or self.orchestrator != "logicapps":
                raise ValueError("Azure requires Blob storage and Logic Apps orchestration")

    @classmethod
    def from_env(cls):
        return cls(
            environment=os.getenv("APP_ENV", "local"),
            agent_mode=os.getenv("AGENT_MODE", "mock"),
            orchestrator=os.getenv("ORCHESTRATOR", "local"),
            database=os.getenv("DATABASE_PATH", ".data/cases.db"),
            storage_url=os.getenv("STORAGE_ACCOUNT_URL", ""),
            model_endpoint=os.getenv("FOUNDRY_ENDPOINT", ""),
            model_deployment=os.getenv("MODEL_DEPLOYMENT", "gpt-4.1-mini"),
            workflow_resource_id=os.getenv("WORKFLOW_RESOURCE_ID", ""),
            operator_key=os.getenv("OPERATOR_KEY", ""),
            approver_key=os.getenv("APPROVER_KEY", ""),
            workflow_key=os.getenv("WORKFLOW_KEY", ""),
            approval_minutes=int(os.getenv("APPROVAL_MINUTES", "30")),
        )
