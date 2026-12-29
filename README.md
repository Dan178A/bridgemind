<p align="center">
  <img src="./assets/banner.svg" alt="BridgeMind Banner" width="100%" />
</p>

<p align="center">
  <a href="https://github.com/Dan178A/bridgemind/actions/workflows/ci.yml"><img src="https://github.com/Dan178A/bridgemind/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <a href="./LICENSE"><img src="https://img.shields.io/badge/license-MIT-22D3EE?style=flat-square" alt="MIT License" /></a>
  <img src="https://img.shields.io/badge/FastAPI-Python_3.12-22D3EE?style=flat-square&logo=fastapi&logoColor=0A0907" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Qdrant-Vector_RAG-0D161A?style=flat-square&logo=qdrant&logoColor=22D3EE" alt="Qdrant" />
  <img src="https://img.shields.io/badge/PostgreSQL_17-RLS_%2B_RPC-0D161A?style=flat-square&logo=postgresql&logoColor=22D3EE" alt="Postgres" />
  <img src="https://img.shields.io/badge/React_19-Widget-0D161A?style=flat-square&logo=react&logoColor=22D3EE" alt="React" />
</p>

<p align="center"><strong>The LLM never writes free SQL.</strong> Natural-language questions become whitelisted PostgreSQL RPC calls under forced RLS, or document snippets with page-level citations from Qdrant.</p>

<p align="center"><a href="README.es.md">Español</a></p>

---

## What is BridgeMind?

Companies want to ask their databases and internal manuals questions in plain language, but letting an LLM write arbitrary SQL opens the door to prompt injection, schema hallucinations and cross-tenant data leaks.

**BridgeMind** is a *router of intents*: it separates documentary questions (RAG in Qdrant with verifiable page citations) from structured queries, which run **only through pre-authorised RPC functions** in PostgreSQL under the caller's session context. Structured queries never contain model-written SQL: the planner picks an intent and, at most, typed arguments validated server-side against a closed whitelist.

> **What is real today.** This release ships a fully deterministic core: a lexical intent router, feature-hash embeddings (256-d, no model download) and extractive narration. There is **no external LLM required or bundled**. That is a feature — reproducible tests, zero inference cost, works offline — and the whitelist dispatcher is the boundary where an optional LLM planner plugs in later (see [Roadmap](#roadmap)).

## Why BridgeMind?

| | Typical text-to-SQL agent | BridgeMind |
| --- | --- | --- |
| LLM generates SQL | Yes — prompt injection can reach the database | **No** — only whitelisted `assistant.rpc_*` functions, bound parameters |
| Tenant isolation | Whatever the prompt or ORM does | **Forced RLS** keyed on the token's `org_id`, `set_config(..., is_local)` per transaction |
| Document answers | Free-form, sources optional | **Page-level citations** (`document_id` + exact page) with a relevance floor |
| Works without an LLM / offline | No | **Yes** — deterministic by default |
| Identity from request body | Often accepted | **Rejected with 422**; identity only from the signed session token |

## Architecture

```mermaid
flowchart TD
  W[React 19 widget] -->|POST /v1/chat + Bearer token| API[FastAPI]
  API --> AUTH[Session identity from HS256 token]
  AUTH --> RTR{Intent router\ndirect · clarify · rag · rpc_query}
  RTR -->|direct / clarify| API
  RTR -->|rag| Q[(Qdrant\norg_id filter + min score)]
  RTR -->|rpc_query| DISP[RPC dispatcher\nclosed whitelist + strict Pydantic]
  DISP -->|set_config local\none transaction per call| PG[(PostgreSQL 17\nFORCE RLS + assistant.rpc_*)]
  Q --> SYN[Extractive narration\ncitations: document_id + page]
  PG --> SYN
  SYN --> W
```

More detail in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

### Capabilities

- **Deterministic router** (`direct | clarify | rag | rpc_query`), no network or external model; mixed data + document questions ask for clarification.
- **Zero free SQL:** every structured query goes through `app/rpc_dispatcher.py` — closed whitelist, function name used only as a dictionary key, strict Pydantic arguments (`extra="forbid"`).
- **Server-side identity:** `user_id` and `org_id` come only from the signed token (HS256, `SESSION_SECRET`); request bodies reject those fields with `422`.
- **Connection isolation:** each RPC call runs in its own transaction with `set_config(..., is_local => true)` and `statement_timeout`; context never leaks across concurrent pool users.
- **Real RLS on PostgreSQL 17:** `ops.work_order` with `ENABLE` + `FORCE ROW LEVEL SECURITY`, policy on `app.current_org_id`, `bridge_app` role with `NOSUPERUSER NOBYPASSRLS` and minimal grants.
- **RAG with verifiable citations:** page-preserving ingestion, payload with `org_id` + `document_id` + `page`, tenant-scoped point IDs, relevance floor, stale-chunk cleanup on re-ingest.
- **Deterministic embeddings** by feature hashing (256-d, L2-normalised); no model download.
- **React 19 embeddable widget:** history, mode badge, clickable/static citations, metric cards, retry on failure, `conversation_id`, live-log accessibility.

---

## Quickstart

Requirements: Docker, Python 3.12+, [uv](https://docs.astral.sh/uv/), Node 24 and pnpm 9.

### One command (recommended)

```bash
# bash / WSL / macOS / Linux
bash scripts/demo.sh

# Windows PowerShell
.\scripts\demo.ps1
```

The script copies `.env.example` to `.env` (development values that work as-is), brings up PostgreSQL 17, Qdrant and the API in containers, issues a session token for the demo organisation, ingests a sample manual and starts the widget at <http://localhost:3105>.

Try these prompts in the widget:

- `¿Cuántas órdenes hay por estado?` → mode **Datos**, metric cards
- `Lista las últimas 5 órdenes abiertas` → mode **Datos**, list
- `¿Qué dice el manual sobre el panel eléctrico?` → mode **Documentos**, citation `manual-bomba · p. 2`
- `Necesito información` → mode **Aclaración**

### Manual steps

```bash
# 1. Local configuration (development values work out of the box)
cp .env.example .env

# 2. Start PostgreSQL 17, Qdrant and the API (loopback ports 5433, 6333, 8185)
docker compose up -d --build --wait

# 3. API dependencies, role and schema (idempotent)
cd app
uv sync
uv run python -m db_bootstrap

# 4. Issue a session token for a demo organisation
uv run python -m cli issue-token --user ana@example.test \
  --org 11111111-1111-4111-8111-111111111111

# 5. Ingest the sample manual (for RAG demos)
curl -s http://localhost:8185/v1/documents \
  -H "Authorization: Bearer <token>" \
  -H "Content-Type: application/json" \
  -d '{"document_id":"manual-bomba","pages":[{"page":1,"text":"Manual de mantenimiento de la bomba de agua. La revisión mensual del filtro evita paradas no planificadas."},{"page":2,"text":"Procedimiento de seguridad del panel eléctrico. Antes de abrir el panel, desconecta la alimentación y verifica la ausencia de tensión."}]}'

# 6. Start the widget (in another terminal, from the repo root)
cd widget
pnpm install
VITE_API_BASE_URL=http://localhost:8185 VITE_SESSION_TOKEN="<token>" pnpm dev
# PowerShell: create widget/.env.local with those two lines, then `pnpm dev`
```

Widget demo: <http://localhost:3105>. Interactive API docs: <http://localhost:8185/docs>.

> To run the API on the host instead of a container: `docker compose up -d postgres qdrant`, then `cd app && uv run uvicorn main:app --port 8185`. The `.env` defaults already point to `localhost:5433` / `localhost:6333`.
>
> Init scripts in `docker/postgres-init/` only run on an empty volume. After changing `sql/*.sql`, run `cd app && uv run python -m db_bootstrap` or `docker compose down -v && docker compose up -d`.

---

## API

All `/v1` routes require `Authorization: Bearer <token>`. Without a valid `SESSION_SECRET` they fail closed with `503`.

| Method | Route | Description |
| --- | --- | --- |
| `GET` | `/health` | Status and configured components (`session`, `database`, `qdrant`). |
| `POST` | `/v1/chat` | `{ "message": "...", "conversation_id"?: "..." }` → `{ mode, reply, citations, metrics, conversation_id }`. |
| `POST` | `/v1/documents` | Page ingestion: `{ document_id, pages: [{ page, text }] }`. |
| `POST` | `/v1/documents/pdf` | Multipart ingestion (`file`, `document_id`) with PDF text extraction. |

Example structured query:

```bash
curl -s http://localhost:8185/v1/chat \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"message":"¿Cuántas órdenes hay por estado?"}' | python -m json.tool
```

```json
{
  "mode": "rpc_query",
  "reply": "Hay 3 órdenes abiertas, 1 orden en curso y 2 órdenes cerradas.",
  "citations": [],
  "metrics": [
    { "label": "Abiertas", "value": "3", "detail": null },
    { "label": "En curso", "value": "1", "detail": null },
    { "label": "Cerradas", "value": "2", "detail": null }
  ],
  "conversation_id": null
}
```

A documentary question (`"¿Qué dice el manual sobre el panel eléctrico?"`) returns `mode: "rag"` and `citations` with `document_id`, `page`, `score` and `snippet`.

### Router modes

| Mode | When | Response |
| --- | --- | --- |
| `direct` | Greetings, help, courtesies | Fixed service reply. |
| `clarify` | Ambiguity, too-short message or mixed data + documents | Clarifying question with options. |
| `rpc_query` | Counts, summaries, lists of work orders | Whitelisted `assistant.rpc_*` function. |
| `rag` | Manuals, policies, procedures, documents | Qdrant snippets with page citations. |

---

## Security model

1. **Closed whitelist:** only `rpc_health_summary`, `rpc_summary_by_status` and `rpc_list_work_orders`. Any other name is rejected before a connection is opened.
2. **No client identity:** `ChatRequest` and `DocumentIngestRequest` reject extra fields; `user_id`/`org_id` are injected from the verified token.
3. **Transactional context:** every call runs `SELECT set_config('app.current_org_id', ..., true)` and `statement_timeout` inside its own transaction.
4. **Forced RLS:** without session context the comparison against `NULL` hides every row; `bridge_app` cannot bypass RLS or write to `ops.work_order`.
5. **Filtered RAG:** `KnowledgeBase.search` requires `org_id` and applies an obligatory `Filter`; point IDs include `org_id`; results below `MIN_SEARCH_SCORE` (0.3) are discarded; payload `org_id` is re-checked after retrieval.
6. **Bounded ingestion:** JSON and PDF ingestion enforce page, per-page and total character caps; request bodies above the limit get `413` before parsing; PDFs must start with `%PDF-` and are parsed off the event loop.
7. **Tokens:** HS256 with a `SESSION_SECRET` of at least 32 characters; configurable TTL; required claims (`exp`, `nbf`, `sub`, `org_id`). Placeholder `CHANGE_ME` values are rejected at startup.
8. **Local ports:** `docker-compose.yml` binds PostgreSQL, Qdrant and the API to `127.0.0.1` only.

---

## Demo data

`sql/002_seed_demo.sql` creates two fictional organisations with different work-order distributions:

| Organisation | UUID | Open | In progress | Closed |
| --- | --- | --- | --- | --- |
| Alfa | `11111111-1111-4111-8111-111111111111` | 3 | 1 | 2 |
| Beta | `22222222-2222-4222-8222-222222222222` | 2 | 2 | 1 |

Use them to verify RLS and RAG isolation at a glance.

---

## Tests & quality

```bash
cd app

# Lint, format and typecheck
uv run ruff check .
uv run ruff format --check .
uv run pyright

# Unit tests (integration tests skip visibly without the variables below)
uv run pytest -ra

# Integration tests against real PostgreSQL 17 and Qdrant
export BRIDEMIND_TEST_ADMIN_URL="postgresql://bridge_owner:<POSTGRES_PASSWORD>@localhost:5433/bridgemind"
export BRIDEMIND_TEST_APP_URL="postgresql://bridge_app:<DB_PASSWORD>@localhost:5433/bridgemind"
export QDRANT_URL="http://localhost:6333"
uv run pytest -ra
```

> `pytest` reads only process environment variables, not the root `.env`; export them in your shell (PowerShell: `$env:BRIDEMIND_TEST_ADMIN_URL="..."`) or run the demo script first and use the values from `.env`.

The suite covers, among others: router classification (including `clarify`, "últimas N órdenes" and multi-status summaries), unknown functions, extra arguments, wrong types, rejected injection, identity impossible from the body, RLS isolation between Alfa and Beta, leak-free pool concurrency, RAG isolation per organisation, cross-tenant same-`document_id` safety, stale-chunk cleanup on re-ingest, relevance floor, citations with document and page, and PDF extraction.

```bash
cd widget
pnpm lint
pnpm typecheck
pnpm test
pnpm build
```

### Continuous integration

`.github/workflows/ci.yml` defines two jobs on `ubuntu-latest`:

- **api:** `uv sync --frozen`, `ruff`, `pyright` and `pytest` with `postgres:17-alpine` and `qdrant/qdrant:v1.21.0` services; creates `bridge_app` and applies `sql/*.sql` before tests.
- **widget:** `pnpm install --frozen-lockfile`, lint, typecheck, tests and build.

---

## Configuration

All variables are read from `.env` or the environment. `.env.example` ships with working **development** values; replace them in any shared or production deployment.

| Variable | Description |
| --- | --- |
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`, `POSTGRES_PORT` | PostgreSQL container credentials and host port (5433). |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` | API connection with the `bridge_app` role. `DB_PASSWORD` must match `POSTGRES_PASSWORD`'s counterpart used by compose. |
| `DB_URL` | Full connection string; takes priority over the five variables above. |
| `QDRANT_URL`, `QDRANT_API_KEY`, `QDRANT_COLLECTION`, `QDRANT_PORT` | Qdrant endpoint (6333); empty `QDRANT_URL` disables RAG. |
| `SESSION_SECRET` | HS256 secret, at least 32 characters. Without it, `/v1` returns `503`; a short or `CHANGE_ME` value fails startup. |
| `SESSION_TTL_HOURS` | Lifetime of tokens issued by `python -m cli issue-token`. |
| `CORS_ALLOW_ORIGINS` | Widget origins separated by commas (empty = no CORS). |
| `BRIDGE_APP_PASSWORD`, `POSTGRES_HOST`, `BRIDEMIND_ADMIN_URL` | Optional overrides read by `python -m db_bootstrap`. |
| `BRIDEMIND_TEST_ADMIN_URL`, `BRIDEMIND_TEST_APP_URL` | Integration tests only: admin and application role URLs. |
| `VITE_API_BASE_URL`, `VITE_SESSION_TOKEN` | Widget (`widget/.env.local` or process env; Vite does not read the root `.env`). |

---

## Assumptions & limitations

- The router and narration are **deterministic and extractive**: no AI provider or network dependency. RAG replies quote literal fragments; an optional LLM planner is on the roadmap.
- Embeddings are lexical *feature hashing*, not semantic: they demonstrate the full flow without downloading a model; a real deployment can swap in an embedding model behind the same contract.
- PDF extraction reads embedded text; it does not OCR scanned documents.
- Session token issuance is the job of a trusted issuer (`python -m cli` or a session service); the project does not include user registration or an identity provider.
- Session tokens cannot be revoked individually; use short TTLs in production and terminate TLS in front of the API.
- The Qdrant collection is created lazily on the first ingest or search.

---

## Roadmap

- [ ] Optional LLM planner (`IntentPlanner`: OpenAI / Anthropic / Ollama) returning only `{mode, function, arguments}` validated by the same dispatcher
- [ ] Prompt-injection test suite / benchmark against a naive text-to-SQL baseline
- [ ] Semantic embeddings behind the existing `KnowledgeBase` contract
- [ ] English router rules and widget i18n props
- [ ] More whitelisted RPC functions and a second demo table
- [ ] Audit log for RPC/RAG access
- [ ] Hosted demo and npm package for the widget

Have an idea? Open a [discussion](https://github.com/Dan178A/bridgemind/discussions) or an issue — good first issues are labelled `good first issue`.

---

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md). Security issues: follow [SECURITY.md](SECURITY.md) (private reporting, not public issues).

## License

[MIT](LICENSE)
