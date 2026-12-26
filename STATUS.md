# STATUS — verified vs needs-credentials (2026-12-26)
VERIFIED LOCALLY (11/11 pytest + live server smoke + UI screenshot):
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
Postgres/Redis/Supabase production wiring (schema+docs provided, SQLite local).
