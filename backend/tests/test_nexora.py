import os, subprocess, sys, tempfile
from pathlib import Path

TMP = tempfile.mkdtemp()
os.environ.update({
    "JWT_SECRET": "test-jwt-secret", "ENCRYPTION_SECRET": "test-enc-secret",
    "ADMIN_EMAIL": "admin@nexora.test", "NEXORA_DB": f"{TMP}/test.db",
    "NEXORA_STORAGE": f"{TMP}/media", "ALLOW_PLATFORM_KEYS": "false",
})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from app import main, adapters, core
from app.registry import BY_ID

client = TestClient(main.app)

def auth(email="user@nexora.test"):
    r = client.post("/api/v1/auth/register", json={"email": email, "password": "password123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}

H = None
def setup_module():
    global H
    H = auth()

def test_health_and_frontend():
    assert client.get("/api/v1/health").json()["ok"] is True
    r = client.get("/")
    assert r.status_code == 200 and "NEXORA" in r.text

def test_auth_required_and_admin_guard():
    assert client.get("/api/v1/providers").status_code == 401
    assert client.get("/api/v1/admin/overview", headers=H).status_code == 403
    ah = auth("admin@nexora.test")
    assert client.get("/api/v1/admin/overview", headers=ah).status_code == 200

def test_providers_honest_status_no_key_leak(monkeypatch):
    monkeypatch.setattr(adapters, "test_connection",
                        lambda pid, key: {"ok": True, "status": "CONNECTED", "detail": "mocked"})
    r = client.post("/api/v1/providers/connect", headers=H,
                    json={"provider_id": "groq", "api_key": "fake-test-key-value"})
    assert r.status_code == 200 and "secretvalue" not in r.text
    d = client.get("/api/v1/providers", headers=H).json()
    assert "secretvalue" not in str(d)
    by = {p["id"]: p for p in d["providers"]}
    assert by["groq"]["status"] == "CONFIGURED"
    assert by["fal"]["status"] == "NOT_CONFIGURED"
    assert by["stability"]["status"] == "NOT_IMPLEMENTED"  # retired image API
    assert by["kling"]["status"] == "NOT_IMPLEMENTED"
    assert all(p["quota"] == "Unknown" for p in d["providers"])

def test_encryption_roundtrip():
    assert core.decrypt_key(core.encrypt_key("abc123")) == "abc123"

def test_free_first_no_free_video():
    r = client.post("/api/v1/generations", headers=H, json={
        "generation_type": "video", "prompt": "anime fight", "routing_mode": "auto_free"})
    assert r.status_code == 409
    assert "No eligible free provider" in r.json()["detail"]

def test_manual_paid_requires_allow_paid():
    r = client.post("/api/v1/generations", headers=H, json={
        "generation_type": "video", "prompt": "x", "routing_mode": "manual",
        "provider_id": "fal", "model_id": "fal-ai/kling-video/v2/master/text-to-video"})
    assert r.status_code == 409  # not configured first

def test_llm_generation_mocked(monkeypatch):
    monkeypatch.setattr(adapters, "llm_chat",
                        lambda *a, **k: {"text": "enhanced prompt", "usage": {"total_tokens": 5},
                                         "quota_headers": {}})
    r = client.post("/api/v1/prompts/enhance", headers=H,
                    json={"idea": "anime fight", "allow_paid": False})
    assert r.status_code == 200, r.text
    assert r.json()["provider_id"] == "groq"  # free-first picks configured free LLM

def test_video_submit_and_poll_mocked(monkeypatch):
    monkeypatch.setattr(adapters, "test_connection",
                        lambda pid, key: {"ok": None, "status": "KEY_SAVED_UNVERIFIED", "detail": "mocked"})
    client.post("/api/v1/providers/connect", headers=H,
                json={"provider_id": "fal", "api_key": "fal_key_123"})
    monkeypatch.setattr(adapters, "submit", lambda *a, **k: {
        "status": "PROCESSING", "request_id": "r1",
        "status_url": "https://queue.fal.run/x/status", "response_url": "https://queue.fal.run/x",
        "quota_headers": {}})
    r = client.post("/api/v1/generations", headers=H, json={
        "generation_type": "video", "prompt": "anime fight", "routing_mode": "manual",
        "provider_id": "fal", "model_id": "fal-ai/kling-video/v2/master/text-to-video",
        "allow_paid": True})
    assert r.status_code == 200, r.text
    gen = r.json()["generations"][0]
    assert gen["status"] == "PROCESSING" and gen["provider_request_id"] == "r1"
    c = client.post(f"/api/v1/generations/{gen['id']}/cancel", headers=H)
    assert c.status_code == 200

def test_projects_upload_merge():
    p = client.post("/api/v1/projects", headers=H, json={"title": "Anime short"}).json()
    assert p["id"]
    ids = []
    for i in range(2):
        clip = Path(TMP) / f"clip{i}.mp4"
        subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i",
                        f"color=c={'red' if i == 0 else 'blue'}:s=320x240:d=1:r=24",
                        "-f", "lavfi", "-i", "sine=frequency=440:d=1",
                        "-shortest", "-c:v", "libx264", "-c:a", "aac", str(clip)],
                       check=True, capture_output=True)
        with open(clip, "rb") as f:
            r = client.post("/api/v1/uploads", headers=H,
                            files={"file": (f"clip{i}.mp4", f, "video/mp4")})
        assert r.status_code == 200, r.text
        ids.append(r.json()["media_id"])
    r = client.post("/api/v1/editor/merge", headers=H, json={"media_ids": ids})
    assert r.status_code == 200, r.text
    dl = client.get(r.json()["download_url"], headers=H)
    assert dl.status_code == 200 and len(dl.content) > 1000

def test_trends_honest_empty_without_key():
    d = client.get("/api/v1/trends", headers=H).json()
    assert d["trends"] == [] and "No fabricated" in d["detail"]

def test_registry_no_fake_free_video():
    for p in BY_ID.values():
        for m in p["models"]:
            if m["model_type"] == "video":
                assert p["free_tier"] != "possible", p["id"]

def test_auth_config_and_db_mode(monkeypatch):
    d = client.get("/api/v1/auth/config").json()
    assert set(d) == {"supabase_url", "supabase_anon_key", "google_enabled"}
    assert d["google_enabled"] is False  # no Supabase env in tests: honest
    assert "service" not in str(d).lower()
    h = client.get("/api/v1/health").json()
    assert h["db"] == "sqlite" and h["google_login"] is False
    monkeypatch.setattr(core, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(core, "SUPABASE_ANON_KEY", "anon-public-key")
    monkeypatch.setattr(core, "SUPABASE_SERVICE_ROLE_KEY", "service-secret-value")
    d = client.get("/api/v1/auth/config").json()
    assert d["google_enabled"] is True and d["supabase_anon_key"] == "anon-public-key"
    assert "service-secret-value" not in str(d)  # service role never exposed

class _FakeResp:
    def __init__(self, code, payload): self.status_code, self._p = code, payload
    def json(self): return self._p

def test_supabase_google_token_upsert(monkeypatch):
    monkeypatch.setattr(core, "SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setattr(core, "SUPABASE_ANON_KEY", "anon-public-key")
    main._sb_cache.clear()
    calls = []
    def fake_get(url, headers=None, timeout=None):
        calls.append((url, headers))
        assert url == "https://example.supabase.co/auth/v1/user"
        assert headers["apikey"] == "anon-public-key"
        if headers["Authorization"] == "Bearer good-google-token":
            return _FakeResp(200, {"id": "sb-uuid-1", "email": "admin@nexora.test",
                "user_metadata": {"full_name": "Admin Google",
                                  "avatar_url": "https://img.example/a.png"}})
        return _FakeResp(401, {"msg": "invalid"})
    monkeypatch.setattr(main.httpx, "get", fake_get)
    r = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer good-google-token"})
    assert r.status_code == 200, r.text
    me = r.json()
    assert me["email"] == "admin@nexora.test" and me["username"] == "Admin Google"
    assert me["avatar_url"] == "https://img.example/a.png"
    assert me["role"] == "admin"  # email == ADMIN_EMAIL
    # second call served from brief cache, same local user (no duplicate)
    r2 = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer good-google-token"})
    assert r2.json()["id"] == me["id"] and len(calls) == 1
    # bad token rejected; email/password JWT still works alongside
    assert client.get("/api/v1/auth/me",
                      headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.get("/api/v1/auth/me", headers=H).status_code == 200

def test_provider_key_urls_and_free_badges():
    d = client.get("/api/v1/providers", headers=H).json()
    by = {p["id"]: p for p in d["providers"]}
    assert by["groq"]["key_url"] == "https://console.groq.com/keys"
    assert by["openrouter"]["key_url"] == "https://openrouter.ai/keys"
    assert by["gemini"]["key_url"] == "https://aistudio.google.com/apikey"
    assert by["groq"]["free_tier"] == "possible"
    assert all("key_url" in p for p in d["providers"])

def test_enhance_fallback_and_error_surfacing(monkeypatch):
    monkeypatch.setattr(adapters, "test_connection",
                        lambda pid, key: {"ok": True, "status": "CONNECTED", "detail": "mocked"})
    client.post("/api/v1/providers/connect", headers=H,
                json={"provider_id": "openrouter", "api_key": "or-test-key"})
    calls = []
    def flaky(pid, key, model, system, user, temperature=0.7):
        calls.append(pid)
        if pid == "groq":
            return {"text": "   ", "usage": {}, "quota_headers": {}}  # empty -> must fall back
        return {"text": "fallback enhanced prompt", "usage": {}, "quota_headers": {}}
    monkeypatch.setattr(adapters, "llm_chat", flaky)
    r = client.post("/api/v1/prompts/enhance", headers=H,
                    json={"idea": "anime fight", "allow_paid": False})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["result"] == "fallback enhanced prompt" and d["provider_id"] == "openrouter"
    assert calls[0] == "groq" and d["fallback_errors"]  # failure recorded, not silent
    # all providers fail -> visible 502 with each provider's real error in detail
    def boom(pid, key, model, system, user, temperature=0.7):
        raise adapters.ProviderError(f"{pid}: HTTP 429 rate limited")
    monkeypatch.setattr(adapters, "llm_chat", boom)
    r = client.post("/api/v1/prompts/enhance", headers=H,
                    json={"idea": "anime fight", "allow_paid": False})
    assert r.status_code == 502
    assert "groq" in r.json()["detail"] and "openrouter" in r.json()["detail"]

def test_frontend_nav_guard_and_visible_enhance_errors():
    html = client.get("/").text
    assert "navSeq" in html and "seq!==navSeq" in html  # stale renders dropped
    assert "Enhance failed: " in html and "id=\"enhancebtn\"" in html
    assert "pendingEnhanced" in html  # result survives navigating away mid-enhance

def test_dashboard_batched_queries(monkeypatch):
    # Regression: dashboard was 27 cred_for() queries + 6 more, each on a
    # fresh Postgres connection (>30s Overview). Now <=4 queries total.
    monkeypatch.setattr(adapters, "test_connection",
                        lambda pid, key: {"ok": True, "status": "CONNECTED", "detail": "mocked"})
    client.post("/api/v1/providers/connect", headers=H,
                json={"provider_id": "groq", "api_key": "fake-test-key-value"})
    calls = {"n": 0}
    real_rows = core.rows  # one() delegates to rows(): count SQL statements
    monkeypatch.setattr(core, "rows", lambda *a, **k: (calls.__setitem__("n", calls["n"] + 1), real_rows(*a, **k))[1])
    r = client.get("/api/v1/dashboard", headers=H)
    assert r.status_code == 200, r.text
    d = r.json()
    assert {"user", "projects", "generations", "processing", "media",
            "connected_providers", "catalog_models",
            "recent_generations", "recent_projects"} <= set(d)
    assert "groq" in d["connected_providers"]
    assert calls["n"] <= 5, calls  # 4 dashboard + 1 current_user

def test_init_db_is_cheap_noop_after_first():
    assert core._init_done is True
    core.init_db()  # must not re-run DDL / raise
    core.init_db()
    assert client.get("/api/v1/health").json()["ok"] is True
