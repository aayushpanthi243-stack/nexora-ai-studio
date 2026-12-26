# NEXORA AI STUDIO
One platform. Multiple AI providers. One unified creative workflow.

Multi-provider AI video/image/voice studio with BYOK (bring your own key),
free-first routing, async generation queue, projects/storyboard, FFmpeg editor
merge, YouTube trending explorer, usage tracking and admin.

## Honest status (v1, 2026-12-26)
- **Implemented + tested locally:** auth (email/password + Supabase Google), encrypted BYOK storage, provider registry
  (27 providers), orchestration/routing, generation queue worker, projects/scenes,
  uploads/media, FFmpeg merge, usage, admin, full studio UI (all 15 modules).
- **Implemented adapters (need YOUR key to verify live):** OpenRouter, Groq, Gemini,
  xAI (incl. video), Mistral, Cerebras, Together, Fireworks, DeepSeek, NVIDIA NIM,
  SambaNova, Qwen, OpenAI, fal.ai, Replicate, Runway, Luma (legacy), MiniMax,
  ElevenLabs, YouTube Data API.
- **Interface only (honestly NOT_IMPLEMENTED in UI):** Kling direct, Gemini Video/Veo,
  BytePlus/Seedance, Cloudflare Workers AI, Anthropic, Hugging Face (SDK-only route),
  Stability (image API retired 2026-12-10).
- **Free reality:** documented free API tiers exist mainly for LLM text
  (OpenRouter :free, Groq, Gemini limited models, NVIDIA prototyping) and YouTube
  quota. **No provider documents free API video generation.** Video uses your own
  credits and only when you tick "allow paid". Quota remaining is shown as
  "Unknown" — never invented.

## Run locally
```bash
cp .env.example .env   # set JWT_SECRET + ENCRYPTION_SECRET (+ ADMIN_EMAIL)
python3 -m venv .venv && .venv/bin/pip install -r backend/requirements.txt
set -a; source .env; set +a
.venv/bin/python run.py        # http://localhost:8000  (API docs at /docs)
```
Then register, open **Providers**, paste a free LLM key (Groq/OpenRouter/Gemini),
test it, and use Storyboard / Enhance. Add fal/Replicate/Runway/Luma/MiniMax/xAI
keys for video (paid credits, allow-paid toggle required).

## Tests
```bash
.venv/bin/python -m pytest backend/tests -q
```

## Database + Google login (Supabase)
- Set `DATABASE_URL` (Supabase Postgres pooler URI) and all app data —
  users, encrypted provider keys, projects, generations, media metadata,
  usage — lives in Supabase Postgres. Tables auto-create on boot
  (`backend/app/database/postgres_schema.sql` mirrors the schema).
  Unset = local SQLite (zero-setup dev/tests). `/api/v1/health` reports
  `db: supabase-postgres|sqlite` honestly.
- Set `SUPABASE_URL` + `SUPABASE_ANON_KEY` (publishable) and enable the
  Google provider in Supabase Auth (needs a Google Cloud OAuth client;
  add your site origin + `https://<project-ref>.supabase.co/auth/v1/callback`
  as authorized redirect). The login screen then shows **Continue with
  Google**; the backend verifies Supabase tokens at `/auth/v1/user` and
  upserts the local user (admin if email == `ADMIN_EMAIL`).
  Email/password login keeps working as fallback.
  `SUPABASE_SERVICE_ROLE_KEY` is server-only and never sent to the browser.

## Stack note
FastAPI serving the studio UI; Next.js scaffold (`frontend-next/`) remains
for a future migration. SQLite is a local-dev choice, not a production claim.
