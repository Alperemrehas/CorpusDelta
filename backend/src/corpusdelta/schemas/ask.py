import uuid
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, model_validator


class AskScopeMode(StrEnum):
    FAMILY = "FAMILY"
    DOCUMENTS = "DOCUMENTS"
    ALL_DOCUMENTS = "ALL_DOCUMENTS"


class AskAnswerType(StrEnum):
    DOCUMENT_EVIDENCE = "DOCUMENT_EVIDENCE"
    PAIRWISE_CHANGE = "PAIRWISE_CHANGE"
    TEMPORAL_EVOLUTION = "TEMPORAL_EVOLUTION"
    NUMERIC_TEMPORAL = "NUMERIC_TEMPORAL"


class AskStatus(StrEnum):
    ANSWERED = "ANSWERED"
    EVIDENCE_ONLY = "EVIDENCE_ONLY"
    INSUFFICIENT_AUTHORITY = "INSUFFICIENT_AUTHORITY"


class AskValidationState(StrEnum):
    VALIDATED = "VALIDATED"
    MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"
    VALIDATION_FAILED = "VALIDATION_FAILED"


class AskScope(BaseModel):
    mode: AskScopeMode = AskScopeMode.FAMILY
    family_key: str | None = None
    document_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    years: list[int] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def validate_mode(self) -> "AskScope":
        self.years = sorted(set(self.years))
        if any(year < 1000 or year > 9999 for year in self.years):
            raise ValueError("scope years must be four-digit years")
        if self.mode == AskScopeMode.FAMILY and not (self.family_key or "").strip():
            raise ValueError("family_key is required for FAMILY scope")
        if self.mode == AskScopeMode.DOCUMENTS and not self.document_ids:
            raise ValueError("document_ids are required for DOCUMENTS scope")
        return self


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=20_000)
    scope: AskScope


class AskResolvedScope(BaseModel):
    mode: AskScopeMode
    family_key: str | None
    document_ids: list[uuid.UUID]
    years: list[int]


class AskCitation(BaseModel):
    citation_id: str
    authority_type: str
    document_id: uuid.UUID | None = None
    document_title: str | None = None
    year: int | None = None
    page_numbers: list[int] = Field(default_factory=list)
    excerpt: str
    section_title: str | None = None
    table_id: uuid.UUID | None = None
    comparison_id: uuid.UUID | None = None
    comparison_item_id: uuid.UUID | None = None
    evidence_id: uuid.UUID | None = None
    lineage_id: str | None = None
    numeric_series_id: str | None = None
    structured_data: dict[str, Any] | None = None


class AskDeterministicFact(BaseModel):
    fact_id: str
    fact_type: str
    statement: str
    value: str | None = None
    unit: str | None = None
    citation_ids: list[str] = Field(default_factory=list)


class AskModelOutput(BaseModel):
    answer: str = Field(min_length=1, max_length=12_000)
    citation_ids: list[str] = Field(min_length=1, max_length=30)
    limitations: list[str] = Field(default_factory=list, max_length=10)


class AskValidation(BaseModel):
    state: AskValidationState
    technical_issues: list[str] = Field(default_factory=list)


class AskResponse(BaseModel):
    status: AskStatus
    answer_type: AskAnswerType
    answer: str | None
    scope: AskResolvedScope
    citations: list[AskCitation]
    deterministic_facts: list[AskDeterministicFact]
    supporting_evidence: list[AskCitation]
    limitations: list[str]
    validation: AskValidation
