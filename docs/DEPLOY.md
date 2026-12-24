# Deploying Folio

Target: **Modal** (CPU only) for the web app and the worker, **Supabase** for Postgres + pgvector, login and (optionally) file storage.
Nothing here spends money on AI: no LLM key is given to the deployed app, so every document goes through the free path
(text layer, RapidOCR, label rules, keyword + local-embedding search).

```
 Supabase project ─┬─ Postgres 16 + pgvector   ◀── DATABASE_URL (session pooler, port 5432)
                   ├─ Auth (email + password)   ◀── SUPABASE_URL + SUPABASE_ANON_KEY (public)
                   └─ Storage bucket "folio"    ◀── SUPABASE_SERVICE_KEY (secret, server only)
 Modal app "folio" ─┬─ web          https://<workspace>--folio.modal.run   (FastAPI + React build)
                    ├─ process_job  spawned per upload
                    ├─ sweep        every 2 minutes (lost or failed jobs)
                    └─ migrate      run by hand: alembic upgrade head
```

## 1. Supabase (once)

1. Create a project (a new one keeps Folio's data and RLS demo separate).
2. Database → Extensions: enable `vector`.
3. Storage: create a **private** bucket named `folio` (only needed with `STORAGE_BACKEND=supabase`).
4. Auth → URL configuration: set the Site URL to the Modal web URL, and add `<url>/reset` to the redirect URLs
   (used by "forgot password").
5. Copy: the session-pooler connection string, the project URL, the anon (publishable) key, the service-role key.
   If the project still signs tokens with the legacy HS256 secret, copy the JWT secret too.

`DATABASE_URL` must use the psycopg driver: `postgresql+psycopg://postgres.<ref>:<password>@<pooler-host>:5432/postgres`.

## 2. Modal secret (once)

```bash
modal secret create folio-app \
  DATABASE_URL='postgresql+psycopg://...' \
  SUPABASE_URL='https://<ref>.supabase.co' \
  SUPABASE_ANON_KEY='...' \
  SUPABASE_SERVICE_KEY='...' \
  SIGNING_SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')" \
  STORAGE_BACKEND=supabase \
  PUBLIC_URL='https://<workspace>--folio.modal.run' \
  ALLOWED_EMAILS='you@example.com'
```

Optional keys: `SUPABASE_JWT_SECRET` (legacy HS256 projects only). `ALLOWED_EMAILS` empty = anyone who signs up may
create an organisation. Leave out `STORAGE_BACKEND` to keep originals on the Modal volume `folio-data` instead.

## 3. Build, migrate, deploy

```bash
cd frontend && npm ci && npm run build && cd ..   # writes backend/static, which the image includes
modal run modal_app.py::migrate                   # creates the tables, the folio_app role and the RLS policies
modal deploy modal_app.py
```

Check: `curl https://<workspace>--folio.modal.run/v1/health` returns `{"status": "ok", "database": true, ...}`.
Then sign up in the browser, create an organisation, and upload a PDF.

## 4. Rolling forward

Every deploy is the same three commands. Migrations are additive; run `migrate` before `deploy` when
`backend/migrations/versions/` changed. Roll back the code with `modal app rollback folio`.

## Turning on paid providers (needs the owner's OK)

Paid readers stay off unless all three are true: the key is in the secret (`LLM_API_KEY`, `LLM_PROVIDER`, `VLM_PROVIDER`),
`LLM_MAX_COST_USD` is above 0 (a hard cap per container), and an admin switches the provider on for the org under
Settings → Providers. Set a credit limit on the provider account first.

## Other hosts

`Dockerfile` builds the same app as one container (`docker build -t folio . && docker run -p 8040:8040 -e DATABASE_URL=... folio`).
It runs migrations on start and uses `WORKER_MODE=inline` unless told otherwise.
