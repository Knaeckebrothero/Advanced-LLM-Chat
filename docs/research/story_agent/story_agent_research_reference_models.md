# story_agent: reference report, models that hear (Q5)

- **Question:** Which models can listen to audio at the end of December 2026, through which API and in which request format, with which limits (length per clip and request, formats, sample rate, down-mixing), at what price (audio tokens per second, price per token), and which open ones could run on one 24 GB GPU or be hosted in the EU?
- **Lens:** Reference (official docs, model cards, price lists, policies)
- **Date:** 2026-12-30 · **Checkouts:** Advanced-LLM-Chat @ 254312e
- **Searched:** docs of OpenAI, Google (Gemini API, Google Cloud, Gemma), Anthropic, Mistral, Meta, Alibaba, Xiaomi, Cortecs, OVH, Nebius, Scaleway, OpenRouter; model cards and file lists on Hugging Face; docs of vLLM and llama.cpp; usage and retention policies; `backend/llm/`, `backend/services/speech/`, `catalog/models.json`, `requirements.txt`. No model was called for this report.

Labels: [V] read in our code · [P] primary external source · [S] secondary source · [I] inferred, not run · [U] unconfirmed. "Probe" is the live probe of this refinement, `story_agent_research_live_probe.md`.

## Answer

**The agent itself** (audio, tools, and audio documented inside a tool's result): GPT-6.3 Astra in the Responses API, and Gemini 3 and later in Google's own Interactions API. Only Astra fits the runtime we have. It costs $0.58 per hour of audio, takes 20 minutes per recording and 64 MiB of *decoded* audio per request. **A separate listener:** Gemini 4 over an OpenAI-compatible API, directly or through Cortecs in the EU ($0.17 to $0.46 per hour), or Voxtral Small from Mistral ($0.24). `gpt-audio-1.5` is older and dearer than Astra (about $1.15). No Claude, Kimi, GLM or DeepSeek model and no Gemma 4 26B or 31B takes audio. **On 24 GB:** Gemma 4 12B or E4B (30 s per clip), Voxtral Small (Q4), MOSS-Audio-8B and Qwen3-Omni-30B-A3B (Q4) fit by file size. They are listeners for short questions, not the agent. [P for the models, formats and prices; I for what fits on the GPU and for the cost per hour]

## Evidence

### 1. Can it be the agent?

| Model | Audio in a user message | Tools | Audio in a tool's result | Can be the agent? |
|---|---|---|---|---|
| GPT-6.3 Astra (Responses API) | Yes | Yes | Yes, documented | **Yes** |
| Gemini 4 Carbon, Neon, Hydrogen, Gemini Helium (Interactions API) | Yes | Yes | Yes, documented for Gemini 3 and later | Yes, but it needs an adapter of its own |
| The same, OpenAI-compatible endpoint or Cortecs | Yes | Yes | Not documented | Only if the audio follows in a user message, untested [I] |
| Meta Muse Spark 1.2, Muse Ember 1.1 | Yes | Yes | Not found | Possible. Muse Spark 1.3: audio "currently not fully supported" |
| Qwen3.8-Omni-Flash | Yes | Yes | Not found | Possible, quality unknown |
| Xiaomi MiMo-V2.6 Flash and Pro | Yes | Yes | Not found | Possible, quality unknown |
| gpt-audio-1.5 (Chat Completions) | Yes | Yes | Not found | No: 128k context, knowledge until September 2024, went by the words in the probe |
| Voxtral Small (2507) | Yes | Yes ("experimental" on the card) | Not found | No: 32k context |
| Claude, Kimi, GLM, DeepSeek, Gemma 4 26B and 31B, Muse Glimmer | No | Yes | – | Only with a separate listener |

Sources are in the rows below.

### 2. OpenAI

| # | Finding | Label | Source |
|---|---|---|---|
| O1 | "Only GPT-6.3 Astra" supports audio understanding in the Responses API. Since 2026-12-11 | P | https://developers.openai.com/api/docs/guides/audio-understanding.md, https://developers.openai.com/api/docs/changelog.md |
| O2 | Two forms: `{"type":"input_audio","audio_url":"data:audio/mpeg;base64,…"}` or `{"type":"input_audio","file_id":"file-…"}` (Files API, `purpose=user_data`). Remote URLs aren't accepted. Raw PCM needs `"format":{"type":"audio/pcm","sample_rate":…}` (8,000 to 48,000 Hz, mono, 16 bit) | P | same guide; https://developers.openai.com/api/reference/resources/responses/methods/create.md |
| O3 | Formats: wav, mp3, m4a, webm, ogg, pcm. No down-mixing or resampling is described for them | P | same guide |
| O4 | Limits: 20 min per recording; 100 MiB per upload, 50 MiB per data URL; **64 MiB of decoded audio per request, counting earlier turns and tool results**, else the error `audio_too_large` | P | same guide |
| O5 | Audio is allowed in user messages and in the outputs of function and custom tools (`function_call_output.output` as a list) | P | API reference, as O2 |
| O6 | About 600 context tokens per minute, billed as 1,200 input tokens per minute (20 per second) | P | same guide; https://developers.openai.com/api/docs/pricing.md |
| O7 | Per million tokens: $8 in, $0.40 cached, $10 cache write, $40 out. Above 272k input tokens $16, $0.80 and $60. Batch is half. 1,050,000 tokens of context | P | https://developers.openai.com/api/docs/models/gpt-6.3-astra.md |
| O8 | Caching covers audio: recording first, question last, at least 1,024 tokens, a `prompt_cache_breakpoint` can sit on the audio item | P | same guide |
| O9 | "To check a quote, tone of voice, or background sound, keep the relevant audio in context or resend just that segment" | P | same guide |
| O10 | For long audio the guide asks for clips in separate conversations, with times relative to the clip | P | same guide |
| O11 | `gpt-audio-1.5`: Chat Completions only, `{"type":"input_audio","input_audio":{"data":"<base64>","format":"wav"}}`, `mp3` or `wav`. Audio in $32, out $64, text $2.50 and $10 per million | P | https://developers.openai.com/api/docs/models/gpt-audio-1.5.md, https://developers.openai.com/api/docs/guides/audio-chat-completions.md, pricing page |
| O12 | `gpt-audio` and `gpt-audio-mini` end on 2027-01-20. `gpt-audio-1.5` is the replacement | P | https://developers.openai.com/api/docs/deprecations.md |
| O13 | The realtime models (`gpt-realtime-2.1`: $32 and $64 per million audio tokens) are for live talk over a session, and cost four times Astra's price per token | P | pricing page |
| O14 | Transcription only: `gpt-transcribe` $0.0045 per minute, `gpt-4o-transcribe-diarize` $0.006 | P | pricing page |
| O15 | The Python SDK has types for this audio since 3.67.0 (user messages) and 3.73.0 (tool results). We have 2.14.0 installed, whose type is an older form. Requests are plain dicts, so the new form should pass through | P, V, I | https://raw.githubusercontent.com/openai/openai-python/main/CHANGELOG.md; `requirements.txt`; `openai.types.responses.ResponseInputAudioParam` in the installed package |

**What 64 MiB decoded means for us [I].** The docs don't say at which rate they decode. Our speech is 44.1 kHz mono (`backend/services/speech/audio.py::RATE`) [V]. Kept at that rate with 16 bit, 64 MiB are 12.7 minutes. At 24 kHz they are 23 minutes, at 16 kHz 35 minutes. This counts *all* clips in the request, so an agent that listens scene after scene in one conversation reaches it, although its context is nearly empty. For an agent that hears, this is the limit that counts, not the tokens.

### 3. Google

| # | Finding | Label | Source |
|---|---|---|---|
| G1 | Current models with audio, tools and thinking: `gemini-4-carbon`, `gemini-4-neon`, `gemini-4-hydrogen`, `gemini-helium` | P | https://ai.google.dev/gemini-api/docs/models.md.txt |
| G2 | 32 tokens per second. Up to 9.5 hours per prompt. Several channels become one. "Downsampled to 16 Kbps". wav, mp3, aiff, aac, ogg, flac, m4a, opus, webm and others. Up to 20 MB inline, else the Files API | P | https://ai.google.dev/gemini-api/docs/audio.md.txt |
| G3 | A part of a file can be named by its start and end, and only that part is billed | P | same page |
| G4 | The page names emotion detection in speech and understanding of non-speech sounds as uses | P | same page |
| G5 | Interactions API: `{"type":"audio","data" or "uri","mime_type"}`. Gemini 3 and later take such blocks in `function_result.result` | P | https://ai.google.dev/gemini-api/docs/function-calling.md.txt |
| G6 | OpenAI-compatible endpoint (beta): `input_audio` with `data` and `format` in a user message | P | https://ai.google.dev/gemini-api/docs/openai.md.txt |
| G7 | Per million tokens in and out, audio as text: Carbon $4/$20, Neon $3/$15, Helium and Hydrogen $1.50/$7.50, 3.8 Flash $0.75/$3.75 until 2026-12-31 and then $1.50/$7.50, 3.5 Flash-Lite $0.30/$2.50 | P | https://ai.google.dev/gemini-api/docs/pricing.md.txt |
| G8 | `gemini-decision-2`: up to 1,000 yes/no, choice or rubric questions over one audio input, with a probability for each, $0.10 per million input tokens. An API of its own (v1beta), no tools, no history | P | https://ai.google.dev/gemini-api/docs/decisions-api.md.txt |
| G9 | Google Cloud: about 8.4 hours per prompt, 1,000 files. Carbon, Neon, Hydrogen, Helium and 3.8 Flash are listed for the EU multi-region | P | https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/capabilities/audio-understanding, https://docs.cloud.google.com/gemini-enterprise-agent-platform/resources/locations |

### 4. Others behind an API

| # | Finding | Label | Source |
|---|---|---|---|
| A1 | Claude: "All current models support text and image input, text output". The Messages API reference has no audio block | P | https://platform.claude.com/docs/en/models/overview.md, https://platform.claude.com/docs/en/api/messages/create.md |
| A2 | Voxtral Small: Chat Completions, `{"type":"input_audio","input_audio":"<base64>"}`. The value is a **string**, not an object. If part of an MP3 isn't read, Mistral says to send WAV | P | https://docs.mistral.ai/studio/audio/audio-in-chat |
| A3 | Voxtral Small: $0.004 per minute of audio, $0.10 and $0.30 per million text tokens. Up to 40 min for understanding, 32k context. Still the model of July 2025; the newer Voxtral models only transcribe or speak | P | https://docs.mistral.ai/models/model-cards/voxtral-small-25-07, https://huggingface.co/mistralai/Voxtral-Small-24B-2507 |
| A4 | Meta Model API: `input_audio` on Chat Completions and Responses, mp3 and wav. The docs say audio is "currently not fully supported" in Muse Spark 1.3 and use 1.2. Muse Ember 1.1 takes audio too. The documented example is transcription | P | https://ai.developer.meta.com/docs/features/video-understanding/, https://ai.developer.meta.com/docs/muse-ember |
| A5 | Muse Glimmer takes text and images, no audio | P | https://developer.meta.com/ai/models/muse-glimmer/ |
| A6 | Qwen3.8-Omni-Flash: Chat Completions and Responses, function calling, 1M context, 7 tokens per second. $0.113/$0.382 per million in Frankfurt | P | https://www.alibabacloud.com/help/en/model-studio/qwen-omni, https://www.alibabacloud.com/help/en/model-studio/model-pricing |
| A7 | MiMo-V2.6 Flash (open, MIT, 309B) and Pro: about 6.25 tokens per second, mp3, wav, flac, m4a, ogg, 50 MB as base64; `input_audio.data` is a data URL | P | https://mimo.mi.com/docs/en-US/quick-start/usage-guide/multimodal-understanding/audio-understanding |
| A8 | Kimi, GLM, DeepSeek, StepFun Step 5 and Grok: no audio in their input lists | P (the routers' lists) | https://openrouter.ai/api/v1/models, https://api.cortecs.ai/v1/models |

### 5. What an hour costs

Input only. Computed from the rates above [I]. An answer costs extra: 500 tokens from Astra are $0.02.

| Model | Tokens per hour | Per hour of audio |
|---|---|---|
| GPT-6.3 Astra | 72,000 billed, 36,000 in the context | **$0.58** (batch $0.29; EU residency $0.63; read again from the cache $0.03) |
| gpt-audio-1.5 | about 36,000 (from our own measurement, 55 tokens for 5.6 s) | about $1.15 |
| Gemini 4 Carbon | 115,200 | $0.46 |
| Gemini 4 Neon | 115,200 | $0.35 |
| Gemini Helium, Gemini 4 Hydrogen, 3.8 Flash from January 2027 | 115,200 | $0.17 |
| Gemini 3.5 Flash-Lite | 115,200 | $0.03 |
| Gemini Decision 2 | 115,200 | $0.01 |
| Voxtral Small | billed by the minute | $0.24 |
| Through Cortecs: Carbon, Neon, Hydrogen, Voxtral Small | its `audio_cost`, read as a price per second | €0.37, €0.28, €0.14, €0.27 |
| Muse Spark 1.2 | 45,000, if it counts like Muse Spark Open (12.5 per second) [U] | about $0.06 |
| Qwen3.8-Omni-Flash, MiMo-V2.6 | 25,200 and 22,500 | $0.01 or less |
| gpt-transcribe (words only) | – | $0.27 |

With Astra, a line of 5.6 s is about $0.001 and a scene of 40 s about $0.006. An agent loop sends the audio again with every further call. Those calls cost the cached price as long as the cache holds.

### 6. Open models and one 24 GB GPU

Sizes are the files on Hugging Face [P]. "Fits" is judged from the size alone, nothing was run [I].

| Model | Licence | Audio limits | Size | Fits 24 GB? |
|---|---|---|---|---|
| Gemma 4 12B | Apache 2.0 | 30 s per clip, 16 kHz mono, 25 tokens per second | 6.98 GB (QAT Q4) + 0.18 GB | Yes. See the warning below |
| Gemma 4 E2B, E4B | Apache 2.0 | the same | about 16 GB (E4B, unquantized) | Yes. Weak with tools: 42 % on Google's agent benchmark, the 12B has 69 % |
| Voxtral Small 24B | Apache 2.0 | 40 min | 14.33 GB (Q4_K_M, community) + 1.38 GB | Yes |
| MOSS-Audio-8B (Instruct, Thinking) | Apache 2.0 | not found | 18.1 GB | Yes. Made for speakers, emotion and sound events; a listener, no tools |
| Qwen3-Omni-30B-A3B | Apache 2.0 | 20 min for the hosted one | 18.56 GB (Q4_K_M) + 1.33 GB | Yes, with a small context |
| MiniCPM-o-5.5 | Apache 2.0 | not found | 21.17 GB (Q4_K_M) + 0.63 GB | Tight. Two days old, needs its own fork of llama.cpp |
| Nemotron 3 Nano Omni 30B | NVIDIA Open Model Agreement | 1 h, wav and mp3 | 22.42 GB (Q4_K_M) + 1.74 GB | No room for a context |
| Audio Flamingo Next | **NVIDIA OneWay Noncommercial** | 30 min, 16 kHz mono | 16.5 GB | Yes, but not usable for a general app |
| Phi-4-multimodal (February 2025) | MIT | 40 s suggested | 5.6B parameters | Yes. Old, no successor found |
| Muse Spark Open, MiMo-V2.6 Flash, Inkling, Inkling Small | various | – | 266B to 952B parameters | No |

Cards and files: https://huggingface.co/google/gemma-4-12B-it, https://huggingface.co/google/gemma-4-12B-it-qat-q4_0-gguf, https://huggingface.co/bartowski/mistralai_Voxtral-Small-24B-2507-GGUF, https://huggingface.co/OpenMOSS-Team/MOSS-Audio-8B-Thinking, https://huggingface.co/ggml-org/Qwen3-Omni-30B-A3B-Instruct-GGUF, https://huggingface.co/openbmb/MiniCPM-o-5_5-gguf, https://huggingface.co/ggml-org/NVIDIA-Nemotron-3-Nano-Omni-30B-A3B-GGUF, https://huggingface.co/nvidia/audio-flamingo-next-hf, https://huggingface.co/microsoft/Phi-4-multimodal-instruct, https://huggingface.co/blog/meta-muse-spark-open.

| # | Finding | Label | Source |
|---|---|---|---|
| L1 | Of the Gemma 4 family only E2B, E4B and 12B take audio. 26B-A4B and 31B take text and images | P | https://huggingface.co/google/gemma-4-12B-it, https://ai.google.dev/gemma/docs/capabilities/audio |
| L2 | **Warning for Gemma 4 12B:** users report that it stops understanding audio placed after a longer prompt (about 500 tokens with MLX, 4,000 to 8,000 with llama.cpp). E2B and E4B aren't affected. Still open | S | https://huggingface.co/google/gemma-4-12B-it/discussions/45 |
| L3 | vLLM serves Gemma 4 with audio (`vllm[audio]`, `--limit-mm-per-prompt '{"audio":1}'`) and takes `input_audio` and `audio_url` on Chat Completions | P | https://raw.githubusercontent.com/vllm-project/recipes/main/Google/Gemma4.md, https://raw.githubusercontent.com/vllm-project/vllm/main/docs/features/multimodal_inputs.md |
| L4 | llama.cpp's docs list audio for Gemma 4 E2B and E4B, Qwen3-Omni, Voxtral Mini 3B and Ultravox. Its source also has a file for the 12B. Voxtral *Small* isn't in the docs' list | P | https://github.com/ggml-org/llama.cpp/blob/master/docs/multimodal.md, `tools/mtmd/models/` there |

### 7. Hosted in the EU

| Host | Audio input over an OpenAI-compatible API | Label | Source |
|---|---|---|---|
| **Cortecs** (already a provider in our catalog) | Yes, Chat Completions, `input_audio` with `data` and `format`. Gemini 4 Carbon (€4.13/€20.65 per million), Neon (€3.06/€15.32), Hydrogen (€1.52/€7.57), 3.8 Flash, 3.5 Flash-Lite, and Voxtral Small (there without the tag for tools). **GPT-6.3 Astra is listed there without audio.** Gemini Helium isn't listed | P | https://docs.cortecs.ai/examples/audio-inputs, https://api.cortecs.ai/v1/models |
| **Mistral** | Yes, Voxtral Small, in the form of A2 | P | as A2 |
| **OpenAI**, EU residency | Yes for Astra (`eu.api.openai.com`), 10 % dearer, only after contact with sales | P | https://developers.openai.com/api/docs/guides/data-residency.md |
| **Google Cloud**, EU multi-region | Yes, G9. Its OpenAI-compatible endpoint wasn't checked | P | as G9 |
| **Alibaba**, Frankfurt | Yes, but the price list gives Qwen3.8-Omni-Flash there only the scope "Global": stored in Frankfurt, computed anywhere | P | A6, https://www.alibabacloud.com/help/en/model-studio/regions |
| **OVH** | No. Its Nemotron 3 Omni takes "text and images" by its page, although the model hears. Otherwise transcription | P | https://www.ovhcloud.com/en/public-cloud/ai-endpoints/catalog/nemotron3-omni-30b/ |
| **Nebius** | Not shown. Its Muse Spark Open page names text, image and video | P | https://nebius.com/services/token-factory/models/meta-muse-spark-open |
| **Scaleway** | Unconfirmed. Voxtral Small was described for 2025; its current docs couldn't be read | U | – |

### 8. Adult fiction in the input, and how long it is kept

| Provider | Consenting adults in fiction | Kept |
|---|---|---|
| OpenAI | The usage policies don't forbid it. They forbid sexual violence, non-consensual intimate content and anything sexual with minors, roleplay included. The Model Spec tells the model not to *write* erotica outside artistic and similar contexts, and allows it to transform sensitive text the user gives [P] | Abuse logs up to 30 days. Response state 30 days unless `store` is false. Uploaded files until deleted. Zero retention only after approval [P] |
| Google, Gemini API | The strictest one. Forbids generating or distributing sexually explicit content "created for the purpose of pornography or sexual gratification", with possible exceptions for art. Its abuse scan names sexually explicit content, and flagged content may be read by people [P] | 55 days [P] |
| Google Cloud | The same policy [P] | Helium, Neon and Carbon: logs up to 30 days. Other models: only flagged prompts, up to 90 days [P] |
| Mistral | Not forbidden. Only sexual exploitation and CSAM are named [P] | 30 days. Zero retention can be requested on pay-as-you-go and covers Chat Completions [P] |
| Meta | Not forbidden as text. Forbids intimate imagery, and cloned voices, of real people without consent [P] | "As needed", no number of days [P] |
| Alibaba | Policy not found. The extra guardrail that scans for it exists only in the Beijing region [P] | Up to 30 days. Zero retention through an account manager, Qwen3.8-Omni-Flash included [P] |
| Cortecs | The rules of the provider behind it apply [I] | Cortecs itself keeps prompts and answers only in memory while it routes them. What the providers behind it keep is in its product terms, not read [P] |
| Own GPU | The model's licence only | Nothing leaves the house |

Sources: https://openai.com/policies/usage-policies/, https://model-spec.openai.com/2026-10-29.html, https://developers.openai.com/api/docs/guides/your-data.md, https://policies.google.com/terms/generative-ai/use-policy, https://ai.google.dev/gemini-api/docs/usage-policies.md.txt, https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/abuse-monitoring, https://legal.mistral.ai/terms/usage-policy, https://legal.mistral.ai/terms/privacy-policy, https://docs.mistral.ai/admin/monitor-comply/zero-data-retention, https://ai.developer.meta.com/legal/acceptable-use-policy/, https://ai.developer.meta.com/legal/terms-of-service/, https://www.alibabacloud.com/help/en/model-studio/data-retention-policy, https://www.alibabacloud.com/help/en/model-studio/content-security, https://cortecs.ai/dpa.

## Claims checked

| Claim (`docs/story_agent.md`, "Measured") | Holds? | Label | Source |
|---|---|---|---|
| GPT-6.3 Astra takes `input_audio` with `audio_url` in the Responses API, also in `function_call_output` | Yes. The docs add `file_id` as a second way | P | O2, O5 |
| Not in Chat Completions | Fits the docs. The model page lists the endpoint and audio side by side, but the guide and the changelog promise audio only for the Responses API | P | O1, O7 |
| GPT-6 Astra and GPT-6.2 Sol: not supported | Yes, "only GPT-6.3 Astra" | P | O1 |
| Gemma 4 26B-A4B has no audio tower | Yes. **But three smaller Gemma 4 models hear**, so "Gemma 4 can't" would be wrong | P | L1 |
| `gpt-audio-1.5` works in Chat Completions | Yes, and only there | P | O11 |
| 160 input tokens for 5.6 s with the question | Fits: 5.6 s are 112 billed audio tokens | I | O6 |

## Fit to our constraints

- **Runtime.** The Responses adapter already puts the images of tool results into `function_call_output` (`backend/llm/openai_responses.py::prepare_input`) [V]. Audio takes the same way. For Chat Completions, images of tool results follow in a user message (`backend/llm/openai_chat.py::prepare_messages`, `TOOL_IMAGES_NOTE`) [V]. Audio could do the same for Gemini and others.
- **Three request forms.** `audio_url` (OpenAI Responses), an object with `data` and `format` (OpenAI Chat, Gemini, Cortecs, vLLM), and a bare string (Mistral). A flag `supports_audio` alone doesn't tell which.
- **Audio format.** All hosted ones above document MP3, so our files can go as they are. Mistral names WAV as the way out when an MP3 isn't read fully.
- **Private stories.** All hosted listeners keep the input for up to 30 days or more by default. The probe had no refusal with an intimate, not explicit scene. Explicit ones are untested.

## Not found

- At which sample rate OpenAI decodes for the 64 MiB limit.
- Whether OpenAI mixes stereo down.
- Audio in a `tool` message on Google's OpenAI-compatible endpoint, Meta, Alibaba, Xiaomi and Mistral.
- GPT-6.3 Astra with audio on Azure. Cortecs lists its Azure one without audio.
- Which of Cortecs' providers keep nothing.
- Scaleway's current audio models.
- An independent comparison of how well these models hear *acting*. Only the probe has numbers, for Astra and `gpt-audio-1.5`.

## Recommendation

1. Build audio for the Responses API first, with GPT-6.3 Astra as the agent that hears. It is the only one that needs no new adapter and has passed the probe.
2. Give every other agent a separate listener, set once by the admin. Default to Astra too. Let the setting take any catalog model with `supports_audio`, so Gemini through Cortecs or a local model can replace it.
3. Send cuts of a scene, not files of the whole play. Keep a count of the *decoded* length in a request and stay under about 10 minutes until the 64 MiB limit was measured with our MP3s.
4. In later turns, replace heard audio with a note of what was heard and which cut it was. The agent can listen again. This keeps the limit away and costs less.
5. Don't use `gpt-audio-1.5`: it is dearer, older and did worse in the probe.
6. Say in the settings which service hears the story. Don't choose Gemini by default for private stories: its policy is the strictest and the Gemini API keeps inputs 55 days.
7. For a listener at home, try Voxtral Small Q4 and MOSS-Audio-8B with the probe's clips before promising anything.

## New questions

- Does Astra describe the acting of an explicit scene between adults, or refuse?
- How many minutes of our 44.1 kHz MP3 fit into one Astra request before `audio_too_large`?
- Do Gemini 4 Hydrogen (through Cortecs) and a local model pass the probe's tests of mood and faults?

## Side-findings

| Finding | Label | Source |
|---|---|---|
| OpenAI's `tts-1`, `tts-1-hd` and `gpt-4o-mini-tts` end on 2027-01-06, in a week | P | https://developers.openai.com/api/docs/deprecations.md |
| Anthropic's usage policy has a section "Do Not Generate Sexually Explicit Content". It matters if a Claude model writes the play or is its agent | P | https://www.anthropic.com/legal/aup |
| Google changes its generative AI policy on 2027-01-05: the line on explicit content stays, and it may block inputs and outputs | P | https://policies.google.com/terms/generative-ai/use-policy/update |
| `docs/research/eu_inference_providers_for_open_models.md` says nothing about audio | V | that file |

## Confidence

**High** for which hosted models hear, their request forms and prices: read in the providers' own docs, and the OpenAI part matches the probe. **Medium** for the EU hosts (read from lists, not called) and for the policies (a provider can act more strictly than it writes). **Low** for the open models on 24 GB: only file sizes and cards were read.
