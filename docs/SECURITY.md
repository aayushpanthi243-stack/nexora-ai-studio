# Security
BYOK keys Fernet-encrypted, server-side only, never in API responses/logs/frontend.
JWT auth, PBKDF2 passwords, admin via env only (no self-grant), per-user data
isolation on every query, upload MIME/size checks, HTTPS-only provider downloads
(300MB cap), rate limiting, audit log (actions only, never key values), CORS
allowlist. Users can delete keys/projects/media. Report: rotate ENCRYPTION_SECRET
only with a re-encryption migration, else stored keys become unreadable by design.
