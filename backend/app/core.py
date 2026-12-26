"""Core: config, database (Supabase Postgres via DATABASE_URL, else SQLite), security."""
import base64, hashlib, hmac, json, os, secrets, sqlite3, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.getenv("NEXORA_DB", "/tmp/nexora.db" if os.getenv("VERCEL") else ROOT / "storage" / "nexora.db"))
STORAGE = Path(os.getenv("NEXORA_STORAGE", "/tmp/nexora-media" if os.getenv("VERCEL") else ROOT / "storage" / "media"))
JWT_SECRET = os.getenv("JWT_SECRET", "")
ENCRYPTION_SECRET = os.getenv("ENCRYPTION_SECRET", "")
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "").lower()
ALLOW_PLATFORM_KEYS = os.getenv("ALLOW_PLATFORM_KEYS", "false").lower() == "true"
TOKEN_TTL = int(os.getenv("TOKEN_TTL_SECONDS", "604800"))
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY", "").strip()  # publishable; safe in frontend
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()  # server only, never sent to client

def db_mode():
    return "supabase-postgres" if DATABASE_URL else "sqlite"

def google_enabled():
    return bool(SUPABASE_URL and SUPABASE_ANON_KEY)

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL,
 username TEXT, password_hash TEXT, avatar_url TEXT, supabase_id TEXT UNIQUE, role TEXT DEFAULT 'user',
 created_at INTEGER, updated_at INTEGER);
CREATE TABLE IF NOT EXISTS provider_credentials(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL,
 provider_id TEXT NOT NULL, encrypted_api_key TEXT NOT NULL, key_label TEXT,
 is_active INTEGER DEFAULT 1, enabled INTEGER DEFAULT 1, last_status TEXT,
 last_error TEXT, last_success_at INTEGER, created_at INTEGER, updated_at INTEGER,
 UNIQUE(user_id, provider_id));
CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL,
 title TEXT NOT NULL, description TEXT, project_type TEXT DEFAULT 'video',
 thumbnail_url TEXT, created_at INTEGER, updated_at INTEGER);
CREATE TABLE IF NOT EXISTS scenes(id INTEGER PRIMARY KEY, project_id INTEGER NOT NULL,
 scene_number INTEGER, prompt TEXT, reference_assets TEXT, generation_id INTEGER,
 duration REAL, created_at INTEGER);
CREATE TABLE IF NOT EXISTS generations(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL,
 project_id INTEGER, provider_id TEXT, model_id TEXT, generation_type TEXT,
 prompt TEXT, parameters TEXT, status TEXT DEFAULT 'QUEUED', provider_request_id TEXT,
 provider_status_url TEXT, provider_response_url TEXT, output_url TEXT, output_text TEXT,
 error_message TEXT, actual_cost REAL, routing_mode TEXT, created_at INTEGER, completed_at INTEGER);
CREATE TABLE IF NOT EXISTS generation_jobs(id INTEGER PRIMARY KEY, generation_id INTEGER NOT NULL,
 queue_status TEXT, retry_count INTEGER DEFAULT 0, scheduled_at INTEGER,
 started_at INTEGER, completed_at INTEGER);
CREATE TABLE IF NOT EXISTS media_assets(id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL,
 project_id INTEGER, file_name TEXT, storage_path TEXT, media_type TEXT, mime_type TEXT,
 file_size INTEGER, metadata TEXT, created_at INTEGER);
CREATE TABLE IF NOT EXISTS usage_records(id INTEGER PRIMARY KEY, user_id INTEGER,
 provider_id TEXT, model_id TEXT, request_count INTEGER DEFAULT 1, input_usage TEXT,
 output_usage TEXT, actual_cost REAL, status TEXT, created_at INTEGER);
CREATE TABLE IF NOT EXISTS provider_quota_snapshots(id INTEGER PRIMARY KEY, provider_id TEXT,
 user_id INTEGER, model_id TEXT, remaining_quota TEXT, reset_at TEXT, quota_source TEXT,
 observed_at INTEGER);
CREATE TABLE IF NOT EXISTS trends(id INTEGER PRIMARY KEY, source TEXT, topic TEXT, category TEXT,
 region TEXT, metrics TEXT, source_url TEXT, fetched_at INTEGER);
CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY, user_id INTEGER, title TEXT,
 message TEXT, type TEXT, is_read INTEGER DEFAULT 0, created_at INTEGER);
CREATE TABLE IF NOT EXISTS audit_log(id INTEGER PRIMARY KEY, user_id INTEGER, action TEXT,
 detail TEXT, created_at INTEGER);
CREATE INDEX IF NOT EXISTS idx_gen_user ON generations(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_usage_user ON usage_records(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_media_user ON media_assets(user_id, created_at);
"""

# Postgres (Supabase) equivalent: SERIAL ids, BIGINT epoch timestamps (same as SQLite
# semantics), INTEGER flags so existing SQL (enabled=1-enabled etc.) works unchanged.
PG_SCHEMA = """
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
"""

def now(): return int(time.time())

# --- connection reuse -------------------------------------------------------
# Previously EVERY rows()/one()/execute() opened a brand-new Postgres
# connection (TCP+TLS+auth to the Supabase pooler, ~0.3-1s each), and the
# dashboard alone made 30+ queries -> >30s Overview. Now each thread keeps
# ONE warm connection and reuses it across queries/requests (FastAPI sync
# endpoints run in a threadpool; a warm serverless container keeps its
# threads). Dead connections are detected and replaced; reads retry once
# on a fresh connection. prepare_threshold=None is kept (pgbouncer
# transaction-mode safe) and autocommit avoids idle-in-transaction holds.
_local = threading.local()
_init_done = False
_PG_IDLE_PING = 30  # ping only if idle this long (pooler may drop idle conns)

def _sqlite_conn():
    conn = getattr(_local, "sqlite", None)
    if conn is not None and getattr(_local, "sqlite_path", None) == str(DB_PATH):
        return conn
    if conn is not None:
        try: conn.close()
        except Exception: pass
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    STORAGE.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    _local.sqlite, _local.sqlite_path = conn, str(DB_PATH)
    return conn

def db():
    """SQLite connection (local/tests), cached per thread. Do not close."""
    return _sqlite_conn()

def _pg_new():
    import psycopg
    from psycopg.rows import dict_row
    STORAGE.mkdir(parents=True, exist_ok=True)
    # prepare_threshold=None: safe with Supabase transaction-mode pooler (pgbouncer)
    return psycopg.connect(DATABASE_URL, row_factory=dict_row, autocommit=True,
                           prepare_threshold=None, connect_timeout=15)

def _pg_drop():
    conn = getattr(_local, "pg", None)
    _local.pg = None
    if conn is not None:
        try: conn.close()
        except Exception: pass

def _pg():
    """Warm per-thread Postgres connection (reused, health-checked if idle)."""
    conn = getattr(_local, "pg", None)
    if conn is not None and (conn.closed or conn.broken):
        _pg_drop(); conn = None
    if conn is not None and time.time() - getattr(_local, "pg_last", 0) > _PG_IDLE_PING:
        try:
            conn.execute("SELECT 1").fetchone()
        except Exception:
            _pg_drop(); conn = None
    if conn is None:
        conn = _pg_new()
        _local.pg = conn
    _local.pg_last = time.time()
    return conn

def _pg_errors():
    import psycopg
    return (psycopg.OperationalError, psycopg.InterfaceError)

def _translate(sql):
    return sql.replace("?", "%s")

def init_db():
    """Create schema if needed. Cheap no-op once done in this process, and
    on Postgres a single existence check instead of ~18 DDL round trips on
    every cold start (tables already exist in Supabase)."""
    global _init_done
    if _init_done:
        return
    if DATABASE_URL:
        c = _pg()
        ok = c.execute(
            "SELECT to_regclass('public.users') IS NOT NULL "
            "AND to_regclass('public.generations') IS NOT NULL "
            "AND EXISTS(SELECT 1 FROM information_schema.columns "
            "WHERE table_name='users' AND column_name='supabase_id') AS ok"
        ).fetchone()["ok"]
        if not ok:
            for stmt in PG_SCHEMA.split(";"):
                if stmt.strip():
                    c.execute(stmt)
        _local.pg_last = time.time()
        _init_done = True
        return
    c = _sqlite_conn()
    exists = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='users'").fetchone()
    if not exists:
        c.executescript(SCHEMA)
    cols = {r[1] for r in c.execute("PRAGMA table_info(users)")}
    if "supabase_id" not in cols:  # migrate pre-Google-login local DBs
        c.execute("ALTER TABLE users ADD COLUMN supabase_id TEXT")
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_supabase ON users(supabase_id)")
    c.commit()
    _init_done = True

def rows(sql, args=()):
    if DATABASE_URL:
        q = _translate(sql)
        try:
            out = _pg().execute(q, args).fetchall()
        except _pg_errors():
            _pg_drop()  # stale pooled connection: retry read once, fresh
            out = _pg().execute(q, args).fetchall()
        _local.pg_last = time.time()
        return out
    return [dict(r) for r in _sqlite_conn().execute(sql, args).fetchall()]

def one(sql, args=()):
    r = rows(sql, args)
    return r[0] if r else None

def execute(sql, args=()):
    """Returns new row id for INSERTs (lastrowid / RETURNING id), else rowcount."""
    if DATABASE_URL:
        q = _translate(sql).rstrip().rstrip(";")
        is_insert = q.lstrip().upper().startswith("INSERT")
        if is_insert and "RETURNING" not in q.upper():
            q += " RETURNING id"
        try:
            cur = _pg().execute(q, args)
        except _pg_errors():
            _pg_drop()  # never blind-retry a write (could duplicate); next call reconnects
            raise
        result = cur.fetchone()["id"] if is_insert else cur.rowcount
        _local.pg_last = time.time()
        return result
    c = _sqlite_conn()
    cur = c.execute(sql, args)
    c.commit()
    return cur.lastrowid

# ---------- passwords / JWT (HS256) ----------
def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 240_000)
    return f"pbkdf2$240000${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"

def verify_password(pw: str, stored: str) -> bool:
    if not stored:
        return False  # Google-only account, no password set
    try:
        _, iters, salt, dk = stored.split("$")
        calc = hashlib.pbkdf2_hmac("sha256", pw.encode(), base64.b64decode(salt), int(iters))
        return hmac.compare_digest(calc, base64.b64decode(dk))
    except Exception:
        return False

def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()

def make_token(user_id: int, email: str, role: str) -> str:
    if not JWT_SECRET:
        raise RuntimeError("JWT_SECRET is not set on the server")
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    payload = _b64(json.dumps({"sub": user_id, "email": email, "role": role,
                                "iat": now(), "exp": now() + TOKEN_TTL}).encode())
    sig = _b64(hmac.new(JWT_SECRET.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest())
    return f"{header}.{payload}.{sig}"

def parse_token(token: str):
    if not JWT_SECRET or not token:
        return None
    try:
        header, payload, sig = token.split(".")
        expect = _b64(hmac.new(JWT_SECRET.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, expect):
            return None
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        if data.get("exp", 0) < now():
            return None
        return data
    except Exception:
        return None

# ---------- API-key encryption (Fernet, key derived from ENCRYPTION_SECRET) ----------
def _fernet():
    if not ENCRYPTION_SECRET:
        raise RuntimeError("ENCRYPTION_SECRET is not set on the server; refusing to store API keys")
    from cryptography.fernet import Fernet
    key = base64.urlsafe_b64encode(hashlib.sha256(ENCRYPTION_SECRET.encode()).digest())
    return Fernet(key)

def encrypt_key(plain: str) -> str:
    return _fernet().encrypt(plain.encode()).decode()

def decrypt_key(cipher: str) -> str:
    return _fernet().decrypt(cipher.encode()).decode()

def audit(user_id, action, detail=""):
    try:
        execute("INSERT INTO audit_log(user_id,action,detail,created_at) VALUES(?,?,?,?)",
                (user_id, action, str(detail)[:500], now()))
    except Exception:
        pass
