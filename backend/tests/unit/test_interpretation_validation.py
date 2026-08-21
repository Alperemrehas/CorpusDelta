import uuid

import pytest

from corpusdelta.core.config import Settings
from corpusdelta.schemas.interpretation import (
    AnalysisPacket,
    InterpretationClaim,
    InterpretationContradiction,
    Level1PacketInterpretation,
    NumericFact,
    PacketEvidence,
    PacketFinding,
    PacketLocalCoverage,
)
from corpusdelta.services.interpretation_validation import (
    InterpretationOutputValidator,
    InterpretationValidationError,
)


def stable_uuid(name: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"corpusdelta-validation:{name}")


def settings() -> Settings:
    return Settings().model_copy(update={"analysis_schema_version": 1})


def make_packet() -> AnalysisPacket:
    section_id = stable_uuid("section-item")
    table_id = stable_uuid("table-item")
    numeric_id = stable_uuid("numeric-item")
    section_source_evidence = stable_uuid("section-source-evidence")
    section_target_evidence = stable_uuid("section-target-evidence")
    numeric_source_evidence = stable_uuid("numeric-source-evidence")
    numeric_target_evidence = stable_uuid("numeric-target-evidence")

    evidence = [
        PacketEvidence(
            id=section_source_evidence,
            comparison_item_id=section_id,
            side="SOURCE",
            document_id=stable_uuid("source-document"),
            section_id=stable_uuid("source-section"),
            table_id=None,
            chunk_id=None,
            page_numbers=[10],
            doc_item_refs=["#/texts/1"],
            locator={},
            snapshot={"excerpt": "Performance results in the baseline report."},
        ),
        PacketEvidence(
            id=section_target_evidence,
            comparison_item_id=section_id,
            side="TARGET",
            document_id=stable_uuid("target-document"),
            section_id=stable_uuid("target-section"),
            table_id=None,
            chunk_id=None,
            page_numbers=[12],
            doc_item_refs=["#/texts/2"],
            locator={},
            snapshot={"excerpt": "Performance results in the target report."},
        ),
        PacketEvidence(
            id=numeric_source_evidence,
            comparison_item_id=numeric_id,
            side="SOURCE",
            document_id=stable_uuid("source-document"),
            section_id=stable_uuid("source-section"),
            table_id=stable_uuid("source-table"),
            chunk_id=None,
            page_numbers=[211],
            doc_item_refs=["#/tables/1"],
            locator={"row_key": "OBJ-121", "column_key": "Success"},
            snapshot={"raw_value": "73%"},
        ),
        PacketEvidence(
            id=numeric_target_evidence,
            comparison_item_id=numeric_id,
            side="TARGET",
            document_id=stable_uuid("target-document"),
            section_id=stable_uuid("target-section"),
            table_id=stable_uuid("target-table"),
            chunk_id=None,
            page_numbers=[237],
            doc_item_refs=["#/tables/2"],
            locator={"row_key": "OBJ-121", "column_key": "Success"},
            snapshot={"raw_value": "81%"},
        ),
    ]
    numeric_fact = NumericFact(
        numeric_fact_id=f"numeric:{numeric_id}",
        comparison_item_id=numeric_id,
        parent_table_item_id=table_id,
        row_key="OBJ-121",
        column="Success",
        source_raw="73%",
        target_raw="81%",
        source_value="73",
        target_value="81",
        absolute_delta="8",
        relative_percentage_change="10.95890410958904109589041096",
        percentage_point_delta="8",
        evidence_ids=[numeric_source_evidence, numeric_target_evidence],
    )
    findings = [
        PacketFinding(
            comparison_item_id=section_id,
            parent_comparison_item_id=None,
            item_key="section:results",
            item_type="SECTION",
            change_type="MODIFIED",
            alignment_method="STRUCTURAL_PATH",
            alignment_score=1.0,
            ordinal=1,
            result={"prose_changed": True},
            evidence_ids=[section_source_evidence, section_target_evidence],
        ),
        PacketFinding(
            comparison_item_id=table_id,
            parent_comparison_item_id=section_id,
            item_key="table:results",
            item_type="TABLE",
            change_type="MODIFIED",
            alignment_method="EXACT_HEADERS",
            alignment_score=1.0,
            ordinal=2,
            result={"numeric_changes": 1},
            evidence_ids=[],
        ),
    ]
    return AnalysisPacket(
        packet_key=f"section:{section_id}:core",
        packet_type="SECTION",
        primary_comparison_item_id=section_id,
        sequence=0,
        priority=10,
        selection_reason="MODIFIED",
        findings=findings,
        evidence=evidence,
        numeric_facts=[numeric_fact],
        included_comparison_item_ids=[section_id, table_id, numeric_id],
        allowed_evidence_ids=[item.id for item in evidence],
        numeric_fact_ids=[numeric_fact.numeric_fact_id],
        coverage=PacketLocalCoverage(
            numeric_total=1,
            numeric_included=1,
            evidence_count=4,
            character_count=100,
        ),
        packet_input_fingerprint="a" * 64,
    )


def valid_output(packet: AnalysisPacket) -> Level1PacketInterpretation:
    fact = packet.numeric_facts[0]
    return Level1PacketInterpretation(
        schema_version=1,
        packet_key=packet.packet_key,
        headline="Reported success increased",
        assessment="IMPROVEMENT",
        materiality="MEDIUM",
        claims=[
            InterpretationClaim(
                statement="Reported success increased from 73% to 81%, a gain of 8 pp.",
                comparison_item_ids=[fact.comparison_item_id],
                evidence_ids=fact.evidence_ids,
                numeric_fact_ids=[fact.numeric_fact_id],
                confidence="HIGH",
            )
        ],
        contradictions=[],
        uncertainties=[],
        limitations=[],
    )


def test_valid_claim_passes_with_authoritative_numeric_fact_and_evidence() -> None:
    packet = make_packet()
    output = valid_output(packet)

    assert InterpretationOutputValidator(settings()).validate_level1(packet, output) is output


def test_unknown_evidence_id_is_rejected() -> None:
    packet = make_packet()
    output = valid_output(packet)
    claim = output.claims[0].model_copy(
        update={"evidence_ids": [*output.claims[0].evidence_ids, stable_uuid("invented-evidence")]}
    )
    output = output.model_copy(update={"claims": [claim]})

    with pytest.raises(InterpretationValidationError, match="outside the packet whitelist"):
        InterpretationOutputValidator(settings()).validate_level1(packet, output)


def test_evidence_must_belong_to_a_cited_item() -> None:
    packet = make_packet()
    section_evidence = packet.evidence[0]
    fact = packet.numeric_facts[0]
    claim = InterpretationClaim(
        statement="The reported result changed.",
        comparison_item_ids=[fact.comparison_item_id],
        evidence_ids=[section_evidence.id],
        confidence="MEDIUM",
    )
    output = valid_output(packet).model_copy(update={"claims": [claim]})

    with pytest.raises(InterpretationValidationError, match="does not belong"):
        InterpretationOutputValidator(settings()).validate_level1(packet, output)


def test_numeric_fact_requires_its_item_and_both_sides_of_evidence() -> None:
    packet = make_packet()
    fact = packet.numeric_facts[0]
    claim = InterpretationClaim(
        statement="Reported success increased by 8 pp.",
        comparison_item_ids=[packet.primary_comparison_item_id],
        evidence_ids=[fact.evidence_ids[0]],
        numeric_fact_ids=[fact.numeric_fact_id],
        confidence="HIGH",
    )
    output = valid_output(packet).model_copy(update={"claims": [claim]})

    with pytest.raises(InterpretationValidationError) as error:
        InterpretationOutputValidator(settings()).validate_level1(packet, output)

    assert any("without its comparison item" in issue for issue in error.value.issues)
    assert any("all source/target evidence" in issue for issue in error.value.issues)


def test_unknown_numeric_fact_id_is_rejected() -> None:
    packet = make_packet()
    output = valid_output(packet)
    claim = output.claims[0].model_copy(update={"numeric_fact_ids": ["numeric:invented"]})
    output = output.model_copy(update={"claims": [claim]})

    with pytest.raises(InterpretationValidationError, match="numeric facts outside"):
        InterpretationOutputValidator(settings()).validate_level1(packet, output)


def test_unsupported_numeric_literal_is_rejected() -> None:
    packet = make_packet()
    output = valid_output(packet)
    claim = output.claims[0].model_copy(
        update={"statement": "Reported success increased from 73% to 85%, a gain of 8 pp."}
    )
    output = output.model_copy(update={"claims": [claim]})

    with pytest.raises(InterpretationValidationError, match="85%"):
        InterpretationOutputValidator(settings()).validate_level1(packet, output)


def test_percentage_and_percentage_point_units_are_not_interchangeable() -> None:
    packet = make_packet()
    output = valid_output(packet)
    claim = output.claims[0].model_copy(update={"statement": "Reported success increased by 8%."})
    output = output.model_copy(update={"claims": [claim]})

    with pytest.raises(InterpretationValidationError, match="8%"):
        InterpretationOutputValidator(settings()).validate_level1(packet, output)


@pytest.mark.parametrize(
    "statement",
    [
        "The relative increase was 10.95890410958904109589041096%.",
        "The relative increase was 10.96%.",
    ],
)
def test_exact_and_canonical_relative_percentages_are_authoritative(statement: str) -> None:
    packet = make_packet()
    fact = packet.numeric_facts[0]
    claim = valid_output(packet).claims[0].model_copy(update={"statement": statement})
    output = valid_output(packet).model_copy(update={"claims": [claim]})

    assert InterpretationOutputValidator(settings()).validate_level1(packet, output) is output
    assert claim.numeric_fact_ids == [fact.numeric_fact_id]


def test_canonical_decimal_allows_lexically_equivalent_trailing_zero_form() -> None:
    packet = make_packet()
    fact = packet.numeric_facts[0].model_copy(
        update={"relative_percentage_change": "75.10170870626525630593978845"}
    )
    packet = packet.model_copy(update={"numeric_facts": [fact]})
    claim = (
        valid_output(packet)
        .claims[0]
        .model_copy(update={"statement": "The relative increase was 75.1%."})
    )
    output = valid_output(packet).model_copy(update={"claims": [claim]})

    assert InterpretationOutputValidator(settings()).validate_level1(packet, output) is output


@pytest.mark.parametrize("literal", ["75.11%", "75.1001%", "75%"])
def test_nearby_or_independently_rounded_percentages_are_rejected(literal: str) -> None:
    packet = make_packet()
    fact = packet.numeric_facts[0].model_copy(
        update={"relative_percentage_change": "75.10170870626525630593978845"}
    )
    packet = packet.model_copy(update={"numeric_facts": [fact]})
    claim = (
        valid_output(packet)
        .claims[0]
        .model_copy(update={"statement": f"The relative increase was {literal}."})
    )
    output = valid_output(packet).model_copy(update={"claims": [claim]})

    with pytest.raises(InterpretationValidationError, match="unsupported numeric literal"):
        InterpretationOutputValidator(settings()).validate_level1(packet, output)


def test_canonical_percentage_requires_its_cited_numeric_fact() -> None:
    packet = make_packet()
    claim = (
        valid_output(packet)
        .claims[0]
        .model_copy(
            update={"statement": "The relative increase was 10.96%.", "numeric_fact_ids": []}
        )
    )
    output = valid_output(packet).model_copy(update={"claims": [claim]})

    with pytest.raises(InterpretationValidationError, match="10.96%"):
        InterpretationOutputValidator(settings()).validate_level1(packet, output)


def test_canonical_percentage_point_cannot_masquerade_as_percent() -> None:
    packet = make_packet()
    fact = packet.numeric_facts[0].model_copy(update={"percentage_point_delta": "-2.345"})
    packet = packet.model_copy(update={"numeric_facts": [fact]})
    claim = (
        valid_output(packet).claims[0].model_copy(update={"statement": "The change was -2.35%."})
    )
    output = valid_output(packet).model_copy(update={"claims": [claim]})

    with pytest.raises(InterpretationValidationError, match="-2.35%"):
        InterpretationOutputValidator(settings()).validate_level1(packet, output)


def test_pages_and_explicit_document_years_are_allowed_without_numeric_facts() -> None:
    packet = make_packet()
    section = packet.findings[0]
    section_evidence_ids = section.evidence_ids
    claim = InterpretationClaim(
        statement="The wording differs between 2025 and 2026; see pages 10 and 12.",
        comparison_item_ids=[section.comparison_item_id],
        evidence_ids=section_evidence_ids,
        confidence="MEDIUM",
    )
    output = valid_output(packet).model_copy(update={"claims": [claim]})

    validated = InterpretationOutputValidator(settings()).validate_level1(
        packet, output, allowed_years=[2025, 2026]
    )
    assert validated is output


def test_packet_key_and_schema_version_must_match() -> None:
    packet = make_packet()
    output = valid_output(packet).model_copy(
        update={"packet_key": "different", "schema_version": 2}
    )

    with pytest.raises(InterpretationValidationError) as error:
        InterpretationOutputValidator(settings()).validate_level1(packet, output)

    assert any("schema_version" in issue for issue in error.value.issues)
    assert any("packet_key" in issue for issue in error.value.issues)


def test_contradiction_uses_the_same_evidence_and_numeric_boundary_rules() -> None:
    packet = make_packet()
    fact = packet.numeric_facts[0]
    contradiction = InterpretationContradiction(
        classification="APPARENT_TENSION",
        statement="The narrative appears cautious despite an 8 pp increase.",
        comparison_item_ids=[fact.comparison_item_id],
        evidence_ids=fact.evidence_ids,
        numeric_fact_ids=[fact.numeric_fact_id],
        confidence="LOW",
    )
    output = valid_output(packet).model_copy(
        update={"claims": [], "contradictions": [contradiction]}
    )

    assert InterpretationOutputValidator(settings()).validate_level1(packet, output) is output


def test_uncited_headline_rejects_invented_calendar_year() -> None:
    packet = make_packet()
    output = valid_output(packet).model_copy(
        update={"headline": "Reported success changed across 2022 and 2023"}
    )

    with pytest.raises(InterpretationValidationError, match="headline contains uncited numeric"):
        InterpretationOutputValidator(settings()).validate_level1(
            packet, output, allowed_years=[2025, 2026]
        )


def test_caveat_numeric_literals_use_the_same_authoritative_boundary() -> None:
    packet = make_packet()
    output = valid_output(packet)
    claim = output.claims[0].model_copy(update={"caveat": "The target might instead be 85%."})
    output = output.model_copy(update={"claims": [claim]})

    with pytest.raises(InterpretationValidationError, match="85%"):
        InterpretationOutputValidator(settings()).validate_level1(
            packet, output, allowed_years=[2025, 2026]
        )
