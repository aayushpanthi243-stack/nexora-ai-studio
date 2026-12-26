# TRD — architecture
Frontend: studio SPA (v1, served by backend) + Next.js scaffold for production.
Backend: Python FastAPI. DB: SQLite local / PostgreSQL production (schema provided).
Auth: JWT HS256 + PBKDF2 password hashing; admin only via ADMIN_EMAIL env.
Credentials: Fernet-encrypted at rest, key derived from ENCRYPTION_SECRET; never
returned by API, never logged. Queue: in-process worker polling async providers
(fal/Replicate/Runway/Luma/MiniMax/xAI) every 6s, 60-min timeout; production:
Redis+Celery. Media: local storage + authenticated download; production: R2/Supabase
Storage with signed URLs. Editor: FFmpeg concat re-encode. Routing modes:
auto_free, best_quality, fastest, lowest_cost, manual, comparison, fallback.
Errors: real provider HTTP status surfaced; retryable vs permanent distinguished;
no fake success. Rate limiting per IP/bucket; upload MIME+size validation (100MB).
