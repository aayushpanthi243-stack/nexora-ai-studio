# Deployment
Local: see README. Production path: frontend Next.js on Vercel; FastAPI backend on
a Python host with persistent disk/worker (Render/Railway/Fly); PostgreSQL on
Supabase (run postgres_schema.sql, enable RLS); Redis+Celery for queue; Cloudflare
R2/Supabase Storage for media; FFmpeg on backend host (long merges need worker
timeouts — free tiers may not allow this; verify current limits before choosing).
Set JWT_SECRET, ENCRYPTION_SECRET, ADMIN_EMAIL, CORS_ORIGINS in host env only.
Never put provider keys in frontend env. Rotate any key ever pasted in chat.
