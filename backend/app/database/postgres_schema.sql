-- NEXORA AI STUDIO — PostgreSQL production schema (Supabase-ready; enable RLS per user_id)
CREATE TABLE users(id BIGSERIAL PRIMARY KEY, email TEXT UNIQUE NOT NULL, username TEXT,
 avatar_url TEXT, password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'user'
 CHECK(role IN ('user','admin')), created_at TIMESTAMPTZ DEFAULT now(), updated_at TIMESTAMPTZ DEFAULT now());
CREATE TABLE provider_credentials(id BIGSERIAL PRIMARY KEY,
 user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE, provider_id TEXT NOT NULL,
 encrypted_api_key TEXT NOT NULL, key_label TEXT, is_active BOOLEAN DEFAULT true,
 enabled BOOLEAN DEFAULT true, last_status TEXT, last_error TEXT, last_success_at TIMESTAMPTZ,
 created_at TIMESTAMPTZ DEFAULT now(), updated_at TIMESTAMPTZ DEFAULT now(),
 UNIQUE(user_id, provider_id));
CREATE TABLE projects(id BIGSERIAL PRIMARY KEY, user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 title TEXT NOT NULL, description TEXT, project_type TEXT DEFAULT 'video', thumbnail_url TEXT,
 created_at TIMESTAMPTZ DEFAULT now(), updated_at TIMESTAMPTZ DEFAULT now());
CREATE TABLE generations(id BIGSERIAL PRIMARY KEY, user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 project_id BIGINT REFERENCES projects(id) ON DELETE SET NULL, provider_id TEXT, model_id TEXT,
 generation_type TEXT, prompt TEXT, parameters JSONB, status TEXT DEFAULT 'QUEUED',
 provider_request_id TEXT, provider_status_url TEXT, provider_response_url TEXT,
 output_url TEXT, output_text TEXT, error_message TEXT, actual_cost NUMERIC, routing_mode TEXT,
 created_at TIMESTAMPTZ DEFAULT now(), completed_at TIMESTAMPTZ);
CREATE TABLE scenes(id BIGSERIAL PRIMARY KEY, project_id BIGINT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
 scene_number INT, prompt TEXT, reference_assets JSONB, generation_id BIGINT REFERENCES generations(id),
 duration NUMERIC, created_at TIMESTAMPTZ DEFAULT now());
CREATE TABLE generation_jobs(id BIGSERIAL PRIMARY KEY, generation_id BIGINT NOT NULL REFERENCES generations(id) ON DELETE CASCADE,
 queue_status TEXT, retry_count INT DEFAULT 0, scheduled_at TIMESTAMPTZ, started_at TIMESTAMPTZ, completed_at TIMESTAMPTZ);
CREATE TABLE media_assets(id BIGSERIAL PRIMARY KEY, user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 project_id BIGINT REFERENCES projects(id) ON DELETE SET NULL, file_name TEXT, storage_path TEXT,
 media_type TEXT, mime_type TEXT, file_size BIGINT, metadata JSONB, created_at TIMESTAMPTZ DEFAULT now());
CREATE TABLE usage_records(id BIGSERIAL PRIMARY KEY, user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
 provider_id TEXT, model_id TEXT, request_count INT DEFAULT 1, input_usage JSONB, output_usage JSONB,
 actual_cost NUMERIC, status TEXT, created_at TIMESTAMPTZ DEFAULT now());
CREATE TABLE provider_quota_snapshots(id BIGSERIAL PRIMARY KEY, provider_id TEXT,
 user_id BIGINT REFERENCES users(id) ON DELETE CASCADE, model_id TEXT, remaining_quota TEXT,
 reset_at TIMESTAMPTZ, quota_source TEXT, observed_at TIMESTAMPTZ DEFAULT now());
CREATE TABLE trends(id BIGSERIAL PRIMARY KEY, source TEXT, topic TEXT, category TEXT, region TEXT,
 metrics JSONB, source_url TEXT, fetched_at TIMESTAMPTZ DEFAULT now());
CREATE TABLE notifications(id BIGSERIAL PRIMARY KEY, user_id BIGINT REFERENCES users(id) ON DELETE CASCADE,
 title TEXT, message TEXT, type TEXT, is_read BOOLEAN DEFAULT false, created_at TIMESTAMPTZ DEFAULT now());
CREATE TABLE audit_log(id BIGSERIAL PRIMARY KEY, user_id BIGINT, action TEXT, detail TEXT,
 created_at TIMESTAMPTZ DEFAULT now());
CREATE INDEX idx_gen_user ON generations(user_id, created_at DESC);
CREATE INDEX idx_usage_user ON usage_records(user_id, created_at DESC);
CREATE INDEX idx_media_user ON media_assets(user_id, created_at DESC);
