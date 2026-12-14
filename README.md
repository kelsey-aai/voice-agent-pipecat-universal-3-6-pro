# Pipecat voice agent with AssemblyAI-STT-3.7-Realtime-Agent and AssemblyAI-TTS-1.1

Companion code for [How to Build a Real-Time Voice Agent with Pipecat](https://hackernoon.com/how-to-build-a-real-time-voice-agent-with-pipecat).

A real-time voice agent built with **Pipecat**, the open-source Voice AI framework created by Daily. AssemblyAI runs both speech ends: **AssemblyAI-STT-3.7-Realtime-Agent** (`assemblyai-stt-3-7-realtime-agent`) listens and decides when the user has finished speaking, and **AssemblyAI-TTS-1.1** (`assemblyai-tts-1-1`, voice `aai-kyla`) speaks the replies. An OpenAI model runs the conversation, and the agent joins a Daily WebRTC room.

> The repository name is historical. The code uses AssemblyAI-STT-3.7-Realtime-Agent.

## Architecture

```
Daily.co WebRTC room
        │ audio
        ▼
Pipecat pipeline
┌──────────────────────────────────────────────┐
│ transport.input()                            │
│      │                                       │
│ AssemblyAI-STT-3.7-Realtime-Agent (STT)      │
│      │ transcript + turn signal              │
│ user context aggregator                      │
│      │                                       │
│ OpenAI LLM (streaming)                       │
│      │ text chunks                           │
│ AssemblyAI-TTS-1.1 (TTS)                     │
│      │ audio                                 │
│ transport.output()                           │
│      │                                       │
│ assistant context aggregator                 │
└──────────────────────────────────────────────┘
```

- **Turn detection:** AssemblyAI's built-in turn detection (`vad_force_turn_endpoint=False`, `mode="balanced"`). The model ends the turn when the transcript reads as complete, holds it open when the user stops mid-entity (a phone number, an email address), and forces it closed at `max_turn_silence`.
- **Barge-in:** on by default through the STT service's `should_interrupt` argument. Silero VAD on the user aggregator uses the same threshold as AssemblyAI's VAD (`0.2`).
- **Conversation context:** the assistant aggregator at the end of the pipeline feeds each completed agent reply back to the STT model, which helps on short answers such as "yes" or an email address.
- **Transcript logging:** the aggregators' `on_user_turn_stopped` and `on_assistant_turn_stopped` events log each turn.

## Files

| File | What it does |
|---|---|
| `bot.py` | The voice agent: Daily transport, AssemblyAI STT, OpenAI LLM, AssemblyAI TTS, transcript logging. |
| `create_room.py` | Creates a Daily room that expires in one hour and prints its URL. |
| `requirements.txt` | Pinned dependencies (`pipecat-ai>=1.17.0`). |
| `.env.example` | The three API keys the bot reads. |

## Prerequisites

- Python 3.11+
- [AssemblyAI API key](https://www.assemblyai.com/dashboard/signup). One key covers speech-to-text and text-to-speech, and new accounts get $50 in free credits for both.
- [Daily.co API key](https://dashboard.daily.co)
- [OpenAI API key](https://platform.openai.com/api-keys)

## Quick start

```bash
git clone https://github.com/kelsey-aai/voice-agent-pipecat-universal-3-6-pro.git
cd voice-agent-pipecat-universal-3-6-pro

python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# Edit .env with your three API keys

# Create a Daily room and copy the URL it prints
python create_room.py

# Start the bot in that room
python bot.py --url https://your-subdomain.daily.co/some-room-name
```

Open the room URL in your browser, allow microphone access, and start talking. Use headphones so the agent doesn't hear its own voice.

You need `pipecat-ai` 1.17.0 or newer: older versions don't recognize `assemblyai-stt-3-7-realtime-agent`. To upgrade an existing environment:

```bash
pip install -U "pipecat-ai[assemblyai,openai,daily,silero]>=1.17.0"
```

## Tuning

### Turn detection

`mode="balanced"` sets `min_turn_silence` (128 ms) and `max_turn_silence` (1280 ms) for you. The other presets are `"min_latency"` and `"max_accuracy"`. Set either value in `Settings` to override the preset. If your agent collects phone numbers or email addresses, raise `max_turn_silence` so a user who pauses mid-number isn't cut off. See [Turn detection](https://www.assemblyai.com/docs/streaming/turn-detection).

### Domain vocabulary

```python
stt = AssemblyAISTTService(
    api_key=os.environ["ASSEMBLYAI_API_KEY"],
    settings=AssemblyAISTTService.Settings(
        model="assemblyai-stt-3-7-realtime-agent",
        keyterms_prompt=["Kubernetes", "kubectl", "etcd", "kube-proxy"],
    ),
)
```

Up to 100 terms per session, each up to 50 characters.

### Multiple speakers

```python
settings=AssemblyAISTTService.Settings(
    model="assemblyai-stt-3-7-realtime-agent",
    speaker_labels=True,
    max_speakers=2,
)
```

Final transcripts carry a speaker label (A, B, and so on). Add `speaker_format="[{speaker}] {text}"` to write the label into the text the LLM sees.

### Languages

AssemblyAI-STT-3.7-Realtime-Agent supports [32 languages](https://www.assemblyai.com/docs/streaming/multilingual-transcription) and switches between them within a session with no configuration. Set `language_codes` (for example `["en", "es"]`) to steer it toward the languages your users speak. For the agent's replies, set `language` on the TTS service to the language your LLM writes in.

### Voice

`bot.py` names the voice and model explicitly, because the Pipecat plugin's default voice differs from the API's default. `voice` takes an AssemblyAI library slug such as `aai-kyla` or the slug of a [cloned voice](https://www.assemblyai.com/docs/tts/cloned-voices).

### Run the LLM on your AssemblyAI key

Point `OpenAILLMService` at AssemblyAI's [LLM Gateway](https://www.assemblyai.com/docs/llm-gateway/quickstart), which speaks the OpenAI Chat Completions API:

```python
llm = OpenAILLMService(
    api_key=os.environ["ASSEMBLYAI_API_KEY"],
    base_url="https://llm-gateway.assemblyai.com/v1",
    settings=OpenAILLMService.Settings(model="gemma-4-31b"),
)
```

LLM Gateway is paid: the free credits cover speech-to-text and text-to-speech, not LLM Gateway usage.

## Rate limits

Concurrency is unlimited, but AssemblyAI limits how many new streaming sessions an account can open per minute: 5 per minute on a free account and 200 per minute on a paid account. Each call to this bot opens one speech-to-text session and one text-to-speech session. See [Rate limits](https://www.assemblyai.com/docs/streaming/rate-limits).

## Deploying

For Pipecat Cloud, restructure `bot.py` around a `bot(runner_args)` entry point and add a Dockerfile, then deploy with the Pipecat CLI. The [Pipecat quickstart](https://docs.pipecat.ai/pipecat/get-started/quickstart) shows the layout. Self-hosted, the bot is a standard Python process that needs network egress to Daily, AssemblyAI and OpenAI.

## Resources

- [AssemblyAI-STT-3.7-Realtime-Agent on Pipecat](https://www.assemblyai.com/docs/voice-agents/pipecat)
- [AssemblyAI Streaming TTS on Pipecat](https://www.assemblyai.com/docs/tts/pipecat)
- [AssemblyAI-STT-3.7-Realtime-Agent research](https://www.assemblyai.com/blog/assemblyai-stt-3-7-realtime-agent-research)
- [Pipecat documentation](https://docs.pipecat.ai)
- [Pipecat GitHub](https://github.com/pipecat-ai/pipecat)
- [Daily.co documentation](https://docs.daily.co)
