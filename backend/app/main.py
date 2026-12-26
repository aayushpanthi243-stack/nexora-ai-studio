"""NEXORA AI STUDIO — FastAPI backend.
Real persistence (SQLite local; Postgres schema in database/postgres_schema.sql),
real provider calls, BYOK encrypted credentials, async generation queue worker.
No fake results: unconfigured providers return honest NOT_CONFIGURED errors.
"""
import json, mimetypes, os, re, shutil, subprocess, threading, time, uuid
from pathlib import Path
from fastapi import FastAPI, Request, UploadFile, File, Form, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr, Field
import asyncio, hashlib
import httpx

from . import core, adapters
from .registry import PROVIDERS, BY_ID, STYLE_PRESETS, provider_public

ROOT = Path(__file__).resolve().parents[2]
app = FastAPI(title="NEXORA AI STUDIO", version="1.0.0")
app.add_middleware(CORSMiddleware,
                   allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:8000,http://127.0.0.1:8000").split(","),
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

# ---------------- helpers ----------------
def platform_key(p):
    if not core.ALLOW_PLATFORM_KEYS:
        return None
    return os.getenv(p["env"]) or None

def cred_for(user_id, provider_id):
    return core.one("SELECT * FROM provider_credentials WHERE user_id=? AND provider_id=?",
                    (user_id, provider_id))

def creds_map(user_id):
    """All of a user's provider credentials in ONE query (was 1 query/provider,
    which made /providers and routing crawl against remote Postgres)."""
    return {r["provider_id"]: r for r in core.rows(
        "SELECT * FROM provider_credentials WHERE user_id=?", (user_id,))}

def key_for(user_id, provider_id, cred="__lookup__"):
    """Returns (key, source) or (None, None). User key wins; platform key only if owner enabled it."""
    if cred == "__lookup__":
        cred = cred_for(user_id, provider_id)
    if cred and cred["enabled"]:
        try:
            return core.decrypt_key(cred["encrypted_api_key"]), "user"
        except Exception:
            raise HTTPException(500, "Stored credential cannot be decrypted (ENCRYPTION_SECRET changed?)")
    pk = platform_key(BY_ID[provider_id])
    if pk:
        return pk, "platform"
    return None, None

_sb_cache = {}  # sha256(token) -> (expires_at, user dict); brief cache only

def _supabase_user(token: str):
    """Verify a Supabase Auth access token via GET /auth/v1/user and upsert the
    local user row (by supabase_id, else link by email). Returns user or None."""
    if not core.google_enabled() or not token:
        return None
    cache_key = hashlib.sha256(token.encode()).hexdigest()
    hit = _sb_cache.get(cache_key)
    if hit and hit[0] > time.time():
        return hit[1]
    try:
        r = httpx.get(f"{core.SUPABASE_URL}/auth/v1/user",
                      headers={"apikey": core.SUPABASE_ANON_KEY,
                               "Authorization": f"Bearer {token}"}, timeout=15)
    except Exception:
        return None
    if r.status_code != 200:
        return None
    sb = r.json() or {}
    sb_id, email = sb.get("id"), (sb.get("email") or "").strip().lower()
    if not sb_id or not email:
        return None
    meta = sb.get("user_metadata") or {}
    username = meta.get("full_name") or meta.get("name") or email.split("@")[0]
    avatar = meta.get("avatar_url") or meta.get("picture")
    role = "admin" if core.ADMIN_EMAIL and email == core.ADMIN_EMAIL else "user"
    user = core.one("SELECT id,email,username,role,avatar_url,created_at FROM users WHERE supabase_id=?",
                    (sb_id,))
    if not user:
        user = core.one("SELECT id,email,username,role,avatar_url,created_at FROM users WHERE email=?",
                        (email,))
        if user:  # link existing email/password account to Google identity
            user = {**user, "username": username or user["username"],
                    "avatar_url": avatar or user.get("avatar_url"), "role": role}
            core.execute("UPDATE users SET supabase_id=?, avatar_url=COALESCE(?,avatar_url),"
                         "username=COALESCE(?,username), role=?, updated_at=? WHERE id=?",
                         (sb_id, avatar, username, role, core.now(), user["id"]))
        else:
            uid = core.execute("INSERT INTO users(email,username,password_hash,avatar_url,supabase_id,"
                               "role,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?)",
                               (email, username, "", avatar, sb_id, role, core.now(), core.now()))
            core.audit(uid, "register_google", email)
            user = core.one("SELECT id,email,username,role,avatar_url,created_at FROM users WHERE id=?",
                            (uid,))
            _sb_cache[cache_key] = (time.time() + 120, user)
            return user
    if user["role"] != role or (avatar and user.get("avatar_url") != avatar):
        core.execute("UPDATE users SET role=?, avatar_url=COALESCE(?,avatar_url), updated_at=? WHERE id=?",
                     (role, avatar, core.now(), user["id"]))
        user = {**user, "role": role, "avatar_url": avatar or user.get("avatar_url")}
    _sb_cache[cache_key] = (time.time() + 120, user)
    return user

def current_user(request: Request):
    auth = request.headers.get("authorization", "")
    token = auth[7:] if auth.lower().startswith("bearer ") else ""
    data = core.parse_token(token)  # Nexora email/password JWT
    if data:
        user = core.one("SELECT id,email,username,role,avatar_url,created_at FROM users WHERE id=?",
                        (data["sub"],))
        if user:
            return user
        raise HTTPException(401, "User no longer exists")
    user = _supabase_user(token)  # Supabase Auth (Google) access token
    if user:
        return user
    raise HTTPException(401, "Login required")

def admin_user(user=Depends(current_user)):
    if user["role"] != "admin":
        raise HTTPException(403, "Admin only")
    return user

_rate = {}
def rate_limit(request: Request, bucket: str, limit=60, window=60):
    key = (request.client.host if request.client else "?", bucket)
    now = time.time()
    hits = [t for t in _rate.get(key, []) if now - t < window]
    if len(hits) >= limit:
        raise HTTPException(429, "Too many requests, slow down")
    hits.append(now); _rate[key] = hits

def record_usage(user_id, provider_id, model_id, status, usage=None, quota_headers=None):
    core.execute("INSERT INTO usage_records(user_id,provider_id,model_id,request_count,"
                 "input_usage,output_usage,status,created_at) VALUES(?,?,?,1,?,?,?,?)",
                 (user_id, provider_id, model_id,
                  json.dumps(usage)[:1000] if usage else None, None, status, core.now()))
    if quota_headers:
        core.execute("INSERT INTO provider_quota_snapshots(provider_id,user_id,model_id,"
                     "remaining_quota,quota_source,observed_at) VALUES(?,?,?,?,?,?)",
                     (provider_id, user_id, model_id, json.dumps(quota_headers),
                      "provider response headers", core.now()))

def mark_cred(user_id, provider_id, status, error=None):
    if cred_for(user_id, provider_id):
        core.execute("UPDATE provider_credentials SET last_status=?, last_error=?, "
                     "last_success_at=CASE WHEN ? IS NULL THEN ? ELSE last_success_at END, updated_at=? "
                     "WHERE user_id=? AND provider_id=?",
                     (status, error, error, core.now(), core.now(), user_id, provider_id))

# ---------------- schemas ----------------
class AuthIn(BaseModel):
    email: str; password: str = Field(min_length=8); username: str | None = None
class ProviderConnectIn(BaseModel):
    provider_id: str; api_key: str = Field(min_length=4); label: str | None = None
class GenerationIn(BaseModel):
    generation_type: str  # video|image|audio|text
    prompt: str = Field(min_length=1, max_length=8000)
    negative_prompt: str | None = None
    provider_id: str | None = None
    model_id: str | None = None
    routing_mode: str = "auto_free"  # auto_free|best_quality|fastest|lowest_cost|manual|comparison|fallback
    allow_paid: bool = False
    project_id: int | None = None
    aspect_ratio: str = "16:9"; resolution: str | None = None
    duration: float | None = None; seed: int | None = None
    style: str | None = None; camera: str | None = None; motion_intensity: str | None = None
    image_url: str | None = None; voice_id: str | None = None
class ProjectIn(BaseModel):
    title: str; description: str | None = None; project_type: str = "video"
class SceneIn(BaseModel):
    scene_number: int; prompt: str; duration: float | None = None
    reference_assets: list | None = None; generation_id: int | None = None
class PromptIn(BaseModel):
    idea: str = Field(min_length=1, max_length=4000); style: str | None = None
    provider_id: str | None = None; model_id: str | None = None; allow_paid: bool = False
class MergeIn(BaseModel):
    media_ids: list[int]; project_id: int | None = None; title: str = "Merged export"
class TrendAnalyzeIn(BaseModel):
    topic: str; provider_id: str | None = None; model_id: str | None = None; allow_paid: bool = False

# ---------------- orchestration / routing ----------------
def eligible(user_id, gen_type, allow_paid):
    """Configured providers with a catalog model of gen_type. Free-first honesty:
    free_tier 'possible' only counts as free-eligible; 'unknown'/'paid' need allow_paid."""
    out = []
    creds = creds_map(user_id)
    for p in PROVIDERS:
        if p["adapter"] == "interface_only":
            continue
        want = "llm" if gen_type == "text" else gen_type
        models = [m for m in p["models"] if m["model_type"] == want]
        if not models:
            continue
        key, _ = key_for(user_id, p["id"], creds.get(p["id"]))
        if not key:
            continue
        free_ok = p["free_tier"] == "possible"
        if not free_ok and not allow_paid:
            continue
        out.append((p, models, free_ok))
    return out

def select_route(user_id, body: GenerationIn):
    """Returns list of (provider, model_id) — >1 only for comparison mode."""
    if body.routing_mode == "manual":
        if not body.provider_id or not body.model_id:
            raise HTTPException(422, "Manual mode needs provider_id and model_id")
        p = BY_ID.get(body.provider_id)
        if not p:
            raise HTTPException(404, "Unknown provider")
        if p["adapter"] == "interface_only":
            raise HTTPException(501, f"{p['name']}: {p.get('note') or 'adapter not implemented in v1'}")
        key, _ = key_for(user_id, p["id"])
        if not key:
            raise HTTPException(409, f"{p['name']} is NOT CONFIGURED — add your API key in Providers first.")
        if p["free_tier"] != "possible" and not body.allow_paid:
            raise HTTPException(409, f"{p['name']} is not a documented free API tier. Enable 'allow paid' to use your own credits.")
        return [(p, body.model_id)]
    pool = eligible(user_id, body.generation_type, body.allow_paid)
    if not pool:
        raise HTTPException(409, "No eligible free provider is currently available for this request. "
                                 "Connect a provider key, pick another model, or explicitly allow paid usage.")
    def best_model(models, rank):
        return max(models, key=lambda m: m[rank])
    if body.routing_mode == "comparison":
        return [(p, best_model(models, "quality_rank")["model_id"]) for p, models, _ in pool[:3]]
    rank = {"best_quality": "quality_rank", "fastest": "speed_rank",
            "lowest_cost": "cost_rank"}.get(body.routing_mode, "cost_rank")
    # auto_free/fallback: free-eligible first, then rank
    pool.sort(key=lambda x: (0 if x[2] else 1, -best_model(x[1], rank)[rank]))
    p, models, _ = pool[0]
    model_id = body.model_id if (body.model_id and body.provider_id == p["id"]) \
        else best_model(models, rank)["model_id"]
    return [(p, model_id)]

def save_output(user_id, project_id, gen_id, result, gen_type):
    ext = result.get("ext") or ("mp4" if gen_type == "video" else
                                "mp3" if gen_type == "audio" else "png")
    fname = f"gen{gen_id}_{uuid.uuid4().hex[:8]}.{ext}"
    dest = core.STORAGE / fname
    if result.get("output_bytes"):
        dest.write_bytes(result["output_bytes"]); size = len(result["output_bytes"])
    elif result.get("output_url"):
        size = adapters.download(result["output_url"], dest)
    else:
        raise adapters.ProviderError("Provider completed without output")
    mime = mimetypes.guess_type(fname)[0] or "application/octet-stream"
    media_id = core.execute(
        "INSERT INTO media_assets(user_id,project_id,file_name,storage_path,media_type,"
        "mime_type,file_size,metadata,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
        (user_id, project_id, fname, str(dest), gen_type, mime, size,
         json.dumps({"generation_id": gen_id}), core.now()))
    return f"/api/v1/media/{media_id}/download", media_id

def run_generation(user, body: GenerationIn, provider, model_id):
    prompt = body.prompt
    extras = [x for x in [body.style, f"camera: {body.camera}" if body.camera else None,
                          f"motion: {body.motion_intensity}" if body.motion_intensity else None] if x]
    if extras and body.generation_type in ("video", "image"):
        prompt = f"{prompt}. Style: {', '.join(extras)}."
    params = body.model_dump()
    gen_id = core.execute(
        "INSERT INTO generations(user_id,project_id,provider_id,model_id,generation_type,"
        "prompt,parameters,status,routing_mode,created_at) VALUES(?,?,?,?,?,?,?,'SUBMITTED',?,?)",
        (user["id"], body.project_id, provider["id"], model_id, body.generation_type,
         prompt, json.dumps(params), body.routing_mode, core.now()))
    core.execute("INSERT INTO generation_jobs(generation_id,queue_status,scheduled_at) VALUES(?,'SUBMITTED',?)",
                 (gen_id, core.now()))
    key, _ = key_for(user["id"], provider["id"])
    try:
        if body.generation_type == "text":
            res = adapters.llm_chat(provider["id"], key, model_id,
                                    "You are a professional video production assistant.", prompt)
            core.execute("UPDATE generations SET status='COMPLETED',output_text=?,completed_at=? WHERE id=?",
                         (res["text"], core.now(), gen_id))
            record_usage(user["id"], provider["id"], model_id, "COMPLETED",
                         res.get("usage"), res.get("quota_headers"))
            mark_cred(user["id"], provider["id"], "CONNECTED")
        else:
            result = adapters.submit(provider["id"], key, model_id,
                                     body.generation_type, prompt, params)
            record_usage(user["id"], provider["id"], model_id, result["status"],
                         None, result.get("quota_headers"))
            mark_cred(user["id"], provider["id"], "CONNECTED")
            if result["status"] == "COMPLETED":
                out_url, _ = save_output(user["id"], body.project_id, gen_id, result, body.generation_type)
                core.execute("UPDATE generations SET status='COMPLETED',output_url=?,completed_at=? WHERE id=?",
                             (out_url, core.now(), gen_id))
            else:
                core.execute("UPDATE generations SET status='PROCESSING',provider_request_id=?,"
                             "provider_status_url=?,provider_response_url=? WHERE id=?",
                             (result.get("request_id"), result.get("status_url"),
                              result.get("response_url"), gen_id))
    except Exception as e:
        core.execute("UPDATE generations SET status='FAILED',error_message=?,completed_at=? WHERE id=?",
                     (str(e)[:1000], core.now(), gen_id))
        record_usage(user["id"], provider["id"], model_id, "FAILED")
        mark_cred(user["id"], provider["id"], "ERROR", str(e)[:400])
    return core.one("SELECT * FROM generations WHERE id=?", (gen_id,))


def poll_once(gen):
    """Poll one PROCESSING generation at its provider and persist the result."""
    try:
        key, _ = key_for(gen["user_id"], gen["provider_id"])
        if not key:
            return gen
        status, url, err = adapters.poll(gen["provider_id"], key, gen)
        if status == "COMPLETED" and url:
            out_url, _ = save_output(gen["user_id"], gen["project_id"], gen["id"],
                                     {"output_url": url}, gen["generation_type"])
            core.execute("UPDATE generations SET status='COMPLETED',output_url=?,completed_at=? WHERE id=?",
                         (out_url, core.now(), gen["id"]))
        elif status == "FAILED":
            core.execute("UPDATE generations SET status='FAILED',error_message=?,completed_at=? WHERE id=?",
                         (err or "Provider job failed", core.now(), gen["id"]))
    except Exception as e:
        print(f"[poll_once] gen {gen['id']}: {e}")
    return core.one("SELECT * FROM generations WHERE id=?", (gen["id"],))

# ---------------- queue worker (poll async providers) ----------------
def worker_loop():
    while True:
        try:
            jobs = core.rows("SELECT * FROM generations WHERE status='PROCESSING' "
                             "ORDER BY created_at LIMIT 20")
            for gen in jobs:
                try:
                    key, _ = key_for(gen["user_id"], gen["provider_id"])
                    if not key:
                        core.execute("UPDATE generations SET status='FAILED',error_message=? WHERE id=?",
                                     ("Provider key removed while job was processing", gen["id"]))
                        continue
                    status, url, err = adapters.poll(gen["provider_id"], key, gen)
                    if status == "COMPLETED" and url:
                        out_url, _ = save_output(gen["user_id"], gen["project_id"], gen["id"],
                                                 {"output_url": url}, gen["generation_type"])
                        core.execute("UPDATE generations SET status='COMPLETED',output_url=?,completed_at=? WHERE id=?",
                                     (out_url, core.now(), gen["id"]))
                        core.execute("UPDATE generation_jobs SET queue_status='COMPLETED',completed_at=? WHERE generation_id=?",
                                     (core.now(), gen["id"]))
                    elif status == "FAILED":
                        core.execute("UPDATE generations SET status='FAILED',error_message=?,completed_at=? WHERE id=?",
                                     (err or "Provider job failed", core.now(), gen["id"]))
                    elif time.time() - gen["created_at"] > 3600:
                        core.execute("UPDATE generations SET status='FAILED',error_message=?,completed_at=? WHERE id=?",
                                     ("Timed out after 60 minutes waiting for provider", core.now(), gen["id"]))
                except Exception as e:
                    print(f"[worker] gen {gen['id']}: {e}")
        except Exception as e:
            print(f"[worker] {e}")
        time.sleep(6)

core.init_db()  # idempotent; also runs under TestClient/import

@app.on_event("startup")
def startup():
    core.init_db()
    threading.Thread(target=worker_loop, daemon=True).start()
    if not core.JWT_SECRET or not core.ENCRYPTION_SECRET:
        print("WARNING: JWT_SECRET / ENCRYPTION_SECRET not set — auth/key storage will refuse. See .env.example")

# ---------------- auth ----------------
@app.get("/api/v1/auth/config")
def auth_config():
    """Public config for the frontend. The anon/publishable key is public by
    design (RLS-guarded); the service-role key is NEVER returned."""
    return {"supabase_url": core.SUPABASE_URL or None,
            "supabase_anon_key": core.SUPABASE_ANON_KEY or None,
            "google_enabled": core.google_enabled()}

@app.post("/api/v1/auth/register")
def register(body: AuthIn, request: Request):
    rate_limit(request, "register", 10)
    email = body.email.strip().lower()
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email):
        raise HTTPException(422, "Invalid email")
    if core.one("SELECT id FROM users WHERE email=?", (email,)):
        raise HTTPException(409, "Email already registered")
    role = "admin" if email == core.ADMIN_EMAIL and core.ADMIN_EMAIL else "user"
    uid = core.execute("INSERT INTO users(email,username,password_hash,role,created_at,updated_at) "
                       "VALUES(?,?,?,?,?,?)",
                       (email, body.username or email.split("@")[0],
                        core.hash_password(body.password), role, core.now(), core.now()))
    core.audit(uid, "register", email)
    return {"token": core.make_token(uid, email, role),
            "user": {"id": uid, "email": email, "role": role,
                     "username": body.username or email.split("@")[0], "avatar_url": None}}

@app.post("/api/v1/auth/login")
def login(body: AuthIn, request: Request):
    rate_limit(request, "login", 20)
    user = core.one("SELECT * FROM users WHERE email=?", (body.email.strip().lower(),))
    if not user or not core.verify_password(body.password, user["password_hash"]):
        raise HTTPException(401, "Invalid email or password")
    return {"token": core.make_token(user["id"], user["email"], user["role"]),
            "user": {"id": user["id"], "email": user["email"], "role": user["role"],
                     "username": user["username"], "avatar_url": user.get("avatar_url")}}

@app.post("/api/v1/auth/logout")
def logout(user=Depends(current_user)):
    return {"ok": True, "detail": "Token discarded client-side (stateless JWT)."}

@app.get("/api/v1/auth/me")
def me(user=Depends(current_user)):
    return user

# ---------------- providers / models ----------------
@app.get("/api/v1/providers")
def list_providers(user=Depends(current_user)):
    creds = creds_map(user["id"])
    out = [provider_public(p, creds.get(p["id"]), bool(platform_key(p))) for p in PROVIDERS]
    return {"providers": out,
            "free_video_note": "No provider currently documents free API video generation. "
                               "Free-first routing uses documented free tiers (mostly LLM/TTS); "
                               "video needs your own provider credits with allow_paid enabled."}

@app.post("/api/v1/providers/connect")
def connect_provider(body: ProviderConnectIn, user=Depends(current_user)):
    p = BY_ID.get(body.provider_id)
    if not p:
        raise HTTPException(404, "Unknown provider")
    if p["adapter"] == "interface_only":
        raise HTTPException(501, f"{p['name']}: {p.get('note')}")
    try:
        enc = core.encrypt_key(body.api_key.strip())
    except RuntimeError as e:
        raise HTTPException(500, str(e))
    core.execute("INSERT INTO provider_credentials(user_id,provider_id,encrypted_api_key,key_label,"
                 "created_at,updated_at) VALUES(?,?,?,?,?,?) "
                 "ON CONFLICT(user_id,provider_id) DO UPDATE SET encrypted_api_key=excluded.encrypted_api_key,"
                 "key_label=excluded.key_label,enabled=1,updated_at=excluded.updated_at",
                 (user["id"], p["id"], enc, body.label, core.now(), core.now()))
    core.audit(user["id"], "provider_connect", p["id"])  # never log the key itself
    result = adapters.test_connection(p["id"], body.api_key.strip())
    mark_cred(user["id"], p["id"], result["status"],
              None if result["ok"] else result["detail"])
    return {"provider_id": p["id"], "test": result}

@app.post("/api/v1/providers/{provider_id}/test")
def test_provider(provider_id: str, user=Depends(current_user)):
    p = BY_ID.get(provider_id)
    if not p:
        raise HTTPException(404, "Unknown provider")
    key, _ = key_for(user["id"], provider_id)
    if not key:
        return {"provider_id": provider_id, "test": {"ok": False, "status": "NOT_CONFIGURED",
                "detail": "No API key saved for this provider."}}
    result = adapters.test_connection(provider_id, key)
    mark_cred(user["id"], provider_id, result["status"],
              None if result["ok"] else result["detail"])
    return {"provider_id": provider_id, "test": result}

@app.post("/api/v1/providers/{provider_id}/toggle")
def toggle_provider(provider_id: str, user=Depends(current_user)):
    cred = cred_for(user["id"], provider_id)
    if not cred:
        raise HTTPException(404, "No saved key for this provider")
    core.execute("UPDATE provider_credentials SET enabled=1-enabled WHERE id=?", (cred["id"],))
    return {"provider_id": provider_id,
            "enabled": bool(cred_for(user["id"], provider_id)["enabled"])}

@app.delete("/api/v1/providers/{provider_id}")
def delete_provider(provider_id: str, user=Depends(current_user)):
    core.execute("DELETE FROM provider_credentials WHERE user_id=? AND provider_id=?",
                 (user["id"], provider_id))
    core.audit(user["id"], "provider_delete", provider_id)
    return {"ok": True}

@app.get("/api/v1/providers/{provider_id}/models")
def provider_models(provider_id: str, user=Depends(current_user)):
    p = BY_ID.get(provider_id)
    if not p:
        raise HTTPException(404, "Unknown provider")
    return {"provider_id": provider_id, "models": p["models"],
            "note": "Catalog examples; any model id your account supports can be entered manually."}

@app.get("/api/v1/providers/{provider_id}/quota")
def provider_quota(provider_id: str, user=Depends(current_user)):
    snaps = core.rows("SELECT * FROM provider_quota_snapshots WHERE user_id=? AND provider_id=? "
                      "ORDER BY observed_at DESC LIMIT 5", (user["id"], provider_id))
    usage = core.one("SELECT COUNT(*) c FROM usage_records WHERE user_id=? AND provider_id=?",
                     (user["id"], provider_id))
    return {"provider_id": provider_id, "remaining_quota": "Unknown",
            "detail": "Provider does not expose a quota API we can read; showing observed usage only.",
            "requests_made_via_nexora": usage["c"], "observed_snapshots": snaps}

@app.get("/api/v1/models")
def list_models(user=Depends(current_user), type: str | None = None):
    out = []
    creds = creds_map(user["id"])
    for p in PROVIDERS:
        for m in p["models"]:
            if type and m["model_type"] != type:
                continue
            cred = creds.get(p["id"])
            out.append({**m, "provider_id": p["id"], "provider_name": p["name"],
                        "free_tier": p["free_tier"],
                        "configured": bool(cred) or bool(platform_key(p))})
    return {"models": out}

@app.get("/api/v1/styles")
def styles(user=Depends(current_user)):
    return {"styles": STYLE_PRESETS}

# ---------------- generations ----------------
@app.post("/api/v1/generations")
def create_generation(body: GenerationIn, request: Request, user=Depends(current_user)):
    rate_limit(request, "gen", 30)
    if body.generation_type not in ("video", "image", "audio", "text"):
        raise HTTPException(422, "generation_type must be video|image|audio|text")
    routes = select_route(user["id"], body)
    results = [run_generation(user, body, p, model) for p, model in routes]
    return {"generations": results}

@app.get("/api/v1/generations")
def list_generations(user=Depends(current_user), limit: int = 50):
    gens = core.rows("SELECT * FROM generations WHERE user_id=? ORDER BY created_at DESC LIMIT ?",
                     (user["id"], min(limit, 200)))
    return {"generations": [poll_once(g) if g["status"] == "PROCESSING" else g for g in gens[:20]] + gens[20:]}

@app.get("/api/v1/generations/{gen_id}")
def get_generation(gen_id: int, user=Depends(current_user)):
    gen = core.one("SELECT * FROM generations WHERE id=? AND user_id=?", (gen_id, user["id"]))
    if not gen:
        raise HTTPException(404, "Generation not found")
    if gen["status"] == "PROCESSING":
        gen = poll_once(gen)
    return gen

@app.post("/api/v1/generations/{gen_id}/cancel")
def cancel_generation(gen_id: int, user=Depends(current_user)):
    gen = core.one("SELECT * FROM generations WHERE id=? AND user_id=?", (gen_id, user["id"]))
    if not gen:
        raise HTTPException(404, "Generation not found")
    if gen["status"] not in ("QUEUED", "SUBMITTED", "PROCESSING"):
        raise HTTPException(409, f"Cannot cancel a {gen['status']} generation")
    key, _ = key_for(user["id"], gen["provider_id"])
    provider_cancelled = adapters.cancel(gen["provider_id"], key, gen) if key else False
    core.execute("UPDATE generations SET status='CANCELLED',completed_at=? WHERE id=?",
                 (core.now(), gen_id))
    return {"ok": True, "provider_cancelled": provider_cancelled,
            "detail": "Cancelled locally" + (" and at provider." if provider_cancelled
                      else "; provider has no cancel API here, job may still finish/bill provider-side.")}

@app.post("/api/v1/generations/{gen_id}/retry")
def retry_generation(gen_id: int, user=Depends(current_user)):
    gen = core.one("SELECT * FROM generations WHERE id=? AND user_id=?", (gen_id, user["id"]))
    if not gen:
        raise HTTPException(404, "Generation not found")
    params = json.loads(gen["parameters"] or "{}")
    params.update({"routing_mode": "manual", "provider_id": gen["provider_id"],
                   "model_id": gen["model_id"], "allow_paid": True})
    body = GenerationIn(**{k: v for k, v in params.items() if k in GenerationIn.model_fields})
    return {"generations": [run_generation(user, body, BY_ID[gen["provider_id"]], gen["model_id"])]}

# ---------------- prompt tools (LLM) ----------------
def llm_routes(user, body: PromptIn):
    """Ordered (provider, model) candidates for prompt tools. Manual = exactly
    that provider. Otherwise every eligible free LLM, fastest first, so a slow/
    failing/empty free router falls back instead of silently doing nothing."""
    if body.provider_id:
        gen = GenerationIn(generation_type="text", prompt=body.idea,
                           provider_id=body.provider_id, model_id=body.model_id,
                           routing_mode="manual", allow_paid=body.allow_paid)
        if not body.model_id:
            models = [m for m in BY_ID[body.provider_id]["models"] if m["model_type"] == "llm"]
            if models:
                gen.model_id = models[0]["model_id"]
        return select_route(user["id"], gen)
    pool = eligible(user["id"], "text", body.allow_paid)
    if not pool:
        raise HTTPException(409, "No eligible free LLM provider is configured. "
                                 "Connect Groq/OpenRouter/Gemini in Providers, or allow paid.")
    pool.sort(key=lambda x: (0 if x[2] else 1,
                             -max(m["speed_rank"] for m in x[1]),
                             -max(m["quality_rank"] for m in x[1])))
    return [(p, max(models, key=lambda m: (m["speed_rank"], m["quality_rank"]))["model_id"])
            for p, models, _ in pool[:3]]

def llm_call(user, body: PromptIn, system: str, user_prompt: str):
    errors = []
    for provider, model in llm_routes(user, body):
        key, _ = key_for(user["id"], provider["id"])
        try:
            res = adapters.llm_chat(provider["id"], key, model, system, user_prompt)
            text = (res.get("text") or "").strip()
            if not text:
                raise adapters.ProviderError(
                    f"{provider['name']} returned an empty response (model {model})")
        except adapters.ProviderError as e:
            record_usage(user["id"], provider["id"], model, "FAILED")
            errors.append(str(e))
            continue
        record_usage(user["id"], provider["id"], model, "COMPLETED",
                     res.get("usage"), res.get("quota_headers"))
        mark_cred(user["id"], provider["id"], "CONNECTED")
        return {"provider_id": provider["id"], "model_id": model, "result": text,
                "fallback_errors": errors}
    raise HTTPException(502, "All configured LLM providers failed: " + " | ".join(errors))

@app.post("/api/v1/prompts/enhance")
def enhance(body: PromptIn, user=Depends(current_user)):
    system = ("You are a senior AI video prompt engineer. Expand the user's idea into ONE detailed "
              "production prompt covering: character appearance, environment, movement/choreography, "
              "camera angle and movement, lighting, visual effects, atmosphere, composition, ending frame. "
              "Original characters only, no copyrighted franchises. Output only the prompt.")
    return llm_call(user, body, system, f"Idea: {body.idea}\nStyle: {body.style or 'cinematic'}")

@app.post("/api/v1/prompts/story")
def story(body: PromptIn, user=Depends(current_user)):
    system = ("You are a screenwriter for short AI videos. Write: logline, characters (appearance, costume), "
              "then a scene-by-scene script with dialogue/voiceover lines and visual direction per scene. "
              "Keep visual continuity notes for character consistency across scenes.")
    return llm_call(user, body, system, f"Idea: {body.idea}\nStyle: {body.style or 'cinematic'}")

@app.post("/api/v1/prompts/storyboard")
def storyboard(body: PromptIn, user=Depends(current_user)):
    system = ("You are a storyboard artist. Output a numbered shot list. Each shot: duration seconds, "
              "shot type, camera movement, visual description (ready to paste as a text-to-video prompt), "
              "audio/voiceover line, transition to next shot. Maintain character/environment continuity.")
    return llm_call(user, body, system, f"Story/idea: {body.idea}\nStyle: {body.style or 'cinematic'}")

# ---------------- projects / scenes ----------------
@app.post("/api/v1/projects")
def create_project(body: ProjectIn, user=Depends(current_user)):
    pid = core.execute("INSERT INTO projects(user_id,title,description,project_type,created_at,updated_at) "
                       "VALUES(?,?,?,?,?,?)", (user["id"], body.title, body.description,
                       body.project_type, core.now(), core.now()))
    return core.one("SELECT * FROM projects WHERE id=?", (pid,))

@app.get("/api/v1/projects")
def list_projects(user=Depends(current_user)):
    return {"projects": core.rows("SELECT * FROM projects WHERE user_id=? ORDER BY updated_at DESC",
                                  (user["id"],))}

@app.get("/api/v1/projects/{pid}")
def get_project(pid: int, user=Depends(current_user)):
    proj = core.one("SELECT * FROM projects WHERE id=? AND user_id=?", (pid, user["id"]))
    if not proj:
        raise HTTPException(404, "Project not found")
    proj["scenes"] = core.rows("SELECT * FROM scenes WHERE project_id=? ORDER BY scene_number", (pid,))
    proj["generations"] = core.rows("SELECT * FROM generations WHERE project_id=? AND user_id=? "
                                    "ORDER BY created_at DESC", (pid, user["id"]))
    return proj

@app.patch("/api/v1/projects/{pid}")
def update_project(pid: int, body: ProjectIn, user=Depends(current_user)):
    if not core.one("SELECT id FROM projects WHERE id=? AND user_id=?", (pid, user["id"])):
        raise HTTPException(404, "Project not found")
    core.execute("UPDATE projects SET title=?,description=?,project_type=?,updated_at=? WHERE id=?",
                 (body.title, body.description, body.project_type, core.now(), pid))
    return core.one("SELECT * FROM projects WHERE id=?", (pid,))

@app.delete("/api/v1/projects/{pid}")
def delete_project(pid: int, user=Depends(current_user)):
    if not core.one("SELECT id FROM projects WHERE id=? AND user_id=?", (pid, user["id"])):
        raise HTTPException(404, "Project not found")
    core.execute("DELETE FROM scenes WHERE project_id=?", (pid,))
    core.execute("DELETE FROM projects WHERE id=?", (pid,))
    return {"ok": True}

@app.post("/api/v1/projects/{pid}/scenes")
def add_scene(pid: int, body: SceneIn, user=Depends(current_user)):
    if not core.one("SELECT id FROM projects WHERE id=? AND user_id=?", (pid, user["id"])):
        raise HTTPException(404, "Project not found")
    sid = core.execute("INSERT INTO scenes(project_id,scene_number,prompt,reference_assets,"
                       "generation_id,duration,created_at) VALUES(?,?,?,?,?,?,?)",
                       (pid, body.scene_number, body.prompt,
                        json.dumps(body.reference_assets or []), body.generation_id,
                        body.duration, core.now()))
    return core.one("SELECT * FROM scenes WHERE id=?", (sid,))

# ---------------- uploads / media / editor ----------------
ALLOWED = {"image/png", "image/jpeg", "image/webp", "video/mp4", "video/webm",
           "audio/mpeg", "audio/wav", "audio/mp4", "text/plain"}
MAX_UPLOAD = 100 * 1024 * 1024

@app.post("/api/v1/uploads")
async def upload(file: UploadFile = File(...), project_id: int | None = Form(None),
                 user=Depends(current_user)):
    if file.content_type not in ALLOWED:
        raise HTTPException(415, f"Unsupported file type {file.content_type}")
    ext = Path(file.filename or "file").suffix[:10]
    fname = f"up_{uuid.uuid4().hex[:12]}{ext}"
    dest = core.STORAGE / fname
    size = 0
    with open(dest, "wb") as f:
        while chunk := await file.read(1024 * 256):
            size += len(chunk)
            if size > MAX_UPLOAD:
                f.close(); dest.unlink(missing_ok=True)
                raise HTTPException(413, "Upload exceeds 100MB")
            f.write(chunk)
    media_type = (file.content_type or "").split("/")[0]
    mid = core.execute("INSERT INTO media_assets(user_id,project_id,file_name,storage_path,"
                       "media_type,mime_type,file_size,metadata,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                       (user["id"], project_id, file.filename, str(dest), media_type,
                        file.content_type, size, "{}", core.now()))
    return {"media_id": mid, "download_url": f"/api/v1/media/{mid}/download", "size": size}

@app.get("/api/v1/media")
def list_media(user=Depends(current_user), limit: int = 100):
    return {"media": core.rows("SELECT id,project_id,file_name,media_type,mime_type,file_size,created_at "
                               "FROM media_assets WHERE user_id=? ORDER BY created_at DESC LIMIT ?",
                               (user["id"], min(limit, 200)))}

@app.get("/api/v1/media/{mid}/download")
def download_media(mid: int, user=Depends(current_user)):
    m = core.one("SELECT * FROM media_assets WHERE id=? AND user_id=?", (mid, user["id"]))
    if not m or not Path(m["storage_path"]).exists():
        raise HTTPException(404, "Media not found")
    return FileResponse(m["storage_path"], media_type=m["mime_type"], filename=m["file_name"])

@app.delete("/api/v1/media/{mid}")
def delete_media(mid: int, user=Depends(current_user)):
    m = core.one("SELECT * FROM media_assets WHERE id=? AND user_id=?", (mid, user["id"]))
    if not m:
        raise HTTPException(404, "Media not found")
    Path(m["storage_path"]).unlink(missing_ok=True)
    core.execute("DELETE FROM media_assets WHERE id=?", (mid,))
    return {"ok": True}

@app.post("/api/v1/editor/merge")
def editor_merge(body: MergeIn, user=Depends(current_user)):
    """Real FFmpeg concat of the user's own video clips (re-encode for safety)."""
    if len(body.media_ids) < 2:
        raise HTTPException(422, "Pick at least 2 video clips to merge")
    paths = []
    for mid in body.media_ids:
        m = core.one("SELECT * FROM media_assets WHERE id=? AND user_id=?", (mid, user["id"]))
        if not m or m["media_type"] != "video" or not Path(m["storage_path"]).exists():
            raise HTTPException(404, f"Video media {mid} not found")
        paths.append(m["storage_path"])
    if not shutil.which("ffmpeg"):
        raise HTTPException(500, "FFmpeg is not installed on this server")
    out = core.STORAGE / f"merged_{uuid.uuid4().hex[:10]}.mp4"
    cmd = ["ffmpeg", "-y"]
    for pth in paths:
        cmd += ["-i", pth]
    n = len(paths)
    filt = "".join(f"[{i}:v][{i}:a]" for i in range(n)) + f"concat=n={n}:v=1:a=1[v][a]"
    cmd += ["-filter_complex", filt, "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-preset", "veryfast", "-c:a", "aac", str(out)]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    if proc.returncode != 0:
        # retry without audio (clips may be silent)
        filt = "".join(f"[{i}:v]" for i in range(n)) + f"concat=n={n}:v=1:a=0[v]"
        cmd = ["ffmpeg", "-y"]
        for pth in paths:
            cmd += ["-i", pth]
        cmd += ["-filter_complex", filt, "-map", "[v]", "-c:v", "libx264",
                "-preset", "veryfast", str(out)]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        if proc.returncode != 0:
            raise HTTPException(500, f"FFmpeg merge failed: {proc.stderr[-600:]}")
    mid = core.execute("INSERT INTO media_assets(user_id,project_id,file_name,storage_path,"
                       "media_type,mime_type,file_size,metadata,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                       (user["id"], body.project_id, f"{body.title}.mp4", str(out), "video",
                        "video/mp4", out.stat().st_size, json.dumps({"merged_from": body.media_ids}),
                        core.now()))
    return {"media_id": mid, "download_url": f"/api/v1/media/{mid}/download"}

# ---------------- trends ----------------
@app.get("/api/v1/trends")
def trends(user=Depends(current_user), region: str = "US", category: str | None = None):
    key, _ = key_for(user["id"], "youtube")
    if not key:
        return {"trends": [], "source": None,
                "detail": "Connect a YouTube Data API key in Providers to load real trending videos. "
                          "No fabricated metrics are shown."}
    import httpx
    params = {"part": "snippet,statistics", "chart": "mostPopular", "regionCode": region,
              "maxResults": 24, "key": key}
    if category:
        params["videoCategoryId"] = category
    r = httpx.get(f"{BY_ID['youtube']['base_url']}/videos", params=params, timeout=30)
    if r.status_code >= 300:
        raise HTTPException(502, f"YouTube API HTTP {r.status_code}: {r.text[:300]}")
    items = []
    for v in r.json().get("items", []):
        sn, st = v.get("snippet", {}), v.get("statistics", {})
        items.append({"topic": sn.get("title"), "channel": sn.get("channelTitle"),
                      "category_id": sn.get("categoryId"), "region": region,
                      "views": st.get("viewCount"), "likes": st.get("likeCount"),
                      "source_url": f"https://www.youtube.com/watch?v={v['id']}",
                      "thumbnail": (sn.get("thumbnails", {}).get("medium") or {}).get("url")})
        core.execute("INSERT INTO trends(source,topic,category,region,metrics,source_url,fetched_at) "
                     "VALUES('youtube',?,?,?,?,?,?)",
                     (sn.get("title"), sn.get("categoryId"), region,
                      json.dumps(st), items[-1]["source_url"], core.now()))
    return {"trends": items, "source": "YouTube Data API v3 (chart=mostPopular)",
            "fetched_at": core.now()}

@app.get("/api/v1/trends/categories")
def trend_categories(user=Depends(current_user)):
    return {"categories": [{"id": "1", "name": "Film & Animation"}, {"id": "10", "name": "Music"},
                           {"id": "20", "name": "Gaming"}, {"id": "24", "name": "Entertainment"},
                           {"id": "28", "name": "Science & Technology"}, {"id": "17", "name": "Sports"}]}

@app.post("/api/v1/trends/analyze")
def trend_analyze(body: TrendAnalyzeIn, user=Depends(current_user)):
    return llm_call(user, PromptIn(idea=body.topic, provider_id=body.provider_id,
                                   model_id=body.model_id, allow_paid=body.allow_paid),
                    "You analyze public content trends and propose ORIGINAL video concepts inspired by "
                    "formats/patterns — never copies of specific creators' work. Give: why it trends, "
                    "3 original concepts, hook lines, script outline, storyboard beats.",
                    f"Trending topic: {body.topic}")

@app.post("/api/v1/trends/ideas")
def trend_ideas(body: TrendAnalyzeIn, user=Depends(current_user)):
    return trend_analyze(body, user)

# ---------------- usage / dashboard / admin ----------------
@app.get("/api/v1/usage")
def usage(user=Depends(current_user)):
    by_status = core.rows("SELECT status,COUNT(*) c FROM usage_records WHERE user_id=? GROUP BY status",
                          (user["id"],))
    return {"total_requests": sum(r["c"] for r in by_status), "by_status": by_status,
            "remaining_quota": "Unknown (providers do not expose it via API here)"}

@app.get("/api/v1/usage/providers")
def usage_providers(user=Depends(current_user)):
    return {"providers": core.rows(
        "SELECT provider_id,COUNT(*) requests,MAX(created_at) last_request FROM usage_records "
        "WHERE user_id=? GROUP BY provider_id", (user["id"],))}

@app.get("/api/v1/usage/history")
def usage_history(user=Depends(current_user), limit: int = 100):
    return {"history": core.rows("SELECT * FROM usage_records WHERE user_id=? "
                                 "ORDER BY created_at DESC LIMIT ?", (user["id"], min(limit, 200)))}

@app.get("/api/v1/dashboard")
def dashboard(user=Depends(current_user)):
    # Was 27 cred_for() queries (one per provider) + 6 count/list queries,
    # each on a fresh Postgres connection -> >30s. Now 4 queries total on
    # the warm connection: counts in one subselect query, creds in one.
    uid = user["id"]
    counts = core.one(
        "SELECT (SELECT COUNT(*) FROM projects WHERE user_id=?) AS projects,"
        "(SELECT COUNT(*) FROM generations WHERE user_id=?) AS generations,"
        "(SELECT COUNT(*) FROM generations WHERE user_id=? AND status='PROCESSING') AS processing,"
        "(SELECT COUNT(*) FROM media_assets WHERE user_id=?) AS media",
        (uid, uid, uid, uid))
    cred_ids = {r["provider_id"] for r in core.rows(
        "SELECT provider_id FROM provider_credentials WHERE user_id=?", (uid,))}
    connected = [p["id"] for p in PROVIDERS if p["id"] in cred_ids or platform_key(p)]
    return {
        "user": user,
        "projects": counts["projects"],
        "generations": counts["generations"],
        "processing": counts["processing"],
        "media": counts["media"],
        "connected_providers": connected,
        "catalog_models": sum(len(p["models"]) for p in PROVIDERS),
        "recent_generations": core.rows("SELECT id,generation_type,provider_id,model_id,status,prompt,created_at "
                                        "FROM generations WHERE user_id=? ORDER BY created_at DESC LIMIT 8",
                                        (uid,)),
        "recent_projects": core.rows("SELECT * FROM projects WHERE user_id=? ORDER BY updated_at DESC LIMIT 6",
                                     (uid,)),
    }

@app.get("/api/v1/admin/overview")
def admin_overview(user=Depends(admin_user)):
    c = core.one(
        "SELECT (SELECT COUNT(*) FROM users) AS users,"
        "(SELECT COUNT(*) FROM generations) AS generations,"
        "(SELECT COUNT(*) FROM generations WHERE status='FAILED') AS failed,"
        "(SELECT COUNT(*) FROM generations WHERE status='PROCESSING') AS processing,"
        "(SELECT COUNT(*) FROM media_assets) AS media_files")
    return dict(c)

@app.get("/api/v1/admin/users")
def admin_users(user=Depends(admin_user)):
    return {"users": core.rows("SELECT id,email,username,role,created_at FROM users ORDER BY created_at")}

@app.get("/api/v1/admin/jobs")
def admin_jobs(user=Depends(admin_user)):
    return {"jobs": core.rows("SELECT g.id,g.user_id,g.provider_id,g.model_id,g.status,g.error_message,"
                              "g.created_at FROM generations g ORDER BY g.created_at DESC LIMIT 100")}

@app.get("/api/v1/admin/providers")
def admin_providers(user=Depends(admin_user)):
    counts = {r["provider_id"]: r["c"] for r in core.rows(
        "SELECT provider_id,COUNT(*) c FROM provider_credentials GROUP BY provider_id")}
    return {"providers": [{"id": p["id"], "name": p["name"], "adapter": p["adapter"],
                           "free_tier": p["free_tier"],
                           "users_connected": counts.get(p["id"], 0)} for p in PROVIDERS]}

@app.get("/api/v1/health")
def health():
    return {"ok": True, "app": "NEXORA AI STUDIO", "version": "1.0.0",
            "db": core.db_mode(), "google_login": core.google_enabled(),
            "secrets_configured": bool(core.JWT_SECRET and core.ENCRYPTION_SECRET),
            "ffmpeg": bool(shutil.which("ffmpeg"))}

# ---------------- frontend ----------------
FRONTEND = ROOT / "frontend"
if FRONTEND.exists():
    app.mount("/static", StaticFiles(directory=FRONTEND), name="static")

@app.get("/")
def index():
    f = FRONTEND / "index.html"
    if f.exists():
        return FileResponse(f)
    return JSONResponse({"app": "NEXORA AI STUDIO API", "docs": "/docs"})
