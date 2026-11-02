# Project governance and release status

CorpusDelta is currently maintained by **Alper Emre Has**. The maintainer reviews
contributions and makes scope and release decisions, prioritizing evidence
correctness, traceability, and generic reusable architecture. Maintainership may
expand as the project develops; there is no committee or voting structure.

Contributions are welcome but are not guaranteed acceptance. Use focused issues
and pull requests for public technical decisions. Follow [CONTRIBUTING.md](CONTRIBUTING.md)
and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md). Security and privacy-sensitive matters
must not be posted as public data; use the procedures in [SECURITY.md](SECURITY.md).

## Planned public alpha

**v0.4.0-alpha.1 is planned, not released by this change.** It is local/self-hosted
software whose APIs, schemas, and migrations may evolve. It does not provide
authentication or RBAC and is not hardened for direct public internet exposure.
Users should evaluate it before production deployment.

The initial publication is **source-only**: no prebuilt container images or model
weights will be published by the project. Development Dockerfiles and Compose
configuration let users obtain third-party dependencies under their own terms.
Any future binary or image release requires an artifact-specific license and
security review. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

Apache-2.0 applies to CorpusDelta source, not to user documents or third-party
assets with separate terms. Users must have permission to process the documents
they supply. No rights to reports or datasets are granted by the source license.

## Publication follow-up

Before public community intake, the maintainer should designate a private Code
of Conduct reporting channel and verify a confidential security reporting path.
GitHub private reporting could not be verified during this review; no setting
was changed. Current policies describe safe interim contact procedures without
promising a private inbox or response SLA.

Release notes and a public roadmap are deferred to the documentation pass (P0-C).
Existing POC tags are historical records and are not rewritten here. An academic
citation file is deferred until citation preferences are established.
