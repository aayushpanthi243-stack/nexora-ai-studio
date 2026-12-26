# Database schema
Tables: users, provider_credentials (encrypted_api_key only), projects, scenes,
generations, generation_jobs, media_assets, usage_records,
provider_quota_snapshots, trends, notifications, audit_log.
Local DDL: backend/app/core.py SCHEMA. Production Postgres DDL with FKs/indexes:
backend/app/database/postgres_schema.sql. Enable Supabase RLS per user_id in prod.
