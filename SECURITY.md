# Security Policy

## Supported versions

| Version | Supported |
| ------- | --------- |
| 0.3.x   | ✅        |

## Reporting a vulnerability

Please do **not** open a public issue for security problems. Use GitHub's
private vulnerability reporting: **Security → Advisories → Report a
vulnerability** on this repository.

Include a description, reproduction steps and the potential impact. You can
expect an acknowledgement within 72 hours.

## Threat model (summary)

- **The client never supplies identity.** `user_id` and `org_id` come only
  from the signed session token (`Authorization: Bearer <token>`, HS256,
  `SESSION_SECRET`). Request bodies reject extra fields with `422`.
- **The model never writes SQL.** Structured queries are dispatched through
  `app/rpc_dispatcher.py`, which only accepts names from an immutable
  whitelist and validates arguments with strict Pydantic models before binding
  them as SQL parameters.
- **Tenant isolation in PostgreSQL.** `ops.work_order` has `ENABLE` + `FORCE`
  row-level security keyed on `app.current_org_id`, which the dispatcher sets
  with `set_config(..., is_local => true)` inside a dedicated transaction.
  `bridge_app` has no `SUPERUSER`, `BYPASSRLS`, `CREATEDB`, `CREATEROLE` or
  write privileges.
- **Tenant isolation in Qdrant.** Point IDs include `org_id`, every search
  applies an obligatory `org_id` filter, and payloads from another
  organization are discarded as defense in depth. Searches below
  `MIN_SEARCH_SCORE` are not returned as citations.
- **Ingestion is bounded.** JSON and PDF ingestion enforce page, per-page and
  total character limits; PDFs must start with `%PDF-` and are parsed in a
  worker thread (not the event loop).

## Deployment notes

- The bundled `docker-compose.yml` binds PostgreSQL and Qdrant to
  `127.0.0.1` only. Do not publish those ports on untrusted networks; if you
  must expose Qdrant, set `QDRANT_API_KEY` and enable
  `QDRANT__SERVICE__API_KEY` in the `qdrant` service.
- Replace every development credential from `.env.example` before deploying.
  Startup rejects values that still contain `CHANGE_ME`.
- Terminate TLS in front of the API: bearer tokens must never travel over
  plain HTTP outside localhost.
- Session tokens have a configurable TTL (`SESSION_TTL_HOURS`, default 8 h).
  There is no revocation list; use short TTLs for production.
