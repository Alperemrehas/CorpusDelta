# CorpusDelta proof of concept (historical, superseded)

This archive records the original POC scope and selected acceptance results.
See the [README](../README.md) for current behavior and setup, the
[architecture guide](ARCHITECTURE.md) for current design, and the
[roadmap](../ROADMAP.md) for future direction.

## Original scope and acceptance goals

The POC investigated whether very large recurring PDF reports could be
ingested, compared across editions, and turned into detailed analytical
findings with traceable document, section, and page references. Its initial
scope used manually entered family and year metadata, local document storage,
and a local model runtime.

The project prioritized deterministic extraction, structural alignment, and
numeric comparison, with bounded model interpretation downstream. The original
brief also explored cross-family comparison as a goal. The historical
acceptance results below cover same-family temporal analysis.

## Selected acceptance results

- **Ingestion and retrieval.** The POC retained the original PDF and parsed
  document, extracted sections and tables, and indexed contextualized chunks
  separately. Exact cosine retrieval provided a correctness baseline for the
  persisted embedding index.
- **Pairwise comparison.** The temporal engine used deterministic structure and
  numeric evidence and persisted intermediate findings and readable source
  snapshots.
- **Family evolution.** A three-edition scenario exercised comparison
  readiness, exact lineage across adjacent pairs, numeric series, and explicit
  breaks in the evidence. The browser smoke test covered evidence drill-down
  and stable refresh behavior.
- **Optional interpretation.** Real-model acceptance showed that a rejected
  interpretation left the deterministic comparison readable and that a
  previously accepted interpretation remained available while a replacement
  was evaluated. One strict real-model run did not complete all packets.
- **Grounded questions.** The v0.2 workbench introduced document lookup and
  analytical Ask over existing pairwise and multi-edition evidence. The
  answer could still expose deterministic facts when synthesis was unavailable.

See the [changelog](../CHANGELOG.md) for the tagged POC milestones and the
[historical developer backlog](TODO.md) for recorded follow-up ideas.
