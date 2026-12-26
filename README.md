# NEXORA AI STUDIO
One platform. Multiple AI providers. One unified creative workflow.

Multi-provider AI video/image/voice studio with BYOK (bring your own key),
free-first routing, async generation queue, projects/storyboard, FFmpeg editor
merge, YouTube trending explorer, usage tracking and admin.

## Honest status (v1, 2026-12-26)
- **Implemented + tested locally:** auth, encrypted BYOK storage, provider registry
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

## Stack note
v1 ships FastAPI + SQLite (zero-setup local) serving the studio UI, with a
Postgres schema (`backend/app/database/postgres_schema.sql`) and a Next.js
scaffold (`frontend-next/`) for the production migration in docs/DEPLOYMENT.md.
SQLite is a local-dev choice, not a production claim.
