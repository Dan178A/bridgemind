# Contributing to BridgeMind

Thanks for taking the time to contribute! Issues and pull requests are
welcome. For security problems, follow [SECURITY.md](SECURITY.md) instead of
opening a public issue.

## Development setup

Requirements: Docker, Python 3.12+, [uv](https://docs.astral.sh/uv/), Node 24
and pnpm 9.

```bash
git clone https://github.com/Dan178A/bridgemind.git
cd bridgemind
cp .env.example .env
./scripts/demo.sh          # bash; on Windows: .\scripts\demo.ps1
```

The demo script brings up PostgreSQL 17, Qdrant and the API in containers,
issues a session token, ingests a sample manual and starts the widget at
<http://localhost:3105>. For the manual walkthrough see the
[README](README.md#quickstart).

## Checks before opening a PR

```bash
# API
cd app
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv run pytest -ra

# Widget
cd ../widget
pnpm lint
pnpm typecheck
pnpm test
pnpm build
```

Integration tests run when `BRIDEMIND_TEST_ADMIN_URL`,
`BRIDEMIND_TEST_APP_URL` and (optionally) `QDRANT_URL` are exported; CI runs
them against real PostgreSQL 17 and Qdrant.

## Adding a new RPC function (the safe path)

1. Write the function in `sql/001_rpc_whitelist.sql` (or a new migration):
   `SECURITY INVOKER`, `SET search_path = pg_catalog`, typed arguments, no
   `org_id`/SQL parameters, and `GRANT EXECUTE ... TO bridge_app`.
2. Register it in `WHITELIST` in `app/rpc_dispatcher.py` with a strict
   Pydantic arguments model (`extra="forbid"`, `strict=True`).
3. Add its narration in `app/narration.py`.
4. Add tests: whitelist validation, org isolation against real PostgreSQL and
   the narration output.

Never interpolate user input into SQL, never accept `user_id`/`org_id` from a
request body, and never bypass `RpcDispatcher`.

## Commit style

Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`, `chore:`), one
logical change per commit.
