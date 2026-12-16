from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateCase(StrictModel):
    scenario: Literal["unauthorized", "duplicate", "complex"]


class Approval(StrictModel):
    decision: Literal["approved", "rejected"]
    reviewer: str = Field(min_length=2, max_length=80, pattern=r"^[a-zA-Z0-9 ._-]+$")
    comment: str = Field(min_length=5, max_length=500)


class Finding(StrictModel):
    summary: str = Field(min_length=10, max_length=1500)
    evidence_ids: list[str] = Field(min_length=1, max_length=12)
    signals: list[str] = Field(min_length=1, max_length=8)
    confidence: Literal["low", "medium", "high"]


class Recommendation(StrictModel):
    summary: str = Field(min_length=10, max_length=1500)
    disposition: Literal["investigate", "request_information", "escalate"]
    evidence_ids: list[str] = Field(min_length=1, max_length=12)
    member_message: str = Field(min_length=10, max_length=1500)
