# Historical developer backlog

These notes record follow-up ideas and acceptance limits from earlier POC
work. Status labels reflect the original milestones. See the
[public roadmap](../ROADMAP.md) for current project direction.

## M4B Post-POC Hardening

Status: **POST-POC / NON-BLOCKING FOR M5**

- **M4B-HARDEN-01 — Canonical numeric sign preservation.** The local model may express
  the magnitude of a negative authoritative relative change without its negative sign. Strict
  validation correctly rejects it.
- **M4B-HARDEN-02 — Full strict end-to-end reliability across all packets.** Run broader model-compliance
  evaluation after the POC and improve reliability without weakening evidence or numeric authority.
- **M4B-HARDEN-03 — Rejected-generation diagnostics.** Persist or safely capture enough rejected
  generation and repair diagnostics for forensic analysis without reconstructing discarded output.
- **M4B-HARDEN-04 — Bounded compliance/retry strategy.** Evaluate improved deterministic and prompt
  repair strategies for valid-but-nonconforming local-model output while preserving bounded
  execution.
- **M4B-HARDEN-05 — Model and packet-density evaluation.** Test strict interpretation across sparse
  and dense packets and additional supported local models.
- **M4B-HARDEN-06 — Fresh v4/packet-v2 full Level 2 acceptance.** The fresh strict v4/v2 run failed
  during Level 1 before synthesis; complete full Level 2 real-model acceptance after the POC.

## M5 Post-POC Hardening

- **M5-HARDEN-01 — Same-year edition revisions.** Define explicit revision/version semantics for
  multiple READY documents in the same family and year. M5.1 fails closed until that policy exists.
- **M5-HARDEN-02 — Semantic lineage recovery.** Evaluate bounded semantic/fuzzy recovery across
  deterministic lineage breaks without weakening exact M5 authority.
- **M5-HARDEN-03 — Unchanged numeric intervals.** Add deterministic authority for unchanged
  intermediate measurements that current M4 NUMERIC items do not persist.
- **M5-HARDEN-04 — Structural renames and splits.** Define row/column rename and table split/merge
  lineage semantics beyond the exact-identity POC baseline.
- **M5-HARDEN-05 — Optional temporal cache.** Evaluate persisted M5 results only if measured
  recomputation cost or product requirements justify caching the deterministic output.
- **M5-HARDEN-06 — Multi-report interpretation.** Add evidence-grounded AI interpretation of
  deterministic multi-edition results only as a post-POC layer; it must not become temporal authority.

## v0.2 Ask Post-POC Hardening

- **ASK-HARDEN-01 — Bounded synthesis compliance.** Improve local-model compliance for concise
  document-evidence answers that currently degrade safely when the model introduces an unsupported
  aggregate count; do not weaken citation or deterministic numeric authority.
- **ASK-HARDEN-02 — Dense analytical synthesis.** Evaluate tighter analytical context selection or
  model-output budgeting for broad structured comparisons that currently degrade safely when the
  local model reaches its output-token limit; deterministic projections must remain primary.
