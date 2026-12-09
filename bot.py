"""
Voice agent using Pipecat + AssemblyAI on both speech ends.

Stack:
  Transport — Daily.co WebRTC
  STT       — AssemblyAI STT 3.7 Realtime Agent (assemblyai-stt-3-7-realtime-agent)
  LLM       — OpenAI GPT-4o with streaming
  TTS       — AssemblyAI text-to-speech (assemblyai-tts-1-1, voice Kyla)

Requires pipecat-ai 1.17.0 or newer, the first release that treats
assemblyai-stt-3-7-realtime-agent as a Universal-3 Pro family model (and makes it
the AssemblyAISTTService default).
"""

import asyncio
import os
import sys

from dotenv import load_dotenv
from loguru import logger

from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.frames.frames import EndFrame, LLMRunFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.services.assemblyai.stt import AssemblyAISTTService
from pipecat.services.assemblyai.tts import AssemblyAITTSService
from pipecat.services.openai.llm import OpenAILLMService
from pipecat.transports.daily.transport import DailyParams, DailyTransport
from pipecat.workers.runner import WorkerRunner

from create_room import create_room

load_dotenv()

logger.remove(0)
logger.add(sys.stderr, level="DEBUG")

SYSTEM_PROMPT = """
You are a friendly, helpful voice assistant powered by AssemblyAI.
Start the conversation with a short greeting.
Keep responses under 2–3 sentences. Speak naturally — no markdown, no lists, no bullet points.
""".strip()


async def main(room_url: str, token: str | None = None):
    # ── Transport ───────────────────────────────────────────────────────────
    transport = DailyTransport(
        room_url,
        token,
        "Voice Assistant",
        DailyParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            transcription_enabled=False,  # We use AssemblyAI, not Daily transcription
        ),
    )

    # ── STT: AssemblyAI STT 3.7 Realtime Agent ──────────────────────────────
    stt = AssemblyAISTTService(
        api_key=os.environ["ASSEMBLYAI_API_KEY"],
        settings=AssemblyAISTTService.Settings(
            model="assemblyai-stt-3-7-realtime-agent",
            min_turn_silence=100,
        ),
        vad_force_turn_endpoint=True,  # Pipecat mode (default): VAD + Smart Turn control turns
    )

    # ── LLM ────────────────────────────────────────────────────────────────
    llm = OpenAILLMService(
        api_key=os.environ["OPENAI_API_KEY"],
        settings=OpenAILLMService.Settings(model="gpt-4o"),
    )

    # ── TTS: AssemblyAI text-to-speech ──────────────────────────────────────
    # Name the voice explicitly: the plugin's own default voice differs from
    # the API's, so an upgrade could otherwise change how the agent sounds.
    tts = AssemblyAITTSService(
        api_key=os.environ["ASSEMBLYAI_API_KEY"],
        settings=AssemblyAITTSService.Settings(
            model="assemblyai-tts-1-1",
            voice="aai-kyla",  # Kyla, the voice used across the AssemblyAI docs
        ),
    )

    # ── Conversation context ─────────────────────────────────────────────────
    # The assistant aggregator at the end of the pipeline feeds each completed
    # agent reply back to the model as conversation context automatically.
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    context = LLMContext(messages)
    user_aggregator, assistant_aggregator = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(vad_analyzer=SileroVADAnalyzer()),
    )

    # ── Pipeline ───────────────────────────────────────────────────────────
    pipeline = Pipeline(
        [
            transport.input(),
            stt,
            user_aggregator,
            llm,
            tts,
            transport.output(),
            assistant_aggregator,  # feeds each agent reply back as conversation context
        ]
    )

    worker = PipelineWorker(pipeline, params=PipelineParams())
    runner = WorkerRunner()
    await runner.add_workers(worker)

    @transport.event_handler("on_first_participant_joined")
    async def on_first_participant_joined(transport, participant):
        logger.info(f"Participant joined: {participant['id']}")
        # Greet the user on connection
        await worker.queue_frames([LLMRunFrame()])

    @transport.event_handler("on_participant_left")
    async def on_participant_left(transport, participant, reason):
        await worker.queue_frame(EndFrame())

    await runner.run()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(
        description="Pipecat voice agent with AssemblyAI STT 3.7 Realtime Agent and AssemblyAI TTS"
    )
    parser.add_argument(
        "--url",
        default=None,
        help="Daily.co room URL (optional; a new room is created if omitted)",
    )
    parser.add_argument("--token", default=None, help="Daily.co meeting token (optional)")
    args = parser.parse_args()

    room_url = args.url or create_room()
    print(f"Open this room in your browser and start talking: {room_url}")

    asyncio.run(main(room_url, args.token))
