# Deployment
Local: see README. Production path: frontend Next.js on Vercel; FastAPI backend on
a Python host with persistent disk/worker (Render/Railway/Fly); PostgreSQL on
Supabase (run postgres_schema.sql, enable RLS); Redis+Celery for queue; Cloudflare
R2/Supabase Storage for media; FFmpeg on backend host (long merges need worker
timeouts — free tiers may not allow this; verify current limits before choosing).
Set JWT_SECRET, ENCRYPTION_SECRET, ADMIN_EMAIL, CORS_ORIGINS in host env only.
Never put provider keys in frontend env. Rotate any key ever pasted in chat.


## Supabase (DB + Google login) on Vercel
Set these env vars on the Vercel project (Production), then redeploy:
`DATABASE_URL` (Supabase pooler URI, transaction mode), `SUPABASE_URL`,
`SUPABASE_ANON_KEY` (publishable), `SUPABASE_SERVICE_ROLE_KEY` (server-only,
optional), plus existing `JWT_SECRET`, `ENCRYPTION_SECRET`, `ADMIN_EMAIL`.
In Supabase: Authentication > Providers > Google = enable with a Google
Cloud OAuth client (authorized redirect URI:
`https://<project-ref>.supabase.co/auth/v1/callback`); Authentication >
URL Configuration: Site URL = your production origin, add it to Redirect URLs.
Tables auto-create on first boot; enable RLS (default-deny, no anon policies)
on app tables — the backend's DATABASE_URL connection bypasses RLS by design.
Verify: `GET /api/v1/health` -> `db: "supabase-postgres"`, `google_login: true`;
`GET /api/v1/auth/config` -> `google_enabled: true` (anon key only).
