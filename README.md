# Pipecat voice agent with AssemblyAI: STT 3.7 Realtime Agent + TTS

Build a real-time voice agent using **Pipecat**, the open-source Voice AI framework, and AssemblyAI on both speech ends: **AssemblyAI STT 3.7 Realtime Agent** for speech-to-text and **AssemblyAI text-to-speech** for the agent's voice.

Pipecat's modular pipeline design means you can swap any component without touching the rest. AssemblyAI has first-party Pipecat services for both sides, `AssemblyAISTTService` and `AssemblyAITTSService`, so there's no manual WebSocket wiring, and one API key covers both.

## Why AssemblyAI in Pipecat?

AssemblyAI STT 3.7 Realtime Agent (`assemblyai-stt-3-7-realtime-agent`) is AssemblyAI's speech-to-text model for voice agents: 32 languages with native code switching, keyterm prompting, context carryover and Voice Focus, at **$0.45/hr**. Against Universal-3.6 Pro Realtime, the previous model, it makes 80% fewer number errors on Voice Code Bench, drops 38% fewer short replies and has a 14% lower word error rate ([research post](https://www.assemblyai.com/blog/assemblyai-stt-3-7-realtime-agent-research)).

The other end of the pipeline runs on AssemblyAI too. `AssemblyAITTSService` speaks with AssemblyAI-TTS-1.1 (`assemblyai-tts-1-1`) over a single WebSocket session for the whole call: it sends each sentence of the LLM's reply as its own request, cancels in-flight audio on barge-in without dropping the session, and uses per-word timings so an interrupted reply is saved to the LLM context only up to the word the user heard. AssemblyAI text-to-speech costs **$15 per 1M characters**.

> **Pipecat version:** use `pipecat-ai` 1.17.0 or newer. From 1.17.0, `assemblyai-stt-3-7-realtime-agent` is the default model for `AssemblyAISTTService`, and every Universal-3 Pro feature applies to it: built-in turn detection, prompting, `interruption_delay`, context carryover, `language_codes` and Voice Focus. On 1.16.0 the 3.7 model string is sent, but the service treats it as a legacy model and drops `agent_context`, `voice_focus`, `mode` and `language_codes`. Universal-3.6 Pro Realtime (`universal-3-6-pro`) is still supported if you need to pin it.

## Architecture

```
Daily.co WebRTC room
       │ audio
       ▼
  Pipecat pipeline
  ┌─────────────────────────────────────────────┐
  │ transport.input()                           │
  │      │                                      │
  │ AssemblyAI STT 3.7 Realtime Agent (STT)     │
  │      │ transcript + turn signal             │
  │ user aggregator (context + VAD)             │
  │      │                                      │
  │ OpenAI GPT-4o (streaming)                   │
  │      │ text chunks                          │
  │ AssemblyAI text-to-speech (TTS)             │
  │      │ audio                                │
  │ transport.output()                          │
  │      │                                      │
  │ assistant aggregator (conversation context) │
  └─────────────────────────────────────────────┘
```

Conversation context is **automatic**: the `LLMContextAggregatorPair` assistant aggregator at the end of the pipeline feeds each completed agent reply back to the STT model as context for the next user turn.

## Prerequisites

- Python 3.11+
- [AssemblyAI API key](https://www.assemblyai.com/dashboard/signup) (free account). It covers both speech-to-text and text-to-speech.
- [OpenAI API key](https://platform.openai.com/api-keys)
- [Daily.co API key](https://dashboard.daily.co) (the bot opens a Daily room for you to talk to it)

## Quick start

```bash
git clone https://github.com/kelsey-aai/voice-agent-pipecat-universal-3-6-pro.git
cd voice-agent-pipecat-universal-3-6-pro

python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt   # needs pipecat-ai 1.17.0 or newer

cp .env.example .env
# Edit .env with your API keys

# Start the bot (creates a Daily.co room and prints its URL)
python bot.py

# ...or join an existing room
python bot.py --url https://your-name.daily.co/your-room
```

Open the printed room URL in your browser, allow microphone access, and speak after the greeting.

If your environment has an older Pipecat, upgrade before running:

```bash
pip install -U "pipecat-ai[assemblyai,openai,daily,silero]>=1.17.0"
```

## STT 3.7 Realtime Agent settings

### Keyterm prompting

Boost accuracy on domain-specific vocabulary — included at no extra cost, no restart required:

```python
stt = AssemblyAISTTService(
    api_key=os.environ["ASSEMBLYAI_API_KEY"],
    settings=AssemblyAISTTService.Settings(
        model="assemblyai-stt-3-7-realtime-agent",
        keyterms_prompt=["AssemblyAI", "Pipecat", "YourBrandName"],
    ),
)
```

Essential for medical, legal, and financial applications where names and codes matter.

### Conversation context (Context Carryover)

The model keeps a short memory of the dialog and transcribes each user turn in the context of what your agent just said. After your agent asks *"What's your email address?"*, it can produce `user@assemblyai.com` instead of `user at assemblyai dot com`.

**In Pipecat this is automatic** — as long as your pipeline includes the `assistant_aggregator` from `LLMContextAggregatorPair`, the plugin feeds each completed agent reply to the model as `agent_context`. To seed context for the very first user reply, set `agent_context` at construction time:

```python
settings=AssemblyAISTTService.Settings(
    model="assemblyai-stt-3-7-realtime-agent",
    agent_context="Hi! Thanks for calling Acme. What's the email on your account?",
)
```

### Voice Focus (noisy audio)

Server-side noise suppression that isolates the primary voice and suppresses background audio before it reaches the model. Available on the Agent model. Use it instead of client-side noise cancellation:

```python
settings=AssemblyAISTTService.Settings(
    model="assemblyai-stt-3-7-realtime-agent",
    voice_focus="far-field",   # "near-field" for close-talking mics
)
```

### Multilingual support

The model code-switches natively across 32 languages, including mid-sentence switches, with no setting required. To steer toward known languages, pass up to 10 Pipecat `Language` values in `language_codes`, for example `language_codes=[Language.EN, Language.ES]`.

### Speaker labels (optional)

For multi-party conversations, enable per-turn speaker labels:

```python
settings=AssemblyAISTTService.Settings(
    model="assemblyai-stt-3-7-realtime-agent",
    speaker_labels=True,
)
```

## AssemblyAI text-to-speech

The TTS service in `bot.py` names its voice explicitly:

```python
tts = AssemblyAITTSService(
    api_key=os.environ["ASSEMBLYAI_API_KEY"],
    settings=AssemblyAITTSService.Settings(
        model="assemblyai-tts-1-1",
        voice="aai-kyla",  # Kyla, the voice used across the AssemblyAI docs
    ),
)
```

Set `voice` yourself: the plugin has a default voice of its own that differs from the API's, so leaving it out means an upgrade could change how your agent sounds. `voice` takes an AssemblyAI library slug such as `aai-kyla`, a voice ID from the [voice catalog](https://www.assemblyai.com/dashboard/text-to-speech/voices) in the AssemblyAI dashboard, or the slug of one of your cloned voices.

### Language

`language` takes a Pipecat `Language`. The API doesn't detect language, so match it to what your LLM writes, and pick a voice recorded in that language. `assemblyai-tts-1-1` speaks 25 languages: English, Spanish, French, German, Italian, Portuguese, Japanese, Mandarin Chinese, Cantonese, Korean, Hindi, Arabic, Vietnamese, Swedish, Dutch, Russian, Danish, Norwegian, Romanian, Finnish, Urdu, Catalan, Hebrew, Turkish and Afrikaans.

```python
from pipecat.transcriptions.language import Language

tts = AssemblyAITTSService(
    api_key=os.environ["ASSEMBLYAI_API_KEY"],
    settings=AssemblyAITTSService.Settings(
        voice="aai-constanza",  # Constanza, a Mexican Spanish voice
        language=Language.ES,
    ),
)
```

Changing `voice`, `language` or `model` mid-call reconnects the session.

### EU data residency and telephony

To keep text and audio in the EU, construct the service with `url="wss://tts.eu.assemblyai.com/v1/ws"`. A cloned voice only works in the data zone it was created in.

`sample_rate` defaults to the pipeline's output rate, so a phone pipeline running at 8 kHz gets 8 kHz audio without extra settings. The service accepts 8000, 16000, 22050, 24000, 44100 and 48000 Hz.

### One key for STT, LLM and TTS

Point `OpenAILLMService` at [LLM Gateway](https://www.assemblyai.com/products/llm-gateway) (`base_url="https://llm-gateway.assemblyai.com/v1"`, with your AssemblyAI key as `api_key`), and all three models run on one key and one bill.

## Tuning turn detection

In Pipecat mode (`vad_force_turn_endpoint=True`, the default), Pipecat's VAD + Smart Turn analyzer decide when the user is done, and `max_turn_silence` is auto-synced to `min_turn_silence`. Start with the `mode` preset and fine-tune from there:

```python
settings=AssemblyAISTTService.Settings(
    model="assemblyai-stt-3-7-realtime-agent",
    mode="balanced",       # "min_latency" · "balanced" · "max_accuracy"
    min_turn_silence=100,  # raise to 200–500 if entities split across turns
)
```

To let AssemblyAI's own turn detection control turn endings instead, set `vad_force_turn_endpoint=False` — then `max_turn_silence` is respected independently.

## Deploy to Pipecat Cloud

See [How to build and deploy a voice agent using Pipecat and AssemblyAI](https://www.assemblyai.com/blog/building-a-voice-agent-with-pipecat) for the Pipecat Cloud steps, including the ARM64 image requirement.

## Resources

- [AssemblyAI Pipecat integration guide](https://www.assemblyai.com/docs/voice-agents/pipecat-universal-3-5-pro)
- [AssemblyAI TTS on Pipecat](https://www.assemblyai.com/docs/tts/pipecat)
- [AssemblyAI TTS voices](https://www.assemblyai.com/docs/tts/voices)
- [Pipecat's AssemblyAI TTS reference](https://docs.pipecat.ai/api-reference/server/services/tts/assemblyai)
- [Pipecat docs](https://docs.pipecat.ai)
- [Pipecat GitHub](https://github.com/pipecat-ai/pipecat)


Companion repo for [Pipecat voice agent with AssemblyAI](https://www.assemblyai.com/blog/pipecat-voice-agent-with-assemblyai).
