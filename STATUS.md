# STATUS — verified vs needs-credentials (2026-12-26)
VERIFIED LOCALLY (14/14 pytest + live server smoke + UI screenshot):
auth/JWT, admin guard, encrypted BYOK (no key leak in API), provider registry
honesty (NOT_CONFIGURED/NOT_IMPLEMENTED, quota Unknown), free-first routing
(no free video -> exact 409 message), manual paid gate, mocked LLM enhance,
mocked fal video submit->PROCESSING->cancel, projects, upload, real FFmpeg
merge of 2 clips + authenticated download, honest empty trends, dashboard.
NEEDS YOUR KEYS TO VERIFY LIVE: every provider adapter (20 implemented).
Free start: Groq / OpenRouter :free / Gemini / NVIDIA NIM LLM keys.
Video (paid credits): fal.ai, Replicate, Runway ($10 min), Luma, MiniMax, xAI.
NOT IMPLEMENTED (interface only, shown honestly): Kling direct, Gemini Video,
Seedance, Cloudflare, Anthropic, Hugging Face SDK route, Stability (retired),
Luma Agents API, OpenRouter /videos+/images, Next.js frontend (scaffold only),
Redis/Celery queue + object storage (media files still on server disk /tmp on Vercel).
SUPABASE UPGRADE (2026-12-26, code done, needs env to go live): DATABASE_URL ->
Supabase Postgres for all tables (psycopg, pooler-safe), Google login via
Supabase Auth (frontend OAuth + backend token verify/upsert, email fallback),
premium UI reskin, provider search/filter/free badges/Get-key links.
Verified: 14/14 pytest incl. mocked Supabase token path + auth/config (no
service-role leak); live Google/Postgres need the real Supabase project env.
