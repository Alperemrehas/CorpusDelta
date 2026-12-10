# Roadmap

## Current public alpha

The planned source-only release, **v0.4.0-alpha.1**, focuses on comparing
editions of recurring PDF reports. The workbench brings family management,
pairwise comparison, Evolution, and evidence-aware Ask together. Deterministic
results are available on their own, with optional validated local model
interpretation.

## Near term

- Expand structured-table lookup and traceability across more table layouts.
- Explore follow-up questions and suggestions grounded in available evidence.
- Improve analytical evaluation and coverage reporting across a broader range
  of recurring-document families.
- Use measured bottlenecks to guide performance work on larger corpora.
- Harden self-hosted deployment and security.

## Reusable interfaces

The planned direction is to clarify the boundaries of the deterministic core
and stabilize external API contracts. As those interfaces mature, a Python SDK
or library interface and a command-line interface are candidates for using the
same analytical capabilities outside the Workbench.

The core would provide evidence and analysis through the API and future SDK,
CLI, or MCP interfaces. The Workbench would continue to use the API, and
external applications and workflows could choose the interface that fits.

## Later

Explore how the comparison and evidence engine can support more recurring
document types and be reused independently of the browser workbench.

A Model Context Protocol (MCP) server is a candidate for exposing shared tools
to AI and workflow clients. Those tools could list families and editions,
compare editions, retrieve evolution and numeric evidence, return source
references, or ask evidence-backed questions.

Workflow adapters, with Langflow as one example, could call stable CorpusDelta
interfaces and leave analytical logic in the core. Additional adapters would
depend on demonstrated demand.

## Outside current scope

Hosted SaaS, unrestricted chat, and model-generated analytical evidence are
outside the current roadmap.
