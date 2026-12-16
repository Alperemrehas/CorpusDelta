# Third-party notices and source-only release boundary

The initial review was completed on 2026-11-02 and the closeout on 2026-12-15.
The review covers `backend/pyproject.toml`, `backend/uv.lock`,
`frontend/package.json`, `frontend/package-lock.json`,
Dockerfiles, Compose configuration, and tracked static assets. Exact-version PyPI
metadata and npm lockfile license fields were reviewed, with upstream license
texts/model cards used for the items below. This is a source-release review, not
a complete software bill of materials or approval to redistribute arbitrary images.

## What the project license covers

[Apache License 2.0](LICENSE) applies to CorpusDelta source code. Dependencies,
fonts, model weights, datasets, and the adapted Code of Conduct retain their own
terms. The project license grants no rights to user-supplied documents or
third-party data, including external datasets and benchmark material. Users
must have the rights and authorization to process the documents and data they use.

The v0.4.0-alpha.1 release is **source-only**. It excludes prebuilt browser
artifacts, native binaries, Docker or other container images, and bundled
model or tokenizer assets. Users obtain dependencies, models, and runtime
assets separately under their applicable terms.

Future distribution of prebuilt browser artifacts, native binaries, container
images, or bundled model or tokenizer assets requires a fresh review of the
exact artifacts and their terms. Preserve required license, copyright, and NOTICE
files and meet applicable corresponding-source and relinking obligations.

## Classification

- **A**: permissive / straightforward, subject to preservation of notices.
- **B**: reciprocal or explicit attribution/redistribution obligations.
- **C**: separate model/data/content terms.
- **D**: artifact-specific uncertainty requiring follow-up before redistribution.
- **E**: incompatible with the intended release boundary or blocking until resolved.

## Python dependencies

The lockfile includes platform-specific and optional ingestion dependencies;
not every package is installed on every host. License declarations were checked
for every locked external Python package/version via its public PyPI metadata.
These declarations are not a full audit of bundled native-library licenses.

| Component at reviewed lock version | Class | License / action |
| --- | --- | --- |
| FastAPI 0.141.1, SQLAlchemy 2.0.52, Alembic 1.19.1, Pydantic 2.13.4, pydantic-settings 2.15.0, pgvector Python 0.5.0 | A | MIT; retain copyright/license notices when redistributing. |
| Celery 5.6.3, Kombu 5.6.2, HTTPX 0.28.1, Uvicorn 0.52.3 | A | BSD-3-Clause. |
| redis-py 6.4.0 | A | MIT. This client license is distinct from the Redis server license. |
| python-multipart 0.0.32 | A | Apache-2.0. |
| psycopg and psycopg-binary 3.3.4 | B | LGPL-3.0-only. Binary wheels also bundle libraries: review their notices and applicable source/relinking requirements before redistributing. [Upstream licensing](https://github.com/psycopg/psycopg/blob/master/LICENSE.txt), [binary installation](https://www.psycopg.org/psycopg3/docs/basic/install.html). |
| certifi 2026.7.22; pathspec 1.1.1 | B | MPL-2.0. Preserve notices and provide covered source as required when distributing covered software or modifications. |
| tqdm 4.70.0 | B | Metadata declares MPL-2.0 AND MIT; preserve the [upstream notices](https://github.com/tqdm/tqdm/blob/master/LICENCE), including the distinction between code and documentation. |
| Docling / docling-slim 2.120.3, docling-core 2.91.0, docling-ibm-models 3.14.0, docling-parse 7.14.0 | A/C | Python code is MIT. This does not establish a license for downloaded weights; see the model section. |
| Transformers 5.8.1 (Darwin) / 5.15.0 (other platforms), tokenizers 0.22.2, Hugging Face Hub 1.28.0, RapidOCR 3.9.2 | A/C | Code declares Apache-2.0; models and downloaded assets require separate review. |
| PyTorch 2.13.0; torchvision 0.28.0 | A/D | PyTorch metadata lists Apache/BSD/MIT/BSL and LLVM-exception components; torchvision declares BSD. Preserve bundled notices and separately inspect accelerator dependencies. |
| pypdfium2 5.13.0 | A/D | Declares BSD-3-Clause, Apache-2.0, and dependency licenses. PDFium binary dependencies carry additional notices; consult [upstream licensing](https://pypdfium2.readthedocs.io/en/stable/readme.html#licensing). |
| OpenCV 5.0.0.93, Shapely 2.1.2, SciPy 1.18.0, NumPy 2.5.2, other native wheels | A/B/D | Top-level permissive licensing does not cover every bundled library. For example, OpenCV wheels can include LGPL FFmpeg and Shapely includes LGPL GEOS. Inspect the actual wheel's notices before binary redistribution. |
| CUDA bindings 13.3.1, cuda-toolkit 13.0.3.0, locked `nvidia-*` wheels | C/D | Some explicitly declare NVIDIA proprietary terms; others omit license metadata. Do not label the whole group Apache-2.0. `cuda-pathfinder` 1.6.1 and `nvidia-nvtx` 13.0.85 declare Apache-2.0, but that does not license adjacent libraries. Review [CUDA terms](https://docs.nvidia.com/cuda/eula/index.html) and each wheel's license before using/distributing accelerator images. |
| Other Python dependencies / development tools | A/D | Predominantly MIT, BSD, Apache, PSF and related permissive licenses. Missing metadata for fsspec 2026.7.0 and mypy-extensions 1.1.0 was resolved against their exact source archives: BSD-3-Clause and MIT respectively. Native bundled components remain artifact-specific. |

Locked NVIDIA metadata still omits license fields for cuda-toolkit,
nvidia-cuda-runtime, nvidia-cudnn-cu13, nvidia-nccl-cu13, nvidia-nvjitlink, and
nvidia-nvshmem-cu13. Their binary redistribution is **not cleared** by this audit.
No such wheel or model is included in the tracked source tree.

## Frontend and bundled content

The v0.4.0-alpha.1 npm snapshot has 367 external lock entries with declared
licenses, including platform variants and development dependencies. In the
inspected production build, 74 packages contributed browser JavaScript
(73 MIT and one ISC, `@ungap/structured-clone`). Tailwind generated CSS and the
build copied both Geist font files and their OFL notice. The source-only alpha
includes the tracked fonts and notice alongside the application source.

| Component | Class | License / action |
| --- | --- | --- |
| React, React DOM, React Router, react-markdown, and remark-gfm | A | MIT; these packages or their runtime modules contributed browser JavaScript in the inspected build. Preserve applicable notices in any later built distribution. |
| Tailwind, Vite, TypeScript, and other build tools | A | Tailwind and Vite are MIT. TypeScript and some other tools use Apache-2.0. Review the generated CSS and the build output for applicable notices before redistribution. |
| lightningcss 1.32.0 and platform packages | B | MPL-2.0; used by the build toolchain, outside the inspected browser JavaScript. Covered-code distribution and modifications carry MPL obligations. |
| caniuse-lite 1.0.30001809 | B/C | CC-BY-4.0 build-time data, outside the inspected browser JavaScript. Credit Can I Use contributors, retain the [license](https://github.com/browserslist/caniuse-lite/blob/main/LICENSE) and [source](https://github.com/browserslist/caniuse-lite), and identify changes when redistributing or adapting the data. |
| Geist Sans / Geist Mono variable fonts | B | SIL OFL-1.1. Copyright 2024 The Geist Project Authors. The full copyright and license are preserved in [frontend/public/fonts/OFL.txt](frontend/public/fonts/OFL.txt), alongside the two self-hosted WOFF2 files. Retain this file when distributing the fonts; comply with OFL naming and redistribution conditions. |
| Contributor Covenant adaptation | B/C | [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) adapts version 3.0, licensed CC-BY-SA-4.0 by the Organization for Ethical Source. Attribution and a description of the reporting/role adaptations are included there. The adapted document remains under CC-BY-SA-4.0. |

Tracked-file inspection found the two OFL fonts as the only binary assets.
No model weights, proprietary executables, third-party PDF reports, or runtime
screenshots are bundled. No third-party source/header was relicensed here.

## Containers and Redis compatibility

| Referenced image/tool | Class | Treatment |
| --- | --- | --- |
| `redis:7.2.13-alpine` | A/B | Redis 7.2 is BSD-3-Clause; preserve [COPYING](https://github.com/redis/redis/blob/7.2.13/COPYING). Alpine/system packages retain their own terms. |
| Previous `redis:7.4.5-alpine` | C | Redis 7.4 is RSALv2/SSPLv1, not BSD. It is replaced in development Compose to avoid a source-available server dependency in the default stack. This does not imply its separate use relicenses CorpusDelta. [Redis license policy](https://redis.io/legal/licenses/). |
| `pgvector/pgvector:pg16` | A/B/D | PostgreSQL and the pgvector extension use the permissive PostgreSQL License. The image's OS packages have separate terms. The tag does not pin an immutable image inventory. [PostgreSQL](https://www.postgresql.org/about/licence/), [pgvector](https://github.com/pgvector/pgvector/blob/master/LICENSE). |
| `python:3.12.11-slim`, `node:22.20.0-alpine`, `nginx:1.29.1-alpine` | A/B/D | Python uses PSF terms; Node is MIT with bundled notices; nginx uses BSD-style terms. Debian/Alpine layers include separately licensed components, including GPL/LGPL utilities. Image-wide redistribution needs a separate inventory. |
| `ghcr.io/astral-sh/uv:0.11.32` | A/D | uv uses MIT OR Apache-2.0; its image/binary dependencies retain their licenses. |

Redis 7.2.13 was tested with the existing Celery 5.6.3, Kombu 5.6.2 and redis-py
6.4.0 environment: server startup, ping, task publish/consume/acknowledgement,
and result retrieval passed using a disposable isolated broker and synthetic task.
No application code change is required for this broker version.

**Existing installations:** this is a development-image pin, not a data migration.
Do not start Redis 7.2 against a volume written by Redis 7.4 without a tested
backup/restore plan; RDB/AOF formats may not be backward compatible. Drain pending
tasks and preserve broker/results data before an operator-managed transition.
Do not delete or reset a volume to work around this. The existing local broker
and its volume were left unchanged during this review; the smoke test used a
separate disposable instance. New installations use the pinned version.

## Models and AI assets

CorpusDelta's source license does not automatically apply to any externally
downloaded model. Operators must comply with the actual model/runtime terms,
including access conditions and any acceptable-use restrictions.

| Runtime or asset | Class | Verified scope / follow-up |
| --- | --- | --- |
| Ollama runtime | A/C | [MIT source license](https://github.com/ollama/ollama/blob/main/LICENSE). The runtime's license does not license the models it loads. Review bundled libraries if redistributing Ollama. |
| Configured default `gpt-oss:20b` | C | Upstream [openai/gpt-oss-20b](https://huggingface.co/openai/gpt-oss-20b) declares Apache-2.0. Its separate [usage policy](https://huggingface.co/openai/gpt-oss-20b/blob/main/USAGE_POLICY) and actual distributed artifact terms should also be reviewed. Configurable replacements require their own review. |
| `embeddinggemma` / `google/embeddinggemma-300m` tokenizer | C | The [exact 300M model card](https://huggingface.co/google/embeddinggemma-300m) declares the [Gemma terms](https://ai.google.dev/gemma/terms), not Apache-2.0. Access may require acceptance and a local token. Newer similarly named models must not be used to infer this model's license. |
| Docling Heron layout model | C | The current default descriptor points to [docling-layout-heron](https://huggingface.co/docling-project/docling-layout-heron), whose model card declares Apache-2.0. |
| Docling TableFormer / docling-models | C/D | The current table-model loader references [docling-models](https://huggingface.co/docling-project/docling-models), which declares CDLA-Permissive-2.0 and Apache-2.0. Review the license files for the exact downloaded component/revision; do not label all Docling assets MIT because the Python package is MIT. |
| OCR and optional picture/VLM assets | C/D | CorpusDelta uses Docling's default converter. OCR selection depends on installed backends (including RapidOCR); package licensing does not establish every checkpoint's terms. Picture classification/description defaults are off. Verify selected checkpoint provenance, license and revision before bundling or changing these options. |

Model identifiers are configurable and downloaded artifacts are not pinned by
the Python lockfile. Exact cached model revisions and optional OCR checkpoints
were not cleared for redistribution. No model weights or cache contents will be
published in the source-only alpha.

## NOTICE decision and review limits

No root `NOTICE` is created: no CorpusDelta-specific attribution requiring that
mechanism, or bundled Apache component requiring propagation of an upstream
NOTICE, was identified in this source distribution. Apache-2.0 does not require
creating a dependency inventory as NOTICE. Required bundled font and Code of
Conduct notices remain with those assets. Revisit this decision before adding
vendored code or distributing binaries; preserve upstream NOTICE content whenever
the applicable license requires it.

No incompatible licensing blocker was identified for this **source-only** scope.
This is not clearance to publish images: NVIDIA terms, transitive native libraries,
mutable container layers, and exact downloaded model licenses require further
artifact-specific review first. The security and conduct reporting-channel
follow-ups are recorded in [GOVERNANCE.md](GOVERNANCE.md).
