"""Deterministic Answer Brief: the primary user-visible truth for an Ask response.

The brief is composed only from deterministic authority already present in the
response (analysis, facts, citations, coverage). It references that authority by
identity instead of duplicating it, stays bounded, and is identical whether or
not the optional language model runs.
"""

import uuid
from enum import StrEnum

from pydantic import BaseModel, Field


class AskBriefShape(StrEnum):
    DOCUMENT_EVIDENCE = "DOCUMENT_EVIDENCE"
    STRUCTURED_TABLE = "STRUCTURED_TABLE"
    PAIRWISE_COMPARISON = "PAIRWISE_COMPARISON"
    MULTI_EDITION_EVOLUTION = "MULTI_EDITION_EVOLUTION"
    NUMERIC_SERIES = "NUMERIC_SERIES"
    PATTERN_ANALYSIS = "PATTERN_ANALYSIS"
    CHANGE_RANKING = "CHANGE_RANKING"
    CLARIFICATION = "CLARIFICATION"
    UNSUPPORTED = "UNSUPPORTED"


class AskSalienceLabel(StrEnum):
    """Presentation metadata derived only from existing deterministic authority."""

    LARGEST_INCREASE = "LARGEST_INCREASE"
    LARGEST_DECREASE = "LARGEST_DECREASE"
    LARGEST_ABSOLUTE_CHANGE = "LARGEST_ABSOLUTE_CHANGE"
    REVERSAL = "REVERSAL"
    PERSISTENT_INCREASE = "PERSISTENT_INCREASE"
    PERSISTENT_DECREASE = "PERSISTENT_DECREASE"
    ADDED = "ADDED"
    REMOVED = "REMOVED"
    NOTABLE_CHANGE = "NOTABLE_CHANGE"
    EVIDENCE_GAP = "EVIDENCE_GAP"


class AskBriefBlockKind(StrEnum):
    KEY_CHANGES = "KEY_CHANGES"
    INCREASES_DECREASES = "INCREASES_DECREASES"
    ADDED_REMOVED_MODIFIED = "ADDED_REMOVED_MODIFIED"
    SOURCE_TARGET_EVIDENCE = "SOURCE_TARGET_EVIDENCE"
    EDITION_TIMELINE = "EDITION_TIMELINE"
    TRANSITIONS = "TRANSITIONS"
    STRUCTURAL_EVOLUTION = "STRUCTURAL_EVOLUTION"
    EDITION_VALUES = "EDITION_VALUES"
    SERIES_CONTEXT = "SERIES_CONTEXT"
    PATTERN_MATCHES = "PATTERN_MATCHES"
    RANKED_CHANGES = "RANKED_CHANGES"
    EXCERPTS = "EXCERPTS"
    TABLE_ROWS = "TABLE_ROWS"
    DOCUMENT_CONTEXT = "DOCUMENT_CONTEXT"


class AskBriefReference(BaseModel):
    """Pointer into the response's existing analysis, facts, or citations."""

    analysis_kind: str | None = None
    table_item_id: uuid.UUID | None = None
    fact_ids: list[str] = Field(default_factory=list, max_length=25)
    series_ids: list[str] = Field(default_factory=list, max_length=25)
    match_ranks: list[int] = Field(default_factory=list, max_length=25)
    lineage_ids: list[str] = Field(default_factory=list, max_length=25)


class AskBriefFinding(BaseModel):
    finding_id: str
    statement: str = Field(min_length=1, max_length=400)
    salience: list[AskSalienceLabel] = Field(default_factory=list, max_length=3)
    citation_ids: list[str] = Field(default_factory=list, max_length=10)
    fact_ids: list[str] = Field(default_factory=list, max_length=10)


class AskBriefBlockItem(BaseModel):
    label: str = Field(min_length=1, max_length=200)
    detail: str | None = Field(default=None, max_length=600)
    value_display: str | None = Field(default=None, max_length=80)
    years: list[int] = Field(default_factory=list, max_length=20)
    salience: list[AskSalienceLabel] = Field(default_factory=list, max_length=3)
    citation_ids: list[str] = Field(default_factory=list, max_length=10)
    fact_ids: list[str] = Field(default_factory=list, max_length=10)


class AskBriefBlock(BaseModel):
    kind: AskBriefBlockKind
    title: str = Field(min_length=1, max_length=80)
    items: list[AskBriefBlockItem] = Field(default_factory=list, max_length=8)
    note: str | None = Field(default=None, max_length=200)
    reference: AskBriefReference | None = None


class AskBriefCoverage(BaseModel):
    editions_in_scope: list[int] = Field(default_factory=list, max_length=20)
    editions_represented: list[int] = Field(default_factory=list, max_length=20)
    missing_editions: list[int] = Field(default_factory=list, max_length=20)
    complete: bool | None = None
    bounded: bool = False
    counts: dict[str, int] = Field(default_factory=dict)
    summary: str = Field(min_length=1, max_length=300)


class AskAnswerBrief(BaseModel):
    brief_version: int = 1
    shape: AskBriefShape
    headline: str = Field(min_length=1, max_length=120)
    direct_answer: str = Field(min_length=1, max_length=1200)
    key_findings: list[AskBriefFinding] = Field(default_factory=list, max_length=6)
    blocks: list[AskBriefBlock] = Field(default_factory=list, max_length=6)
    analysis_kind: str | None = None
    evidence_ids: list[str] = Field(default_factory=list, max_length=30)
    coverage: AskBriefCoverage
    limitations: list[str] = Field(default_factory=list, max_length=12)

    def text_pool(self) -> list[str]:
        """Every human-readable string the brief carries, for validation allow-lists."""

        pool = [self.headline, self.direct_answer, self.coverage.summary, *self.limitations]
        pool.extend(finding.statement for finding in self.key_findings)
        for block in self.blocks:
            pool.append(block.title)
            if block.note:
                pool.append(block.note)
            for item in block.items:
                pool.append(item.label)
                if item.detail:
                    pool.append(item.detail)
                if item.value_display:
                    pool.append(item.value_display)
        return pool
