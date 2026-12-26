# Provider integration guide (verified 2026-12-26 against official docs)
Implemented: OpenAI-compatible LLM adapter (OpenRouter, Groq, Mistral, Cerebras,
Together api.together.ai, Fireworks /inference/v1, DeepSeek no-/v1, NVIDIA NIM,
SambaNova, Qwen DashScope, OpenAI, xAI) + Gemini generateContent + fal queue
(Key auth, use returned status/response URLs) + Replicate predictions/account +
Runway (X-Runway-Version 2024-11-06, text_to_video/image_to_video, tasks poll,
$10 min credits) + Luma legacy Dream Machine (new keys: Agents API, no free tier)
+ MiniMax v1 video_generation/query/files + ElevenLabs xi-api-key TTS +
YouTube videos.list chart=mostPopular (10k units/day free).
Free tiers documented: OpenRouter :free (20/min; 50 or 1000/day), Groq free tier,
Gemini limited text models (video paid-only), Cerebras $5 trial, Fireworks $1
starter, NVIDIA prototyping <=40RPM, YouTube quota. Mistral: no free API usage.
HF: SDK-only + no free credits. Stability image API retired 2026-12-10.
Interface-only pending verified access: Kling (AK/SK JWT), Gemini Video, Seedance,
Cloudflare (account id), Anthropic Messages, HF SDK adapter, Luma Agents,
OpenRouter /videos+/images. Adding a provider = registry entry + adapter branch
(test/submit/poll) + mocked tests; never mark working until live-key tested.
