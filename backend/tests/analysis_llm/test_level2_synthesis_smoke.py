import os
import uuid

import pytest

from corpusdelta.core.config import get_settings
from corpusdelta.schemas.interpretation import (
    AnalysisPacket,
    InterpretationClaim,
    Level1PacketInterpretation,
    Level2GroundedTheme,
    NumericFact,
    PacketBuildCoverage,
    PacketEvidence,
    PacketFinding,
    PacketLocalCoverage,
)
from corpusdelta.services.analysis_llm import OllamaAnalysisClient
from corpusdelta.services.level2_synthesis import Level2ComparisonSynthesizer
from corpusdelta.services.synthesis_inputs import (
    Level1SynthesisSource,
    Level2SynthesisInputBuilder,
)

pytestmark = pytest.mark.analysis_llm


def _uuid(name: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"corpusdelta-real-level2:{name}")


def _source() -> Level1SynthesisSource:
    section_item_id = _uuid("section-item")
    numeric_item_id = _uuid("numeric-item")
    source_evidence_id = _uuid("source-evidence")
    target_evidence_id = _uuid("target-evidence")
    numeric_fact_id = "numeric:obj-121-success-rate"
    packet = AnalysisPacket(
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
                comparison_item_id=numeric_item_id,
                parent_comparison_item_id=section_item_id,
                item_key=numeric_fact_id,
                item_type="NUMERIC",
                change_type="MODIFIED",
                alignment_method="ROW_COLUMN_KEY",
                alignment_score=1.0,
                ordinal=2,
                result={},
                evidence_ids=[source_evidence_id, target_evidence_id],
            ),
        ],
        evidence=[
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
                snapshot={"raw_value": "73%"},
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
                snapshot={"raw_value": "81%"},
            ),
        ],
        numeric_facts=[
            NumericFact(
                numeric_fact_id=numeric_fact_id,
                comparison_item_id=numeric_item_id,
                parent_table_item_id=section_item_id,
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
        included_comparison_item_ids=[section_item_id, numeric_item_id],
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
    interpretation = Level1PacketInterpretation(
        schema_version=get_settings().analysis_schema_version,
        packet_key=packet.packet_key,
        headline="Reported OBJ-121 success increased",
        assessment="IMPROVEMENT",
        materiality="MEDIUM",
        claims=[
            InterpretationClaim(
                statement=(
                    "OBJ-121 success increased from 73% to 81%, a gain of 8 percentage points."
                ),
                comparison_item_ids=[numeric_item_id],
                evidence_ids=[source_evidence_id, target_evidence_id],
                numeric_fact_ids=[numeric_fact_id],
                confidence="HIGH",
                caveat=None,
            )
        ],
        contradictions=[],
        uncertainties=[],
        limitations=[],
    )
    return Level1SynthesisSource(packet=packet, interpretation=interpretation)


@pytest.mark.skipif(
    os.getenv("RUN_ANALYSIS_LLM_TESTS") != "1",
    reason="Set RUN_ANALYSIS_LLM_TESTS=1 to run the real Ollama Level 2 smoke test",
)
def test_real_gpt_oss_level2_comparison_synthesis() -> None:
    settings = get_settings()
    source = _source()
    context = Level2SynthesisInputBuilder(settings).build(
        [source],
        source_year=2025,
        target_year=2026,
        deterministic_summary={
            "comparison_type": "TEMPORAL",
            "changed_sections": 1,
            "numeric_changes": 1,
        },
        packet_build_coverage=PacketBuildCoverage(
            total_items=2,
            eligible_items=2,
            selected_items=2,
            skipped_unchanged_items=0,
            skipped_page_only_sections=0,
            omitted_packet_count=0,
            omitted_item_ids=[],
        ),
    )

    with OllamaAnalysisClient(settings) as client:
        resolved = client.resolve_model()
        result = Level2ComparisonSynthesizer(settings, client).synthesize(
            context,
            model=resolved,
        )

    assert result.output.schema_version == settings.analysis_schema_version
    assert result.output.coverage == context.synthesis_input.coverage
    assert result.call_count <= settings.analysis_repair_attempts + 1
    assert result.output.claims == []
    assert result.output.contradictions == []
    catalog_ids = {item.observation_id for item in context.synthesis_input.observation_catalog}
    assert result.output.major_themes
    for theme in result.output.major_themes:
        assert isinstance(theme, Level2GroundedTheme)
        assert theme.observation_ids
        assert set(theme.observation_ids) <= catalog_ids
