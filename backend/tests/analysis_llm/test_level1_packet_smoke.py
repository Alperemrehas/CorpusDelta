import os
import uuid

import pytest

from corpusdelta.core.config import get_settings
from corpusdelta.schemas.interpretation import (
    AnalysisPacket,
    NumericFact,
    PacketEvidence,
    PacketFinding,
    PacketLocalCoverage,
)
from corpusdelta.services.analysis_llm import OllamaAnalysisClient
from corpusdelta.services.level1_interpretation import Level1PacketInterpreter

pytestmark = pytest.mark.analysis_llm


def _uuid(name: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"corpusdelta-real-level1:{name}")


def _packet() -> AnalysisPacket:
    section_item_id = _uuid("section-item")
    table_item_id = _uuid("table-item")
    numeric_item_id = _uuid("numeric-item")
    source_evidence_id = _uuid("source-evidence")
    target_evidence_id = _uuid("target-evidence")
    evidence = [
        PacketEvidence(
            id=source_evidence_id,
            comparison_item_id=numeric_item_id,
            side="SOURCE",
            document_id=_uuid("source-document"),
            section_id=_uuid("source-section"),
            table_id=_uuid("source-table"),
            chunk_id=None,
            page_numbers=[211],
            doc_item_refs=["#/tables/0"],
            locator={"row_key": "OBJ-121", "column": "Success rate"},
            snapshot={"raw_value": "73%", "row_key": "OBJ-121"},
        ),
        PacketEvidence(
            id=target_evidence_id,
            comparison_item_id=numeric_item_id,
            side="TARGET",
            document_id=_uuid("target-document"),
            section_id=_uuid("target-section"),
            table_id=_uuid("target-table"),
            chunk_id=None,
            page_numbers=[237],
            doc_item_refs=["#/tables/0"],
            locator={"row_key": "OBJ-121", "column": "Success rate"},
            snapshot={"raw_value": "81%", "row_key": "OBJ-121"},
        ),
    ]
    numeric_fact_id = "numeric:obj-121-success-rate"
    return AnalysisPacket(
        packet_key=f"section:{section_item_id}:core",
        packet_type="SECTION",
        primary_comparison_item_id=section_item_id,
        sequence=1,
        priority=1,
        selection_reason="MODIFIED",
        findings=[
            PacketFinding(
                comparison_item_id=section_item_id,
                parent_comparison_item_id=None,
                item_key="section:results",
                item_type="SECTION",
                change_type="MODIFIED",
                alignment_method="STRUCTURAL_PATH",
                alignment_score=1.0,
                ordinal=1,
                result={"prose_changed": True},
                evidence_ids=[],
            ),
            PacketFinding(
                comparison_item_id=table_item_id,
                parent_comparison_item_id=section_item_id,
                item_key="table:objective-results",
                item_type="TABLE",
                change_type="MODIFIED",
                alignment_method="EXACT_HEADERS",
                alignment_score=1.0,
                ordinal=2,
                result={"numeric_changes": 1},
                evidence_ids=[],
            ),
            PacketFinding(
                comparison_item_id=numeric_item_id,
                parent_comparison_item_id=table_item_id,
                item_key=numeric_fact_id,
                item_type="NUMERIC",
                change_type="MODIFIED",
                alignment_method="ROW_COLUMN_KEY",
                alignment_score=1.0,
                ordinal=3,
                result={},
                evidence_ids=[source_evidence_id, target_evidence_id],
            ),
        ],
        evidence=evidence,
        numeric_facts=[
            NumericFact(
                numeric_fact_id=numeric_fact_id,
                comparison_item_id=numeric_item_id,
                parent_table_item_id=table_item_id,
                row_key="OBJ-121",
                column="Success rate",
                source_raw="73%",
                target_raw="81%",
                source_value="73",
                target_value="81",
                absolute_delta="8",
                relative_percentage_change="10.96",
                percentage_point_delta="8",
                evidence_ids=[source_evidence_id, target_evidence_id],
            )
        ],
        included_comparison_item_ids=[section_item_id, table_item_id, numeric_item_id],
        allowed_evidence_ids=[source_evidence_id, target_evidence_id],
        numeric_fact_ids=[numeric_fact_id],
        coverage=PacketLocalCoverage(
            numeric_total=1,
            numeric_included=1,
            numeric_omitted=0,
            evidence_count=2,
            character_count=500,
            truncated=False,
        ),
        packet_input_fingerprint="c" * 64,
    )


@pytest.mark.skipif(
    os.getenv("RUN_ANALYSIS_LLM_TESTS") != "1",
    reason="Set RUN_ANALYSIS_LLM_TESTS=1 to run the real Ollama Level 1 smoke test",
)
def test_real_gpt_oss_level1_packet_interpretation() -> None:
    settings = get_settings()
    packet = _packet()
    with OllamaAnalysisClient(settings) as client:
        resolved = client.resolve_model()
        result = Level1PacketInterpreter(settings, client).interpret(
            packet,
            model=resolved,
            source_year=2025,
            target_year=2026,
        )

    assert result.output.packet_key == packet.packet_key
    assert result.output.schema_version == settings.analysis_schema_version
    assert result.output.claims
    assert result.call_count <= settings.analysis_repair_attempts + 1
    allowed_evidence = set(packet.allowed_evidence_ids)
    for claim in result.output.claims:
        assert set(claim.evidence_ids) <= allowed_evidence
