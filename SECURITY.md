# Security policy

## Public alpha posture

CorpusDelta is preparing **v0.4.0-alpha.1**, a local/self-hosted public alpha.
APIs and database schemas/migrations may evolve. Evaluate the software and its
dependencies before production deployment. There is no security support SLA or
guaranteed backport policy for earlier POC tags; fixes target current development
and the forthcoming alpha.

The current application has **no production authentication, authorization, or
RBAC layer**. The development stack is not designed for direct exposure to
untrusted public networks. Compose publishes service ports; operators must
restrict access using their host/network controls. A container target named
`production` does not establish production security readiness.

## Reporting vulnerabilities

Do not publish exploit details, credentials, document contents, or other sensitive
information in issues, pull requests, or discussions.

Prefer GitHub private vulnerability reporting if **Report a vulnerability** is
available on the repository's [Security page](https://github.com/Alperemrehas/CorpusDelta/security).
Its availability has not been verified; this policy does not claim it is enabled.
No dedicated security email has been designated.

If private reporting is unavailable, open an issue containing only a request for
a private security reporting channel. Do not include the affected private system,
reproduction steps, logs, attachments, or vulnerability details. Wait for a
maintainer to arrange a confidential channel before sharing them. If even a
public contact request would be sensitive, wait for a verified private channel.

Once a private channel is established, include the affected version, a minimal
synthetic reproduction, impact, and any proposed mitigation. The maintainer will
coordinate investigation and disclosure; no response deadline is promised.

## Operator responsibilities

- Keep credentials and Hugging Face tokens in local environment configuration.
  Never commit `.env`, credentials, or tokens; `.env.example` contains placeholders.
- Upload only documents you have the rights and authorization to process.
  CorpusDelta's source license grants no rights to uploaded reports or datasets.
- Protect original PDFs, extracted text, embeddings, database records, backups,
  model caches, and logs. These may contain sensitive information even when
  processing occurs locally. Retention and access remain the deployer's responsibility.
- Review dependencies, container images, and model provenance before downloading
  or updating them. PDF parsing and third-party models are part of the attack
  surface. Source-only distribution is not a security certification of those assets.
- Review [third-party terms](THIRD_PARTY_NOTICES.md) and avoid exposing local model
  services to untrusted callers. Do not attach private runtime data to bug reports.

The first public release distributes source, not prebuilt containers or model
weights. Security checks for any future binary/image distribution must cover the
actual built artifacts and their platform-specific dependencies.
