# Licenças de terceiros

Gerado a partir dos lockfiles e pacotes instalados (dependências de execução; ferramentas de desenvolvimento omitidas) em 2026-12-03. O Junin em si é distribuído sob a PolyForm Noncommercial 1.0.0 (veja LICENSE.md).

Imagens base: python:3.12-slim-trixie (PSF/Debian), node:22.21.1-trixie-slim (MIT/Debian), postgres:17.6-alpine (PostgreSQL License), redis:7.4-alpine (licença da versão 7.4: RSALv2/SSPLv1 — uso interno permitido, revisar antes de redistribuir), caddy:2.10.2-alpine (Apache-2.0), Chromium do Debian (BSD e outras). Modelos Whisper (faster-whisper/Systran): MIT.

## apps/api (Python)

| Pacote | Versão | Licença |
|---|---|---|
| aiohappyeyeballs | 2.7.1 | Python Software Foundation License |
| aiohttp | 3.14.5 | Apache-2.0 AND MIT |
| aiosignal | 1.4.0 | Apache Software License |
| alembic | 1.20.1 | MIT |
| amqp | 5.4.2 | BSD License |
| annotated-doc | 0.0.7 | MIT |
| annotated-types | 0.8.0 | MIT |
| anyio | 4.16.0 | MIT |
| argon2-cffi | 25.1.0 | MIT |
| argon2-cffi-bindings | 26.2.0 | MIT |
| ast_serialize | 0.13.1 | MIT |
| attrs | 26.1.0 | MIT |
| billiard | 4.3.2 | BSD License |
| celery | 5.7.0 | BSD-3-Clause |
| certifi | 2026.11.20 | Mozilla Public License 2.0 (MPL 2.0) |
| cffi | 2.1.1 | MIT-0 |
| charset-normalizer | 3.5.3 | MIT |
| click | 8.5.1 | BSD-3-Clause |
| click-didyoumean | 0.3.1 | MIT License |
| click-plugins | 1.1.1.2 | BSD License |
| click-repl | 0.4.1 | MIT |
| colorama | 0.4.6 | BSD License |
| coverage | 7.18.0 | Apache-2.0 |
| cryptography | 51.0.0 | Apache-2.0 OR BSD-3-Clause |
| dnspython | 2.9.2 | ISC |
| email-validator | 2.4.0 | The Unlicense (Unlicense) |
| fastapi | 0.165.0 | MIT |
| frozenlist | 1.8.0 | Apache-2.0 |
| h11 | 0.16.0 | MIT License |
| http_ece | 1.2.1 | MIT License |
| httpcore | 1.0.9 | BSD-3-Clause |
| httpcore2 | 2.17.0 | BSD-3-Clause |
| httptools | 0.9.0 | MIT |
| httpx | 0.29.0 | BSD-3-Clause |
| httpx2 | 2.17.0 | BSD-3-Clause |
| idna | 3.20 | BSD-3-Clause |
| iniconfig | 2.3.1 | MIT |
| jsonschema | 4.26.0 | MIT |
| jsonschema-specifications | 2025.9.1 | MIT |
| kombu | 5.7.0 | BSD-3-Clause |
| librt | 0.17.0 | MIT |
| mako | 1.4.3 | MIT |
| markupsafe | 3.0.4 | BSD-3-Clause |
| mcp | 2.3.0 | MIT License |
| mcp-types | 2.3.0 | MIT License |
| multidict | 7.2.1 | Apache-2.0 |
| mypy | 2.4.1 | MIT |
| mypy_extensions | 1.2.0 | MIT |
| opentelemetry-api | 1.45.3 | Apache-2.0 |
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause |
| pathspec | 1.1.1 | Mozilla Public License 2.0 (MPL 2.0) |
| pluggy | 1.7.0 | MIT License |
| prompt_toolkit | 3.0.53 | BSD License |
| propcache | 0.5.4 | Apache-2.0 |
| psycopg | 3.3.9 | LGPL-3.0-only |
| psycopg-binary | 3.3.9 | LGPL-3.0-only |
| py-vapid | 1.9.6 | MPL-2.0 |
| pycparser | 3.12 | BSD-3-Clause |
| pydantic | 2.14.4 | MIT |
| pydantic-settings | 2.16.3 | MIT |
| pydantic_core | 2.50.5 | MIT |
| pygments | 2.21.0 | BSD-2-Clause |
| pyjwt | 2.15.1 | MIT |
| pytest | 9.2.0 | MIT |
| pytest-cov | 7.1.0 | MIT |
| python-dateutil | 2.9.0.post0 | BSD License, Apache Software License |
| python-dotenv | 1.2.4 | BSD-3-Clause |
| python-multipart | 0.0.34 | Apache-2.0 |
| pywebpush | 2.5.0 | MPL-2.0 |
| pywin32 | 312 | Python Software Foundation License |
| pyyaml | 6.0.4 | MIT License |
| redis | 8.2.0 | MIT |
| referencing | 0.37.0 | MIT |
| requests | 2.34.2 | Apache Software License |
| rpds-py | 2026.9.1 | MIT |
| ruff | 0.17.6 | MIT |
| six | 1.17.0 | MIT License |
| sqlalchemy | 2.1.9 | MIT |
| sse-starlette | 3.7.1 | BSD-3-Clause |
| starlette | 1.10.0 | BSD-3-Clause |
| truststore | 0.10.5 | MIT |
| types-jsonschema | 4.26.0.20261006 | Apache-2.0 |
| types-python-dateutil | 2.9.0.20261122 | Apache-2.0 |
| typing-inspection | 0.4.5 | MIT |
| typing_extensions | 4.16.0 | PSF-2.0 |
| tzdata | 2026.6 | Apache-2.0 |
| tzlocal | 5.4.5 | MIT |
| urllib3 | 2.8.0 | MIT |
| uvicorn | 0.55.0 | BSD-3-Clause |
| vine | 5.1.0 | BSD License |
| watchfiles | 1.3.0 | MIT License |
| wcwidth | 0.9.5 | MIT License |
| websockets | 17.4 | BSD-3-Clause |
| yarl | 1.25.1 | Apache-2.0 |

## apps/transcriber (Python)

| Pacote | Versão | Licença |
|---|---|---|
| annotated-doc | 0.0.7 | MIT |
| annotated-types | 0.8.0 | MIT |
| anyio | 4.16.0 | MIT |
| ast_serialize | 0.13.1 | MIT |
| certifi | 2026.11.20 | Mozilla Public License 2.0 (MPL 2.0) |
| click | 8.5.1 | BSD-3-Clause |
| colorama | 0.4.6 | BSD License |
| fastapi | 0.165.0 | MIT |
| h11 | 0.16.0 | MIT License |
| httpcore | 1.0.9 | BSD-3-Clause |
| httpx | 0.29.0 | BSD-3-Clause |
| idna | 3.20 | BSD-3-Clause |
| iniconfig | 2.3.1 | MIT |
| librt | 0.17.0 | MIT |
| mypy | 2.4.1 | MIT |
| mypy_extensions | 1.2.0 | MIT |
| opentelemetry-api | 1.45.3 | Apache-2.0 |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |
| pathspec | 1.1.1 | Mozilla Public License 2.0 (MPL 2.0) |
| pluggy | 1.7.0 | MIT License |
| pydantic | 2.14.4 | MIT |
| pydantic_core | 2.50.5 | MIT |
| pygments | 2.21.0 | BSD-2-Clause |
| pytest | 9.2.0 | MIT |
| python-multipart | 0.0.34 | Apache-2.0 |
| ruff | 0.17.6 | MIT |
| starlette | 1.10.0 | BSD-3-Clause |
| typing-inspection | 0.4.5 | MIT |
| typing_extensions | 4.16.0 | PSF-2.0 |
| uvicorn | 0.55.0 | BSD-3-Clause |

## apps/embedder (Python)

Modelo padrão: sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 (Apache-2.0).

| Pacote | Versão | Licença |
|---|---|---|
| annotated-doc | 0.0.7 | MIT |
| annotated-types | 0.8.0 | MIT |
| anyio | 4.16.0 | MIT |
| certifi | 2026.11.20 | MPL-2.0 |
| charset-normalizer | 3.5.3 | MIT |
| click | 8.5.1 | BSD-3-Clause |
| colorama | 0.4.6 | BSD License |
| fastapi | 0.165.0 | MIT |
| fastembed | 0.9.1 | Apache-2.0 |
| filelock | 4.3.2 | MIT |
| flatbuffers | 25.12.19 | Apache 2.0 |
| fsspec | 2026.9.0 | BSD-3-Clause |
| h11 | 0.16.0 | MIT |
| hf-xet | 1.8.0 | Apache-2.0 |
| httpcore | 1.0.9 | BSD-3-Clause |
| httpx | 0.29.0 | BSD-3-Clause |
| huggingface_hub | 1.33.0 | Apache-2.0 |
| idna | 3.20 | BSD-3-Clause |
| loguru | 0.7.3 | MIT License |
| mmh3 | 5.3.2 | MIT License |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| onnxruntime | 1.32.0 | MIT License |
| opentelemetry-api | 1.45.3 | Apache-2.0 |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |
| pillow | 13.0.0 | MIT-CMU |
| protobuf | 7.36.2 | 3-Clause BSD License |
| py_rust_stemmers | 0.1.8 | MIT (metadado ausente; licença do repositório qdrant/py-rust-stemmers) |
| pydantic | 2.14.4 | MIT |
| pydantic_core | 2.50.5 | MIT |
| pyyaml | 6.0.4 | MIT |
| requests | 2.34.2 | Apache-2.0 |
| starlette | 1.10.0 | BSD-3-Clause |
| tokenizers | 0.23.3 | Apache Software License |
| tqdm | 4.70.1 | MPL-2.0 AND MIT |
| typing-inspection | 0.4.5 | MIT |
| typing_extensions | 4.16.0 | PSF-2.0 |
| urllib3 | 2.8.0 | MIT |
| uvicorn | 0.55.0 | BSD-3-Clause |
| win32_setctime | 1.2.1 | MIT license |

## apps/web (npm, produção)

| Pacote | Versão | Licença |
|---|---|---|
| @emnapi/runtime | 1.11.3 | MIT |
| @img/colour | 1.1.0 | MIT |
| @img/sharp-darwin-arm64 | 0.35.6 | Apache-2.0 |
| @img/sharp-darwin-x64 | 0.35.6 | Apache-2.0 |
| @img/sharp-freebsd-wasm32 | 0.35.6 | Apache-2.0 |
| @img/sharp-libvips-darwin-arm64 | 1.3.5 | LGPL-3.0-or-later |
| @img/sharp-libvips-darwin-x64 | 1.3.5 | LGPL-3.0-or-later |
| @img/sharp-libvips-linux-arm | 1.3.5 | LGPL-3.0-or-later |
| @img/sharp-libvips-linux-arm64 | 1.3.5 | LGPL-3.0-or-later |
| @img/sharp-libvips-linux-ppc64 | 1.3.5 | LGPL-3.0-or-later |
| @img/sharp-libvips-linux-riscv64 | 1.3.5 | LGPL-3.0-or-later |
| @img/sharp-libvips-linux-s390x | 1.3.5 | LGPL-3.0-or-later |
| @img/sharp-libvips-linux-x64 | 1.3.5 | LGPL-3.0-or-later |
| @img/sharp-libvips-linuxmusl-arm64 | 1.3.5 | LGPL-3.0-or-later |
| @img/sharp-libvips-linuxmusl-x64 | 1.3.5 | LGPL-3.0-or-later |
| @img/sharp-linux-arm | 0.35.6 | Apache-2.0 |
| @img/sharp-linux-arm64 | 0.35.6 | Apache-2.0 |
| @img/sharp-linux-ppc64 | 0.35.6 | Apache-2.0 |
| @img/sharp-linux-riscv64 | 0.35.6 | Apache-2.0 |
| @img/sharp-linux-s390x | 0.35.6 | Apache-2.0 |
| @img/sharp-linux-x64 | 0.35.6 | Apache-2.0 |
| @img/sharp-linuxmusl-arm64 | 0.35.6 | Apache-2.0 |
| @img/sharp-linuxmusl-x64 | 0.35.6 | Apache-2.0 |
| @img/sharp-wasm32 | 0.35.6 | Apache-2.0 AND LGPL-3.0-or-later AND MIT |
| @img/sharp-webcontainers-wasm32 | 0.35.6 | Apache-2.0 |
| @img/sharp-win32-arm64 | 0.35.6 | Apache-2.0 AND LGPL-3.0-or-later |
| @img/sharp-win32-ia32 | 0.35.6 | Apache-2.0 AND LGPL-3.0-or-later |
| @img/sharp-win32-x64 | 0.35.6 | Apache-2.0 AND LGPL-3.0-or-later |
| @next/env | 16.5.0 | MIT |
| @next/safe-image-optimization | 0.0.5 | MIT |
| @next/safe-image-optimization-darwin-arm64 | 0.0.5 | MIT |
| @next/safe-image-optimization-darwin-x64 | 0.0.5 | MIT |
| @next/safe-image-optimization-freebsd-wasm | 0.0.5 | MIT |
| @next/safe-image-optimization-linux-arm64-gnu | 0.0.5 | MIT |
| @next/safe-image-optimization-linux-arm64-musl | 0.0.5 | MIT |
| @next/safe-image-optimization-linux-riscv64-gnu | 0.0.5 | MIT |
| @next/safe-image-optimization-linux-x64-gnu | 0.0.5 | MIT |
| @next/safe-image-optimization-linux-x64-musl | 0.0.5 | MIT |
| @next/safe-image-optimization-webcontainers-wasm | 0.0.5 | MIT |
| @next/safe-image-optimization-win32-arm64-msvc | 0.0.5 | MIT |
| @next/safe-image-optimization-win32-x64-msvc | 0.0.5 | MIT |
| @next/swc-darwin-arm64 | 16.5.0 | MIT |
| @next/swc-darwin-x64 | 16.5.0 | MIT |
| @next/swc-linux-arm64-gnu | 16.5.0 | MIT |
| @next/swc-linux-arm64-musl | 16.5.0 | MIT |
| @next/swc-linux-x64-gnu | 16.5.0 | MIT |
| @next/swc-linux-x64-musl | 16.5.0 | MIT |
| @next/swc-win32-arm64-msvc | 16.5.0 | MIT |
| @next/swc-win32-x64-msvc | 16.5.0 | MIT |
| @playwright/test | 1.65.2 | Apache-2.0 |
| @swc/helpers | 0.5.24 | Apache-2.0 |
| @tanstack/query-core | 5.108.4 | MIT |
| @tanstack/react-query | 5.108.4 | MIT |
| @types/react | 19.3.3 | MIT |
| ansi-regex | 5.0.1 | MIT |
| ansi-styles | 4.3.0 | MIT |
| baseline-browser-mapping | 2.11.41 | Apache-2.0 |
| camelcase | 5.3.1 | MIT |
| caniuse-lite | 1.0.30001829 | CC-BY-4.0 |
| client-only | 0.0.1 | MIT |
| cliui | 6.0.0 | ISC |
| color-convert | 2.0.1 | MIT |
| color-name | 1.1.4 | MIT |
| csstype | 3.2.4 | MIT |
| decamelize | 1.2.0 | MIT |
| detect-libc | 2.1.2 | Apache-2.0 |
| dijkstrajs | 1.0.3 | MIT |
| emoji-regex | 8.0.0 | MIT |
| find-up | 4.1.0 | MIT |
| get-caller-file | 2.0.5 | ISC |
| is-fullwidth-code-point | 3.0.0 | MIT |
| locate-path | 5.0.0 | MIT |
| lucide-react | 1.86.0 | ISC |
| nanoid | 3.3.20 | MIT |
| next | 16.5.0 | MIT |
| p-limit | 2.3.0 | MIT |
| p-locate | 4.1.0 | MIT |
| p-try | 2.2.0 | MIT |
| path-exists | 4.0.0 | MIT |
| picocolors | 1.1.1 | ISC |
| playwright | 1.65.2 | Apache-2.0 |
| playwright-core | 1.65.2 | Apache-2.0 |
| pngjs | 5.0.0 | MIT |
| postcss | 8.5.23 | MIT |
| qrcode | 1.5.4 | MIT |
| react | 19.3.1 | MIT |
| react-dom | 19.3.1 | MIT |
| require-directory | 2.1.1 | MIT |
| require-main-filename | 2.0.0 | ISC |
| scheduler | 0.28.0 | MIT |
| semver | 7.8.6 | ISC |
| set-blocking | 2.0.0 | ISC |
| sharp | 0.35.6 | Apache-2.0 |
| source-map-js | 1.3.0 | BSD-3-Clause |
| string-width | 4.2.3 | MIT |
| strip-ansi | 6.0.1 | MIT |
| styled-jsx | 5.1.6 | MIT |
| tslib | 2.9.1 | 0BSD |
| which-module | 2.0.1 | ISC |
| wrap-ansi | 6.2.0 | MIT |
| y18n | 4.0.3 | ISC |
| yargs | 15.4.1 | MIT |
| yargs-parser | 18.1.3 | ISC |
| zod | 4.6.7 | MIT |

## apps/wa-collector (npm, produção)

| Pacote | Versão | Licença |
|---|---|---|
| @babel/code-frame | 7.29.17 | MIT |
| @babel/helper-validator-identifier | 7.29.17 | MIT |
| @isaacs/cliui | 8.0.2 | ISC |
| @pkgjs/parseargs | 0.11.0 | MIT |
| @puppeteer/browsers | 2.13.0 | Apache-2.0 |
| @tootallnate/quickjs-emscripten | 0.23.0 | MIT |
| @types/node | 22.19.1 | MIT |
| @types/yauzl | 2.10.3 | MIT |
| abort-controller | 3.0.0 | MIT |
| agent-base | 7.1.4 | MIT |
| ansi-regex | 5.0.1 | MIT |
| ansi-regex | 6.6.0 | MIT |
| ansi-styles | 4.3.0 | MIT |
| ansi-styles | 6.2.3 | MIT |
| archiver | 7.0.1 | MIT |
| archiver-utils | 5.0.2 | MIT |
| argparse | 2.0.1 | Python-2.0 |
| ast-types | 0.13.4 | MIT |
| async | 0.2.10 | ver pacote |
| async | 3.2.6 | MIT |
| b4a | 1.9.0 | Apache-2.0 |
| balanced-match | 1.0.2 | MIT |
| bare-buffer | 3.7.4 | Apache-2.0 |
| bare-events | 2.10.3 | Apache-2.0 |
| bare-fs | 4.8.8 | Apache-2.0 |
| bare-path | 3.1.3 | Apache-2.0 |
| bare-stream | 2.13.4 | Apache-2.0 |
| bare-url | 2.6.0 | Apache-2.0 |
| base64-js | 1.5.1 | MIT |
| basic-ftp | 5.3.1 | MIT |
| bluebird | 3.7.2 | MIT |
| brace-expansion | 2.1.8 | MIT |
| buffer | 6.0.3 | MIT |
| buffer-crc32 | 0.2.13 | MIT |
| buffer-crc32 | 1.0.0 | MIT |
| callsites | 3.1.0 | MIT |
| chromium-bidi | 14.0.0 | Apache-2.0 |
| cliui | 8.0.1 | ISC |
| color-convert | 2.0.1 | MIT |
| color-name | 1.1.4 | MIT |
| compress-commons | 6.0.2 | MIT |
| core-util-is | 1.0.3 | MIT |
| cosmiconfig | 9.0.2 | MIT |
| crc-32 | 1.2.2 | Apache-2.0 |
| crc32-stream | 6.0.0 | MIT |
| cross-spawn | 7.1.2 | MIT |
| data-uri-to-buffer | 6.0.2 | MIT |
| debug | 4.4.3 | MIT |
| degenerator | 5.0.1 | MIT |
| devtools-protocol | 0.0.1581282 | BSD-3-Clause |
| duplexer2 | 0.1.4 | BSD-3-Clause |
| eastasianwidth | 0.2.0 | MIT |
| emoji-regex | 8.0.0 | MIT |
| emoji-regex | 9.2.2 | MIT |
| end-of-stream | 1.4.5 | MIT |
| env-paths | 2.2.1 | MIT |
| error-ex | 1.3.4 | MIT |
| escalade | 3.2.0 | MIT |
| escodegen | 2.1.0 | BSD-2-Clause |
| esprima | 4.0.1 | BSD-2-Clause |
| estraverse | 5.3.0 | BSD-2-Clause |
| esutils | 2.0.3 | BSD-2-Clause |
| event-target-shim | 5.0.1 | MIT |
| events | 3.3.0 | MIT |
| events-universal | 1.0.1 | Apache-2.0 |
| extract-zip | 2.0.1 | BSD-2-Clause |
| fast-fifo | 1.3.2 | MIT |
| fd-slicer | 1.1.0 | MIT |
| fluent-ffmpeg | 2.1.3 | MIT |
| foreground-child | 3.3.1 | ISC |
| fs-extra | 11.3.4 | MIT |
| get-caller-file | 2.0.5 | ISC |
| get-stream | 5.2.0 | MIT |
| get-uri | 6.0.5 | MIT |
| glob | 10.5.0 | ISC |
| graceful-fs | 4.2.12 | BlueOak-1.0.0 |
| http-proxy-agent | 7.0.2 | MIT |
| https-proxy-agent | 7.0.6 | MIT |
| ieee754 | 1.2.1 | BSD-3-Clause |
| import-fresh | 3.3.1 | MIT |
| inherits | 2.0.4 | ISC |
| ip-address | 10.7.7 | MIT |
| is-arrayish | 0.2.1 | MIT |
| is-fullwidth-code-point | 3.0.0 | MIT |
| is-stream | 2.0.1 | MIT |
| isarray | 1.0.0 | MIT |
| isexe | 2.0.0 | ISC |
| jackspeak | 3.4.3 | BlueOak-1.0.0 |
| js-tokens | 4.0.0 | MIT |
| js-yaml | 4.3.2 | MIT |
| json-parse-even-better-errors | 2.3.1 | MIT |
| jsonfile | 6.2.1 | MIT |
| lazystream | 1.0.1 | MIT |
| lines-and-columns | 1.2.4 | MIT |
| lodash | 4.18.1 | MIT |
| lru-cache | 10.4.3 | ISC |
| lru-cache | 7.18.3 | ISC |
| mime | 3.0.0 | MIT |
| minimatch | 5.1.9 | ISC |
| minimatch | 9.0.9 | ISC |
| minipass | 7.1.3 | BlueOak-1.0.0 |
| mitt | 3.0.1 | MIT |
| ms | 2.1.3 | MIT |
| netmask | 2.1.2 | MIT |
| node-fetch | 2.7.0 | MIT |
| node-int64 | 0.4.0 | MIT |
| node-webpmux | 3.2.1 | LGPL-3.0-or-later |
| normalize-path | 3.0.0 | MIT |
| once | 1.4.0 | ISC |
| pac-proxy-agent | 7.2.0 | MIT |
| pac-resolver | 7.0.1 | MIT |
| package-json-from-dist | 1.0.1 | BlueOak-1.0.0 |
| parent-module | 1.0.1 | MIT |
| parse-json | 5.2.0 | MIT |
| path-key | 3.1.1 | MIT |
| path-scurry | 1.11.1 | BlueOak-1.0.0 |
| pend | 1.2.0 | MIT |
| picocolors | 1.1.1 | ISC |
| process | 0.11.10 | MIT |
| process-nextick-args | 2.0.1 | MIT |
| progress | 2.0.3 | MIT |
| proxy-agent | 6.5.0 | MIT |
| proxy-from-env | 1.1.0 | MIT |
| pump | 3.0.4 | MIT |
| puppeteer | 24.38.0 | Apache-2.0 |
| puppeteer-core | 24.38.0 | Apache-2.0 |
| readable-stream | 2.3.8 | MIT |
| readable-stream | 4.8.0 | MIT |
| readdir-glob | 1.1.3 | Apache-2.0 |
| require-directory | 2.1.1 | MIT |
| resolve-from | 4.0.0 | MIT |
| safe-buffer | 5.1.2 | MIT |
| safe-buffer | 5.2.1 | MIT |
| semver | 7.8.6 | ISC |
| shebang-command | 2.0.0 | MIT |
| shebang-regex | 3.0.0 | MIT |
| signal-exit | 4.1.0 | ISC |
| smart-buffer | 4.2.0 | MIT |
| socks | 2.8.11 | MIT |
| socks-proxy-agent | 8.0.5 | MIT |
| source-map | 0.6.1 | BSD-3-Clause |
| streamx | 2.28.1 | MIT |
| string-width | 4.2.3 | MIT |
| string-width | 5.1.2 | MIT |
| string-width-cjs | 4.2.3 | MIT |
| string_decoder | 1.1.1 | MIT |
| string_decoder | 1.4.0 | MIT |
| strip-ansi | 6.0.1 | MIT |
| strip-ansi | 7.2.0 | MIT |
| strip-ansi-cjs | 6.0.1 | MIT |
| tar-fs | 3.1.4 | MIT |
| tar-stream | 3.3.0 | MIT |
| teex | 1.0.1 | MIT |
| text-decoder | 1.2.7 | Apache-2.0 |
| tr46 | 0.0.3 | MIT |
| tslib | 2.9.1 | 0BSD |
| typed-query-selector | 2.12.4 | MIT |
| typescript | 5.9.3 | Apache-2.0 |
| undici-types | 6.21.0 | MIT |
| universalify | 2.0.1 | MIT |
| unzipper | 0.12.3 | MIT |
| util-deprecate | 1.0.2 | MIT |
| webdriver-bidi-protocol | 0.4.1 | Apache-2.0 |
| webidl-conversions | 3.0.1 | BSD-2-Clause |
| whatsapp-web.js | 1.34.8 | Apache-2.0 |
| whatwg-url | 5.0.0 | MIT |
| which | 1.3.1 | ISC |
| which | 2.0.2 | ISC |
| wrap-ansi | 7.0.0 | MIT |
| wrap-ansi | 8.1.0 | MIT |
| wrap-ansi-cjs | 7.0.0 | MIT |
| wrappy | 1.0.2 | ISC |
| ws | 8.23.1 | MIT |
| y18n | 5.0.8 | ISC |
| yargs | 17.7.3 | MIT |
| yargs-parser | 21.1.1 | ISC |
| yauzl | 2.10.0 | MIT |
| zip-stream | 6.0.1 | MIT |
| zod | 3.25.76 | MIT |
