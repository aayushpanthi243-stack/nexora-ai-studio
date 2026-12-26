-- NEXORA AI STUDIO — PostgreSQL schema (Supabase).
-- The app creates this automatically on boot when DATABASE_URL is set
-- (backend/app/core.py PG_SCHEMA); this file is the same schema for manual
-- setup / review in the Supabase SQL editor.
-- IDs are SERIAL, timestamps are BIGINT epoch seconds, flags INTEGER —
-- identical semantics to the local SQLite schema, so one SQL codebase
-- serves both. users.supabase_id links a row to Supabase Auth (Google login);
-- password_hash is NULL/empty for Google-only accounts.
--
-- RLS: enable Row Level Security on every table below if you ever expose
-- them through PostgREST with the anon key. Nexora's backend connects with
-- the DATABASE_URL (postgres/service role), which bypasses RLS by design —
-- the anon key alone must never be able to read provider_credentials.
--   ALTER TABLE users ENABLE ROW LEVEL SECURITY;  -- repeat per table
-- No permissive policies are defined here on purpose: default-deny for anon.
CREATE TABLE IF NOT EXISTS users(id SERIAL PRIMARY KEY, email TEXT UNIQUE NOT NULL,
 username TEXT, password_hash TEXT, avatar_url TEXT, supabase_id TEXT UNIQUE,
 role TEXT DEFAULT 'user', created_at BIGINT, updated_at BIGINT);
CREATE TABLE IF NOT EXISTS provider_credentials(id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL,
 provider_id TEXT NOT NULL, encrypted_api_key TEXT NOT NULL, key_label TEXT,
 is_active INTEGER DEFAULT 1, enabled INTEGER DEFAULT 1, last_status TEXT,
 last_error TEXT, last_success_at BIGINT, created_at BIGINT, updated_at BIGINT,
 UNIQUE(user_id, provider_id));
CREATE TABLE IF NOT EXISTS projects(id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL,
 title TEXT NOT NULL, description TEXT, project_type TEXT DEFAULT 'video',
 thumbnail_url TEXT, created_at BIGINT, updated_at BIGINT);
CREATE TABLE IF NOT EXISTS scenes(id SERIAL PRIMARY KEY, project_id INTEGER NOT NULL,
 scene_number INTEGER, prompt TEXT, reference_assets TEXT, generation_id INTEGER,
 duration DOUBLE PRECISION, created_at BIGINT);
CREATE TABLE IF NOT EXISTS generations(id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL,
 project_id INTEGER, provider_id TEXT, model_id TEXT, generation_type TEXT,
 prompt TEXT, parameters TEXT, status TEXT DEFAULT 'QUEUED', provider_request_id TEXT,
 provider_status_url TEXT, provider_response_url TEXT, output_url TEXT, output_text TEXT,
 error_message TEXT, actual_cost DOUBLE PRECISION, routing_mode TEXT,
 created_at BIGINT, completed_at BIGINT);
CREATE TABLE IF NOT EXISTS generation_jobs(id SERIAL PRIMARY KEY, generation_id INTEGER NOT NULL,
 queue_status TEXT, retry_count INTEGER DEFAULT 0, scheduled_at BIGINT,
 started_at BIGINT, completed_at BIGINT);
CREATE TABLE IF NOT EXISTS media_assets(id SERIAL PRIMARY KEY, user_id INTEGER NOT NULL,
 project_id INTEGER, file_name TEXT, storage_path TEXT, media_type TEXT, mime_type TEXT,
 file_size BIGINT, metadata TEXT, created_at BIGINT);
CREATE TABLE IF NOT EXISTS usage_records(id SERIAL PRIMARY KEY, user_id INTEGER,
 provider_id TEXT, model_id TEXT, request_count INTEGER DEFAULT 1, input_usage TEXT,
 output_usage TEXT, actual_cost DOUBLE PRECISION, status TEXT, created_at BIGINT);
CREATE TABLE IF NOT EXISTS provider_quota_snapshots(id SERIAL PRIMARY KEY, provider_id TEXT,
 user_id INTEGER, model_id TEXT, remaining_quota TEXT, reset_at TEXT, quota_source TEXT,
 observed_at BIGINT);
CREATE TABLE IF NOT EXISTS trends(id SERIAL PRIMARY KEY, source TEXT, topic TEXT, category TEXT,
 region TEXT, metrics TEXT, source_url TEXT, fetched_at BIGINT);
CREATE TABLE IF NOT EXISTS notifications(id SERIAL PRIMARY KEY, user_id INTEGER, title TEXT,
 message TEXT, type TEXT, is_read INTEGER DEFAULT 0, created_at BIGINT);
CREATE TABLE IF NOT EXISTS audit_log(id SERIAL PRIMARY KEY, user_id INTEGER, action TEXT,
 detail TEXT, created_at BIGINT);
CREATE INDEX IF NOT EXISTS idx_gen_user ON generations(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_usage_user ON usage_records(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_media_user ON media_assets(user_id, created_at);
ALTER TABLE users ADD COLUMN IF NOT EXISTS supabase_id TEXT;
ALTER TABLE users ADD COLUMN IF NOT EXISTS avatar_url TEXT;
