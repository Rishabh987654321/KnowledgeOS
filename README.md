# KnowledgeOS

Organizations upload documents and ask questions. Answers come with citations you can check, and use only evidence the person asking is allowed to see.

**Status:** phase 10 of 10 (release as a free demo, by invitation). Upload PDF, Word, Excel, text and Markdown files, then ask about them in AI Chat. Answers appear as they are written, with citations that open the passage they came from. See [docs/Phases.md](docs/Phases.md).

## Run it

You need Docker (running), [uv](https://docs.astral.sh/uv/), and Node.js 22.19 or newer.

```
make setup    # once: installs everything and creates .env with random local passwords
              # then fill in the Supabase values in .env (free project, used only for login)
              # and the Cloudflare and Groq values (free plans, for search and answers)
make dev      # starts the database, file storage, API, worker and web app
```

So that people can delete their login, run `scripts/supabase_delete_account.sql` once in Supabase (SQL Editor).

- Web: http://localhost:3000
- API docs: http://localhost:8000/api/v1/docs

Ctrl-C stops the web app, API and worker. The database and file storage keep running; stop them with `docker compose stop`.

## Commands

| Command | What it does |
|---|---|
| `make check` | Lint, types and tests. Run before finishing a task |
| `make ask Q="..."` | Ask a question about your uploaded documents, as one of your users. Add `EMAIL=...` if there are several |
| `make eval` | Measure search quality with the real models. `make eval-answers` measures answers, `make eval-injection` tries documents that attack the model |
| `make eval-experiments` | Compare other ways to search on the same questions |
| `make dev-traces` | Like `make dev`, and shows where the time goes at http://localhost:16686 |
| `make load` | 60 people at once, with made-up models |
| `make backup` | Save the database and all documents in `backups/`. Keep it private |
| `make messages` | Read messages from the contact form. `DELETE=<id>` removes one |
| `make restore FROM=... DATABASE=... BUCKET=...` | Restore a backup into a new database and bucket |
| `make audit` | Known vulnerabilities and licences of every package. Asks osv.dev |
| `make test-e2e` | Browser tests, with their own servers and a fake login service |
| `make api-types` | Regenerate the web app's types after changing the API |
| `make migrate` | Apply database migrations |
| `make format` | Fix Python formatting |
| `make hosted-roles`, `make hosted-migrate` | Prepare and update the database of the hosted demo |
| `make cf-build` | Build the web app for Cloudflare Workers |

Tests use a separate `knowledgeos_test` database and storage bucket, and need no network or keys.

Database passwords are set when the database volume is first created. If you delete `.env`, the new passwords won't match. `docker compose down -v` resets this, and **deletes all local data**.

## Layout

- `apps/web`: Next.js. The browser only calls `/api/v1/*` here, which is proxied to the API
- `apps/api`: FastAPI and Alembic migrations
- `apps/worker`: background jobs
- `packages/common`, `packages/db`, `packages/rag`: shared Python code

Design and rules are in [docs/](docs/).
