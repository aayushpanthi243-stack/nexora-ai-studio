"""Provider capability registry.

Rules enforced here:
- A provider is only listed with capabilities its official API actually offers.
- free_tier: 'possible' = provider publicly offers a free tier/credits for API use
  (limits vary, never guaranteed), 'paid' = API is paid/credits, 'unknown' = not verified.
- Model ids are examples verified against public docs at build time; users may enter
  any custom model id their account supports. last_verified_at stays null until a
  live test with the user's own key succeeds.
- adapter 'interface_only' = no submit implementation yet (access/docs gated);
  the UI must show NOT CONFIGURED / NOT IMPLEMENTED honestly.
"""

def M(mid, name, mtype, caps, quality=3, speed=3, cost=3, **kw):
    d = {"model_id": mid, "display_name": name, "model_type": mtype, "capabilities": caps,
         "quality_rank": quality, "speed_rank": speed, "cost_rank": cost,
         "supported_aspect_ratios": kw.get("ratios", ["16:9", "9:16", "1:1"]),
         "supported_resolutions": kw.get("res", []), "max_duration": kw.get("max_duration"),
         "last_verified_at": None}
    return d

PROVIDERS = [
 # ---------------- LLM (OpenAI-compatible chat) ----------------
 {"id":"openrouter","name":"OpenRouter","types":["llm","image","video"],"adapter":"openai_compat",
  "base_url":"https://openrouter.ai/api/v1","docs":"https://openrouter.ai/docs","env":"OPENROUTER_API_KEY",
  "free_tier":"possible","models":[M("openrouter/free","OpenRouter Free Router","llm",["text"],3,3,5),
   M("meta-llama/llama-3.3-70b-instruct:free","Llama 3.3 70B (free)","llm",["text"],3,3,5)],
  "note":"Free :free text models: 20 req/min, 50/day (<$10 lifetime credits) or 1000/day. OpenRouter also documents POST /videos + /images; media adapter next, free video models not verified."},
 {"id":"groq","name":"Groq","types":["llm","audio"],"adapter":"openai_compat",
  "base_url":"https://api.groq.com/openai/v1","docs":"https://console.groq.com/docs","env":"GROQ_API_KEY",
  "free_tier":"possible","models":[M("openai/gpt-oss-120b","GPT-OSS 120B","llm",["text"],4,4,5),
   M("openai/gpt-oss-20b","GPT-OSS 20B","llm",["text"],3,5,5)],
  "note":"Free plan, no card. llama-3.3-70b-versatile shut down for free/dev tiers Aug 2026 — do not use it."},
 {"id":"gemini","name":"Google Gemini (AI Studio)","types":["llm","image"],"adapter":"gemini",
  "base_url":"https://generativelanguage.googleapis.com/v1beta","docs":"https://ai.google.dev/gemini-api/docs","env":"GOOGLE_AI_API_KEY",
  "free_tier":"possible","models":[M("gemini-3.6-flash","Gemini 3.6 Flash","llm",["text","vision"],4,5,5),
   M("gemini-2.5-flash-image","Gemini 2.5 Flash Image","image",["text-to-image","image-edit"],4,4,4)]},
 {"id":"xai","name":"xAI / Grok","types":["llm","image","video"],"adapter":"openai_compat",
  "base_url":"https://api.x.ai/v1","docs":"https://docs.x.ai","env":"XAI_API_KEY",
  "free_tier":"unknown","models":[M("grok-4","Grok 4","llm",["text","vision"],5,3,2),
   M("grok-2-image-1212","Grok 2 Image","image",["text-to-image"],4,4,2),
   M("grok-imagine-video","Grok Imagine Video (enter exact model id from your console)","video",["text-to-video","image-to-video"],5,3,2,max_duration=15)],
  "note":"Video: POST /v1/videos/generations + poll GET /v1/videos/{id} per docs; host may be api.grok.com for newer keys — verify in console."},
 {"id":"mistral","name":"Mistral AI","types":["llm"],"adapter":"openai_compat",
  "base_url":"https://api.mistral.ai/v1","docs":"https://docs.mistral.ai","env":"MISTRAL_API_KEY",
  "free_tier":"paid","note":"Current docs: Free mode has no free API usage (402 until prepaid/plan).","models":[M("mistral-large-latest","Mistral Large","llm",["text"],4,3,3),
   M("mistral-small-latest","Mistral Small","llm",["text"],3,5,4)]},
 {"id":"cerebras","name":"Cerebras","types":["llm"],"adapter":"openai_compat",
  "base_url":"https://api.cerebras.ai/v1","docs":"https://inference-docs.cerebras.ai","env":"CEREBRAS_API_KEY",
  "free_tier":"possible","models":[M("llama-3.3-70b","Llama 3.3 70B","llm",["text"],4,5,5)]},
 {"id":"together","name":"Together AI","types":["llm","image"],"adapter":"openai_compat",
  "base_url":"https://api.together.ai/v1","docs":"https://docs.together.ai","env":"TOGETHER_API_KEY",
  "free_tier":"unknown","models":[M("meta-llama/Llama-3.3-70B-Instruct-Turbo","Llama 3.3 70B Turbo","llm",["text"],4,4,3)]},
 {"id":"fireworks","name":"Fireworks AI","types":["llm"],"adapter":"openai_compat",
  "base_url":"https://api.fireworks.ai/inference/v1","docs":"https://docs.fireworks.ai","env":"FIREWORKS_API_KEY",
  "free_tier":"unknown","models":[M("accounts/fireworks/models/llama-v3p3-70b-instruct","Llama 3.3 70B","llm",["text"],4,4,3)]},
 {"id":"deepseek","name":"DeepSeek","types":["llm"],"adapter":"openai_compat",
  "base_url":"https://api.deepseek.com","docs":"https://api-docs.deepseek.com","env":"DEEPSEEK_API_KEY",
  "free_tier":"unknown","models":[M("deepseek-chat","DeepSeek Chat","llm",["text"],4,3,4)]},
 {"id":"nvidia_nim","name":"NVIDIA NIM","types":["llm"],"adapter":"openai_compat",
  "base_url":"https://integrate.api.nvidia.com/v1","docs":"https://docs.api.nvidia.com/nim","env":"NVIDIA_API_KEY",
  "free_tier":"possible","models":[M("meta/llama-3.3-70b-instruct","Llama 3.3 70B Instruct","llm",["text"],4,3,5)]},
 {"id":"sambanova","name":"SambaNova","types":["llm"],"adapter":"openai_compat",
  "base_url":"https://api.sambanova.ai/v1","docs":"https://docs.sambanova.ai","env":"SAMBANOVA_API_KEY",
  "free_tier":"possible","models":[M("Meta-Llama-3.3-70B-Instruct","Llama 3.3 70B Instruct","llm",["text"],4,5,5)]},
 {"id":"qwen","name":"Qwen (DashScope)","types":["llm"],"adapter":"openai_compat",
  "base_url":"https://dashscope-intl.aliyuncs.com/compatible-mode/v1","docs":"https://www.alibabacloud.com/help/en/model-studio","env":"DASHSCOPE_API_KEY",
  "free_tier":"unknown","models":[M("qwen-plus","Qwen Plus","llm",["text"],4,3,3)]},
 {"id":"cloudflare","name":"Cloudflare Workers AI","types":["llm","image"],"adapter":"interface_only",
  "base_url":"https://api.cloudflare.com/client/v4/accounts/{account_id}/ai/run","docs":"https://developers.cloudflare.com/workers-ai","env":"CLOUDFLARE_API_TOKEN",
  "free_tier":"possible","models":[],"note":"Needs account id + token; adapter interface only in v1."},
 {"id":"openai","name":"OpenAI (optional)","types":["llm","image","audio"],"adapter":"openai_compat",
  "base_url":"https://api.openai.com/v1","docs":"https://platform.openai.com/docs","env":"OPENAI_API_KEY",
  "free_tier":"paid","models":[M("gpt-4o-mini","GPT-4o mini","llm",["text","vision"],4,4,3)]},
 {"id":"anthropic","name":"Anthropic (optional)","types":["llm"],"adapter":"interface_only",
  "base_url":"https://api.anthropic.com/v1","docs":"https://docs.anthropic.com","env":"ANTHROPIC_API_KEY",
  "free_tier":"paid","models":[],"note":"Messages API adapter interface only in v1."},
 # ---------------- Image / Video aggregators ----------------
 {"id":"fal","name":"fal.ai","types":["image","video"],"adapter":"fal",
  "base_url":"https://queue.fal.run","docs":"https://docs.fal.ai","env":"FAL_API_KEY",
  "free_tier":"unknown","models":[
   M("fal-ai/flux/schnell","FLUX Schnell","image",["text-to-image"],4,5,4),
   M("fal-ai/flux/dev","FLUX Dev","image",["text-to-image"],5,3,3),
   M("fal-ai/kling-video/v2/master/text-to-video","Kling 2 Master T2V (via fal)","video",["text-to-video"],5,2,2,max_duration=10),
   M("fal-ai/minimax/video-01","MiniMax Video-01 (via fal)","video",["text-to-video","image-to-video"],4,3,3,max_duration=6),
   M("fal-ai/luma-dream-machine","Luma Dream Machine (via fal)","video",["text-to-video","image-to-video"],4,3,2,max_duration=5)]},
 {"id":"replicate","name":"Replicate","types":["image","video","audio"],"adapter":"replicate",
  "base_url":"https://api.replicate.com/v1","docs":"https://replicate.com/docs","env":"REPLICATE_API_TOKEN",
  "free_tier":"unknown","models":[
   M("black-forest-labs/flux-schnell","FLUX Schnell","image",["text-to-image"],4,5,4),
   M("black-forest-labs/flux-1.1-pro","FLUX 1.1 Pro","image",["text-to-image"],5,3,2),
   M("minimax/video-01","MiniMax Video-01","video",["text-to-video","image-to-video"],4,3,3,max_duration=6),
   M("luma/reframe-video","Luma Reframe (video edit)","video",["video-to-video"],4,3,2)]},
 {"id":"huggingface","name":"Hugging Face Inference","types":["llm","image","video"],"adapter":"interface_only",
  "base_url":"https://router.huggingface.co","docs":"https://huggingface.co/docs/inference-providers","env":"HUGGINGFACE_API_KEY",
  "free_tier":"paid","models":[],
  "note":"Official route is the InferenceClient SDK (partner-provider routing); no generic raw-HTTP image/video submit verified, and free users get no monthly credits. Interface only in v1."},
 {"id":"stability","name":"Stability AI (image API retired)","types":["audio"],"adapter":"interface_only",
  "base_url":"https://api.stability.ai","docs":"https://docs.stability.ai","env":"STABILITY_API_KEY",
  "free_tier":"unknown","models":[],
  "note":"Official release notes: Stable Image API retired 2026-12-10; remaining API is audio-focused. No image adapter built on a retired API."},
 # ---------------- Video-native ----------------
 {"id":"runway","name":"Runway","types":["video"],"adapter":"runway",
  "base_url":"https://api.dev.runwayml.com/v1","docs":"https://docs.dev.runwayml.com","env":"RUNWAY_API_KEY",
  "free_tier":"paid","models":[M("gen4_turbo","Gen-4 Turbo","video",["image-to-video"],5,3,2,max_duration=10),
   M("gen3a_turbo","Gen-3 Alpha Turbo","video",["image-to-video","text-to-video"],4,3,2,max_duration=10)]},
 {"id":"luma","name":"Luma AI","types":["video","image"],"adapter":"luma",
  "base_url":"https://api.lumalabs.ai/dream-machine/v1","docs":"https://docs.lumalabs.ai","env":"LUMA_API_KEY",
  "free_tier":"paid","note":"Legacy Dream Machine API for existing keys. New keys: Luma Agents API (agents.lumalabs.ai/v1, ray-3.2) — explicitly no free tier; Agents adapter is next.","models":[M("ray-2","Ray 2","video",["text-to-video","image-to-video"],5,3,2,max_duration=9),
   M("ray-flash-2","Ray Flash 2","video",["text-to-video","image-to-video"],4,4,3,max_duration=9)]},
 {"id":"kling","name":"Kling AI (direct)","types":["video"],"adapter":"interface_only",
  "base_url":"https://api.klingai.com","docs":"https://docs.qingque.cn","env":"KLING_API_KEY",
  "free_tier":"unknown","models":[],"note":"Direct API uses AK/SK JWT signing + approved access; use Kling via fal.ai meanwhile."},
 {"id":"minimax","name":"MiniMax / Hailuo (direct)","types":["video"],"adapter":"minimax",
  "base_url":"https://api.minimax.io","docs":"https://platform.minimax.io/docs","env":"MINIMAX_API_KEY",
  "free_tier":"unknown","models":[M("video-01","MiniMax Video-01 / Hailuo","video",["text-to-video","image-to-video"],4,3,3,max_duration=6)],
  "note":"Legacy v1 endpoints (POST /v1/video_generation, query + file retrieve). Newer H3 v2 API needs topped-up pay-as-you-go balance."},
 {"id":"veo","name":"Google Gemini Video / Veo","types":["video"],"adapter":"interface_only",
  "base_url":"https://generativelanguage.googleapis.com/v1beta","docs":"https://ai.google.dev/gemini-api/docs/video","env":"GOOGLE_AI_API_KEY",
  "free_tier":"paid","models":[],"note":"Video is paid-tier only in Gemini API (current model family gemini-omni; Veo 3.1 Preview shut down 2026-10-22). Long-running adapter interface only in v1."},
 {"id":"seedance","name":"BytePlus / Seedance","types":["video"],"adapter":"interface_only",
  "base_url":"https://ark.ap-southeast.bytepluses.com/api/v3","docs":"https://docs.byteplus.com","env":"BYTEPLUS_API_KEY",
  "free_tier":"unknown","models":[],"note":"Adapter interface only in v1 pending verified account access."},
 # ---------------- Audio ----------------
 {"id":"elevenlabs","name":"ElevenLabs","types":["audio"],"adapter":"elevenlabs",
  "base_url":"https://api.elevenlabs.io/v1","docs":"https://elevenlabs.io/docs","env":"ELEVENLABS_API_KEY",
  "free_tier":"possible","models":[M("eleven_multilingual_v2","Eleven Multilingual v2","audio",["text-to-speech"],5,3,3),
   M("eleven_flash_v2_5","Eleven Flash v2.5","audio",["text-to-speech"],4,5,4)]},
 # ---------------- Data ----------------
 {"id":"youtube","name":"YouTube Data API (trends)","types":["data"],"adapter":"youtube",
  "base_url":"https://youtube.googleapis.com/youtube/v3","docs":"https://developers.google.com/youtube/v3","env":"YOUTUBE_DATA_API_KEY",
  "free_tier":"possible","models":[]},
]

BY_ID = {p["id"]: p for p in PROVIDERS}

STYLE_PRESETS = {
 "cinematic": ["Hollywood cinematic","Ultra-realistic","Film noir","Sci-fi","Cyberpunk","Fantasy","Historical","Documentary"],
 "anime": ["Anime fighting","Anime cinematic","Dark fantasy anime","Shonen battle","Martial arts","Sword fighting","Supernatural action","Anime transformation"],
 "other": ["3D animation","Original 3D family-animation characters","Horror","Thriller","Nature","Travel","Advertisement","Product commercial","Explainer","Social media reels"],
}

# Official API-key pages (verified well-known console URLs; omitted where unsure,
# UI then falls back to docs link). Never a key itself — just where to create one.
KEY_URLS = {
 "openrouter": "https://openrouter.ai/keys",
 "groq": "https://console.groq.com/keys",
 "gemini": "https://aistudio.google.com/apikey",
 "veo": "https://aistudio.google.com/apikey",
 "xai": "https://console.x.ai",
 "mistral": "https://console.mistral.ai/api-keys",
 "cerebras": "https://cloud.cerebras.ai",
 "together": "https://api.together.ai/settings/api-keys",
 "fireworks": "https://fireworks.ai/account/api-keys",
 "deepseek": "https://platform.deepseek.com/api_keys",
 "nvidia_nim": "https://build.nvidia.com/settings/api-keys",
 "sambanova": "https://cloud.sambanova.ai/apis",
 "qwen": "https://www.alibabacloud.com/help/en/model-studio/get-api-key",
 "cloudflare": "https://dash.cloudflare.com/profile/api-tokens",
 "openai": "https://platform.openai.com/api-keys",
 "anthropic": "https://console.anthropic.com/settings/keys",
 "fal": "https://fal.ai/dashboard/keys",
 "replicate": "https://replicate.com/account/api-tokens",
 "huggingface": "https://huggingface.co/settings/tokens",
 "stability": "https://platform.stability.ai/account/keys",
 "runway": "https://dev.runwayml.com",
 "elevenlabs": "https://elevenlabs.io/app/settings/api-keys",
 "youtube": "https://console.cloud.google.com/apis/credentials",
}

def provider_public(p, cred=None, platform_configured=False):
    configured = bool(cred) or platform_configured
    return {
        "id": p["id"], "name": p["name"], "types": p["types"], "adapter": p["adapter"],
        "base_url": p["base_url"], "docs": p["docs"], "env": p["env"],
        "key_url": KEY_URLS.get(p["id"]),
        "free_tier": p["free_tier"], "note": p.get("note"),
        "status": ("NOT_IMPLEMENTED" if p["adapter"] == "interface_only"
                   else "CONFIGURED" if configured else "NOT_CONFIGURED"),
        "key_source": ("user" if cred else "platform" if platform_configured else None),
        "enabled": bool(cred["enabled"]) if cred else configured,
        "last_status": cred.get("last_status") if cred else None,
        "last_error": cred.get("last_error") if cred else None,
        "last_success_at": cred.get("last_success_at") if cred else None,
        "quota": "Unknown",  # never invented; snapshots shown separately when observed
        "models": p["models"],
    }
