# KnowledgeOS

Organizations upload documents and ask questions. Answers come with citations you can check, and use only evidence the person asking is allowed to see.

**Status:** phase 2 of 10 (identity). You can sign up, create an organization and manage a team. There is no document upload yet. See [docs/Phases.md](docs/Phases.md).

## Run it

You need Docker (running), [uv](https://docs.astral.sh/uv/), and Node.js 22.19 or newer.

```
make setup    # once: installs everything and creates .env with random local passwords
              # then fill in the Supabase values in .env (free project, used only for login)
make dev      # starts the database, API, worker and web app
```

- Web: http://localhost:3000
- API docs: http://localhost:8000/api/v1/docs

Ctrl-C stops the web app, API and worker. The database keeps running; stop it with `docker compose stop`.

## Commands

| Command | What it does |
|---|---|
| `make check` | Lint, types and tests. Run before finishing a task |
| `make test-e2e` | Browser tests, with their own servers and a fake login service |
| `make api-types` | Regenerate the web app's types after changing the API |
| `make migrate` | Apply database migrations |
| `make format` | Fix Python formatting |
| `make cf-build` | Build the web app for Cloudflare Workers |

Tests use a separate `knowledgeos_test` database and need no network or keys.

Database passwords are set when the database volume is first created. If you delete `.env`, the new passwords won't match. `docker compose down -v` resets this, and **deletes all local data**.

## Layout

- `apps/web`: Next.js. The browser only calls `/api/v1/*` here, which is proxied to the API
- `apps/api`: FastAPI and Alembic migrations
- `apps/worker`: background jobs
- `packages/common`, `packages/db`, `packages/rag`: shared Python code

Design and rules are in [docs/](docs/) and [CLAUDE.md](CLAUDE.md).
