## What does this PR do?

<!-- One or two sentences. Link related issues with "Closes #123". -->

## Checklist

- [ ] Tests added or updated (`cd app && uv run pytest -ra` / `cd widget && pnpm test`)
- [ ] `uv run ruff check . && uv run ruff format --check . && uv run pyright` is clean
- [ ] `pnpm lint && pnpm typecheck && pnpm build` is clean
- [ ] No SQL is built from user/model input; new RPC functions are in the whitelist
- [ ] No `user_id`/`org_id` is accepted from a request body
- [ ] Docs updated if behaviour, env vars or ports change
