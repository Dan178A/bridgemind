# Changelog

All notable changes to this project are documented in this file. The format
is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this
project adheres to [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.4.0] - 2026-12-29

### Security

- Qdrant point IDs now include `org_id`; two organizations using the same
  `document_id` can no longer overwrite each other's chunks.
- Re-ingesting a shorter document removes stale chunks from removed pages.
- Searches below `MIN_SEARCH_SCORE` (0.3) and zero-vector queries no longer
  produce citations; payload `org_id` is re-checked after retrieval.
- PostgreSQL, Qdrant and the API in `docker-compose.yml` bind to
  `127.0.0.1` only.
- Startup rejects credentials that still contain `CHANGE_ME`.
- PDF ingestion validates `%PDF-` magic bytes, runs outside the event loop
  and enforces the same page/character limits as JSON ingestion; request
  bodies above the limit are rejected with `413` before parsing.

### Added

- `docker compose up` now also builds and runs the API (`app/Dockerfile`,
  `api` service); `scripts/demo.sh` / `scripts/demo.ps1` run the full demo.
- `LICENSE` (MIT), `SECURITY.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`,
  issue/PR templates, Dependabot and `docs/ARCHITECTURE.md`.

### Fixed

- Widget auto-scrolls to the newest message, exposes the transcript as a live
  log for screen readers, sends and reuses `conversation_id`, keeps failed
  messages with a Retry button, renders citations non-interactively when no
  `onCitationClick` is given, and scopes `box-sizing`/focus styles.
- Spanish singular/plural in narration (`1 orden cerrada`).
- Router accepts "últimas N órdenes" and does not focus a single status when
  several are mentioned.

### Changed

- Bumped API and widget versions to 0.4.0.

## [0.3.0] - 2026-12-10

### Added

- Deterministic intent router (`direct | clarify | rag | rpc_query`).
- Whitelisted RPC dispatcher with strict Pydantic arguments and per-call
  transaction isolation (`set_config(..., is_local => true)`).
- PostgreSQL 17 schema with forced RLS, minimal `bridge_app` role and three
  `assistant.rpc_*` functions.
- Qdrant knowledge base with page-level chunking, deterministic feature-hash
  embeddings and verifiable citations.
- React 19 embeddable widget with mode badges, clickable citations and metric
  cards.
- CI pipeline with PostgreSQL 17 and Qdrant services.

## [0.2.0] - 2026-12-09

### Added

- Session identity verified from HS256 bearer tokens; missing
  `SESSION_SECRET` fails closed with `503`.
- Integration test suite covering RLS isolation, pool concurrency and RAG
  citations.

## [0.1.0] - 2026-12-05

### Added

- Initial scaffold: FastAPI app, SQL schema, Docker Compose (PostgreSQL 17 +
  Qdrant), project README and visual banner.
