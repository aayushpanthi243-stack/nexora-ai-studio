"""Provider adapters. Every call is a real HTTP call to the provider's official API.
No adapter fabricates success: failures raise ProviderError with the real status.
"""
import base64, os, time
import httpx
from .registry import BY_ID

TIMEOUT = httpx.Timeout(120.0, connect=20.0)

class ProviderError(Exception):
    def __init__(self, message, status=None, retryable=False):
        super().__init__(message); self.status = status; self.retryable = retryable

def _err(resp, provider):
    retryable = resp.status_code in (408, 429, 500, 502, 503, 504)
    body = resp.text[:600]
    hints = {401:"invalid credentials",403:"forbidden / no access to this model",
             402:"insufficient credits",404:"model or endpoint not found",
             422:"provider rejected the input parameters",429:"rate limited / quota exhausted"}
    raise ProviderError(f"{provider}: HTTP {resp.status_code} {hints.get(resp.status_code,'')} — {body}",
                        resp.status_code, retryable)

def _quota_headers(resp):
    keep = {}
    for k, v in resp.headers.items():
        lk = k.lower()
        if "ratelimit" in lk or lk in ("retry-after", "x-requests-remaining"):
            keep[lk] = v
    return keep

def headers_for(p, key):
    a = p["adapter"]
    if a == "fal": return {"Authorization": f"Key {key}", "Content-Type": "application/json"}
    if a == "runway": return {"Authorization": f"Bearer {key}", "X-Runway-Version": "2024-11-06",
                              "Content-Type": "application/json"}
    if a == "elevenlabs": return {"xi-api-key": key, "Content-Type": "application/json"}
    if a == "gemini": return {"x-goog-api-key": key, "Content-Type": "application/json"}
    return {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}

# ---------------- connection test (real, read-only where possible) ----------------
def test_connection(provider_id, key):
    p = BY_ID[provider_id]; a = p["adapter"]
    if a == "interface_only":
        return {"ok": False, "status": "NOT_IMPLEMENTED",
                "detail": p.get("note") or "Adapter interface only in v1."}
    urls = {
        "openai_compat": f"{p['base_url']}/models",
        "gemini": f"{p['base_url']}/models",
        "replicate": f"{p['base_url']}/account",
                "luma": f"{p['base_url']}/ping",
        "elevenlabs": f"{p['base_url']}/user/subscription",
        "huggingface": "https://huggingface.co/api/whoami-v2",
        "stability": f"{p['base_url']}/v1/user/account",
        "youtube": f"{p['base_url']}/videos?part=snippet&chart=mostPopular&maxResults=1&key={key}",
    }
    if a in ("fal", "runway", "minimax"):
        return {"ok": None, "status": "KEY_SAVED_UNVERIFIED",
                "detail": f"{p['name']} has no verified free read-only key-test endpoint; key will be proven on first generation (Runway needs $10 min credits, separate from consumer plan)."}
    try:
        with httpx.Client(timeout=TIMEOUT) as c:
            r = c.get(urls[a], headers=headers_for(p, key) if a != "youtube" else {})
        if r.status_code < 300:
            detail = "Connection verified against provider API."
            try:
                data = r.json()
                if a in ("openai_compat", "gemini"):
                    items = data.get("data") or data.get("models") or []
                    detail = f"Connection verified. Provider lists {len(items)} models for this key."
            except Exception: pass
            return {"ok": True, "status": "CONNECTED", "detail": detail, "quota_headers": _quota_headers(r)}
        return {"ok": False, "status": f"HTTP_{r.status_code}", "detail": r.text[:400]}
    except Exception as e:
        return {"ok": False, "status": "NETWORK_ERROR", "detail": str(e)[:400]}

# ---------------- LLM ----------------
LLM_TIMEOUT = httpx.Timeout(50.0, connect=15.0)  # prompt tools must fail over, not hang

def llm_chat(provider_id, key, model, system, user, temperature=0.7):
    p = BY_ID[provider_id]
    try:
        return _llm_chat(provider_id, key, model, system, user, temperature)
    except ProviderError:
        raise
    except httpx.HTTPError as e:
        raise ProviderError(f"{p['name']}: network/timeout error — {e}")
    except (KeyError, IndexError, TypeError, ValueError) as e:
        raise ProviderError(f"{p['name']}: unexpected response shape ({e!r})")

def _llm_chat(provider_id, key, model, system, user, temperature=0.7):
    p = BY_ID[provider_id]
    with httpx.Client(timeout=LLM_TIMEOUT) as c:
        if p["adapter"] == "gemini":
            r = c.post(f"{p['base_url']}/models/{model}:generateContent",
                       headers=headers_for(p, key),
                       json={"systemInstruction": {"parts": [{"text": system}]},
                             "contents": [{"parts": [{"text": user}]}],
                             "generationConfig": {"temperature": temperature}})
            if r.status_code >= 300: _err(r, p["name"])
            data = r.json()
            text = "".join(part.get("text", "") for part in
                           data["candidates"][0]["content"]["parts"])
            return {"text": text, "usage": data.get("usageMetadata"), "quota_headers": _quota_headers(r)}
        if p["adapter"] != "openai_compat":
            raise ProviderError(f"{p['name']} has no LLM chat adapter in v1")
        r = c.post(f"{p['base_url']}/chat/completions", headers=headers_for(p, key),
                   json={"model": model, "temperature": temperature,
                         "messages": [{"role": "system", "content": system},
                                      {"role": "user", "content": user}]})
        if r.status_code >= 300: _err(r, p["name"])
        data = r.json()
        return {"text": data["choices"][0]["message"].get("content") or "",
                "usage": data.get("usage"), "quota_headers": _quota_headers(r)}

# ---------------- generation submit ----------------
def submit(provider_id, key, model, gen_type, prompt, params):
    """Returns dict: {status: COMPLETED|PROCESSING, output_url?, output_bytes?,
    ext?, request_id?, status_url?, response_url?, raw?}"""
    p = BY_ID[provider_id]; a = p["adapter"]
    if a == "interface_only":
        raise ProviderError(f"{p['name']}: adapter interface only in v1 — {p.get('note','')}")
    neg = params.get("negative_prompt") or None
    ratio = params.get("aspect_ratio", "16:9"); duration = params.get("duration")
    image_url = params.get("image_url") or params.get("reference_image_url")
    with httpx.Client(timeout=TIMEOUT, follow_redirects=True) as c:
        if a == "fal":
            body = {"prompt": prompt}
            if neg: body["negative_prompt"] = neg
            if ratio: body["aspect_ratio"] = ratio
            if duration: body["duration"] = str(duration)
            if image_url: body["image_url"] = image_url
            if params.get("seed") is not None: body["seed"] = params["seed"]
            r = c.post(f"{p['base_url']}/{model}", headers=headers_for(p, key), json=body)
            if r.status_code >= 300: _err(r, p["name"])
            d = r.json()
            return {"status": "PROCESSING", "request_id": d.get("request_id"),
                    "status_url": d.get("status_url"), "response_url": d.get("response_url"),
                    "quota_headers": _quota_headers(r)}
        if a == "replicate":
            inp = {"prompt": prompt, "aspect_ratio": ratio}
            if neg: inp["negative_prompt"] = neg
            if duration: inp["duration"] = duration
            if image_url: inp["first_frame_image"] = image_url; inp["image"] = image_url
            if "/" in model and ":" not in model:
                url = f"{p['base_url']}/models/{model}/predictions"; payload = {"input": inp}
            else:
                url = f"{p['base_url']}/predictions"; payload = {"version": model, "input": inp}
            r = c.post(url, headers={**headers_for(p, key), "Prefer": "wait=5"}, json=payload)
            if r.status_code >= 300: _err(r, p["name"])
            d = r.json()
            return _replicate_result(d, r)
        if a == "runway":
            body = {"model": model, "promptText": prompt,
                    "ratio": {"16:9": "1280:720", "9:16": "720:1280", "1:1": "960:960"}.get(ratio, "1280:720"),
                    "duration": int(duration or 5)}
            endpoint = "text_to_video"
            if image_url:
                body["promptImage"] = image_url; endpoint = "image_to_video"
            r = c.post(f"{p['base_url']}/{endpoint}", headers=headers_for(p, key), json=body)
            if r.status_code >= 300: _err(r, p["name"])
            d = r.json()
            return {"status": "PROCESSING", "request_id": d.get("id"),
                    "status_url": f"{p['base_url']}/tasks/{d.get('id')}",
                    "quota_headers": _quota_headers(r)}
        if a == "openai_compat":  # xAI video poll
            if d.get("done") or (d.get("status") or "").lower() in ("done", "completed", "succeeded"):
                url = _find_url(d)
                return ("COMPLETED", url, None if url else "xAI done but no video URL found")
            if (d.get("status") or "").lower() in ("failed", "error"):
                return ("FAILED", None, str(d)[:400])
            return ("PROCESSING", None, None)
        if a == "minimax":
            st = (d.get("status") or "").lower()
            if st == "success" and d.get("file_id"):
                rr = c.get(f"{p['base_url']}/v1/files/retrieve?file_id={d['file_id']}",
                           headers=headers_for(p, key))
                if rr.status_code >= 300:
                    return ("FAILED", None, f"MiniMax file retrieve HTTP {rr.status_code}")
                url = ((rr.json().get("file") or {}).get("download_url"))
                return ("COMPLETED", url, None if url else "MiniMax success but no download_url")
            if st in ("fail", "failed"):
                return ("FAILED", None, str(d)[:400])
            return ("PROCESSING", None, None)
        if a == "luma":
            body = {"prompt": prompt, "model": model, "aspect_ratio": ratio,
                    "resolution": params.get("resolution", "720p"),
                    "duration": f"{int(duration or 5)}s"}
            if image_url:
                body["keyframes"] = {"frame0": {"type": "image", "url": image_url}}
            r = c.post(f"{p['base_url']}/generations", headers=headers_for(p, key), json=body)
            if r.status_code >= 300: _err(r, p["name"])
            d = r.json()
            return {"status": "PROCESSING", "request_id": d.get("id"),
                    "status_url": f"{p['base_url']}/generations/{d.get('id')}",
                    "quota_headers": _quota_headers(r)}
        if a == "huggingface":
            r = c.post(f"{p['base_url']}/models/{model}", headers=headers_for(p, key),
                       json={"inputs": prompt, "parameters": {"negative_prompt": neg} if neg else {}})
            if r.status_code >= 300: _err(r, p["name"])
            return {"status": "COMPLETED", "output_bytes": r.content, "ext": "png",
                    "quota_headers": _quota_headers(r)}
        if a == "stability":
            r = c.post(f"{p['base_url']}/v2beta/stable-image/generate/core",
                       headers={"Authorization": f"Bearer {key}", "Accept": "image/*"},
                       files={"none": ("", "")},
                       data={"prompt": prompt, "aspect_ratio": ratio,
                             **({"negative_prompt": neg} if neg else {}),
                             **({"seed": str(params['seed'])} if params.get("seed") is not None else {})})
            if r.status_code >= 300: _err(r, p["name"])
            return {"status": "COMPLETED", "output_bytes": r.content, "ext": "png",
                    "quota_headers": _quota_headers(r)}
        if a == "gemini":  # image generation via generateContent
            r = c.post(f"{p['base_url']}/models/{model}:generateContent",
                       headers=headers_for(p, key),
                       json={"contents": [{"parts": [{"text": prompt}]}],
                             "generationConfig": {"responseModalities": ["IMAGE"]}})
            if r.status_code >= 300: _err(r, p["name"])
            for part in r.json()["candidates"][0]["content"]["parts"]:
                inline = part.get("inlineData") or part.get("inline_data")
                if inline:
                    return {"status": "COMPLETED",
                            "output_bytes": base64.b64decode(inline["data"]), "ext": "png",
                            "quota_headers": _quota_headers(r)}
            raise ProviderError("Gemini returned no image data for this model/prompt.")
        if a == "elevenlabs":
            voice = params.get("voice_id") or "21m00Tcm4TlvDq8ikWAM"  # Rachel (public default voice id)
            r = c.post(f"{p['base_url']}/text-to-speech/{voice}", headers=headers_for(p, key),
                       json={"text": prompt, "model_id": model})
            if r.status_code >= 300: _err(r, p["name"])
            return {"status": "COMPLETED", "output_bytes": r.content, "ext": "mp3",
                    "quota_headers": _quota_headers(r)}
        if a == "openai_compat" and gen_type == "video" and provider_id == "xai":
            body = {"model": model, "prompt": prompt, "aspect_ratio": ratio,
                    "duration": int(duration or 5)}
            if image_url: body["image_url"] = image_url
            r = c.post(f"{p['base_url']}/videos/generations", headers=headers_for(p, key), json=body)
            if r.status_code >= 300: _err(r, p["name"])
            d = r.json(); rid = d.get("request_id") or d.get("id")
            return {"status": "PROCESSING", "request_id": rid,
                    "status_url": f"{p['base_url']}/videos/{rid}",
                    "quota_headers": _quota_headers(r)}
        if a == "minimax":
            body = {"model": model, "prompt": prompt}
            if image_url: body["first_frame_image"] = image_url
            r = c.post(f"{p['base_url']}/v1/video_generation", headers=headers_for(p, key), json=body)
            if r.status_code >= 300: _err(r, p["name"])
            d = r.json(); tid = d.get("task_id")
            if not tid:
                raise ProviderError(f"MiniMax returned no task_id: {str(d)[:300]}")
            return {"status": "PROCESSING", "request_id": tid,
                    "status_url": f"{p['base_url']}/v1/query/video_generation?task_id={tid}",
                    "quota_headers": _quota_headers(r)}
        if a == "openai_compat" and gen_type == "image":
            r = c.post(f"{p['base_url']}/images/generations", headers=headers_for(p, key),
                       json={"model": model, "prompt": prompt, "n": 1})
            if r.status_code >= 300: _err(r, p["name"])
            d = r.json()["data"][0]
            if d.get("url"):
                return {"status": "COMPLETED", "output_url": d["url"], "quota_headers": _quota_headers(r)}
            return {"status": "COMPLETED", "output_bytes": base64.b64decode(d["b64_json"]),
                    "ext": "png", "quota_headers": _quota_headers(r)}
    raise ProviderError(f"{p['name']} does not support {gen_type} generation in v1")

def _replicate_result(d, resp=None):
    st = d.get("status")
    out = d.get("output")
    url = out[0] if isinstance(out, list) and out else out if isinstance(out, str) else None
    if st == "succeeded" and url:
        return {"status": "COMPLETED", "output_url": url, "request_id": d.get("id")}
    if st in ("failed", "canceled"):
        raise ProviderError(f"Replicate prediction {st}: {d.get('error')}")
    return {"status": "PROCESSING", "request_id": d.get("id"),
            "status_url": (d.get("urls") or {}).get("get")}

def _find_url(obj):
    if isinstance(obj, str) and obj.startswith("http"): return obj
    if isinstance(obj, dict):
        for k in ("video", "image", "url", "output", "images", "videos"):
            if k in obj:
                u = _find_url(obj[k])
                if u: return u
        for v in obj.values():
            u = _find_url(v)
            if u: return u
    if isinstance(obj, list):
        for v in obj:
            u = _find_url(v)
            if u: return u
    return None

def poll(provider_id, key, gen):
    """Returns (status, output_url_or_None, error_or_None)."""
    p = BY_ID[provider_id]; a = p["adapter"]
    status_url = gen.get("provider_status_url")
    if not status_url:
        return ("FAILED", None, "No provider status URL recorded for this job.")
    with httpx.Client(timeout=TIMEOUT, follow_redirects=True) as c:
        r = c.get(status_url, headers=headers_for(p, key))
        if r.status_code >= 300:
            return ("PROCESSING" if r.status_code in (408, 429, 500, 502, 503, 504) else "FAILED",
                    None, f"poll HTTP {r.status_code}: {r.text[:300]}")
        d = r.json()
        if a == "fal":
            st = (d.get("status") or "").upper()
            if st == "COMPLETED":
                rr = c.get(gen["provider_response_url"], headers=headers_for(p, key))
                if rr.status_code >= 300:
                    return ("FAILED", None, f"fal result HTTP {rr.status_code}: {rr.text[:300]}")
                url = _find_url(rr.json())
                return ("COMPLETED", url, None if url else "fal completed but no output URL found")
            if st in ("FAILED", "ERROR"):
                return ("FAILED", None, str(d)[:400])
            return ("PROCESSING", None, None)
        if a == "replicate":
            try:
                res = _replicate_result(d)
            except ProviderError as e:
                return ("FAILED", None, str(e))
            return (res["status"], res.get("output_url"), None)
        if a == "runway":
            st = (d.get("status") or "").upper()
            if st == "SUCCEEDED":
                out = d.get("output") or []
                return ("COMPLETED", out[0] if out else None, None)
            if st in ("FAILED", "CANCELLED"):
                return ("FAILED", None, str(d.get("failure") or d)[:400])
            return ("PROCESSING", None, None)
        if a == "openai_compat":  # xAI video poll
            if d.get("done") or (d.get("status") or "").lower() in ("done", "completed", "succeeded"):
                url = _find_url(d)
                return ("COMPLETED", url, None if url else "xAI done but no video URL found")
            if (d.get("status") or "").lower() in ("failed", "error"):
                return ("FAILED", None, str(d)[:400])
            return ("PROCESSING", None, None)
        if a == "minimax":
            st = (d.get("status") or "").lower()
            if st == "success" and d.get("file_id"):
                rr = c.get(f"{p['base_url']}/v1/files/retrieve?file_id={d['file_id']}",
                           headers=headers_for(p, key))
                if rr.status_code >= 300:
                    return ("FAILED", None, f"MiniMax file retrieve HTTP {rr.status_code}")
                url = ((rr.json().get("file") or {}).get("download_url"))
                return ("COMPLETED", url, None if url else "MiniMax success but no download_url")
            if st in ("fail", "failed"):
                return ("FAILED", None, str(d)[:400])
            return ("PROCESSING", None, None)
        if a == "luma":
            st = (d.get("state") or "").lower()
            if st == "completed":
                url = (d.get("assets") or {}).get("video") or (d.get("assets") or {}).get("image")
                return ("COMPLETED", url, None)
            if st == "failed":
                return ("FAILED", None, str(d.get("failure_reason") or d)[:400])
            return ("PROCESSING", None, None)
    return ("FAILED", None, f"No poll implementation for adapter {a}")

def cancel(provider_id, key, gen):
    p = BY_ID[provider_id]
    if p["adapter"] == "replicate" and gen.get("provider_request_id"):
        with httpx.Client(timeout=TIMEOUT) as c:
            r = c.post(f"{p['base_url']}/predictions/{gen['provider_request_id']}/cancel",
                       headers=headers_for(p, key))
        return r.status_code < 300
    return False  # other providers: local cancel only, job may still finish provider-side

def download(url, dest, max_bytes=300 * 1024 * 1024):
    if not url.startswith("https://"):
        raise ProviderError("Refusing to download non-HTTPS provider output URL")
    total = 0
    with httpx.Client(timeout=httpx.Timeout(300.0, connect=20.0), follow_redirects=True) as c:
        with c.stream("GET", url) as r:
            if r.status_code >= 300:
                raise ProviderError(f"Output download HTTP {r.status_code}")
            with open(dest, "wb") as f:
                for chunk in r.iter_bytes(1024 * 256):
                    total += len(chunk)
                    if total > max_bytes:
                        raise ProviderError("Provider output exceeds 300MB local cap")
                    f.write(chunk)
    return total
