# bot.py
"""
Voice agent using Pipecat + AssemblyAI on both speech ends.

Stack:
  Transport — Daily.co WebRTC
  STT       — AssemblyAI-STT-3.7-Realtime-Agent (assemblyai-stt-3-7-realtime-agent)
  LLM       — OpenAI with streaming
  TTS       — AssemblyAI-TTS-1.1 (assemblyai-tts-1-1, voice Kyla)

Requires pipecat-ai 1.17.0 or newer.
"""

import asyncio
import os
import sys

from dotenv import load_dotenv
from loguru import logger

from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.audio.vad.vad_analyzer import VADParams
from pipecat.frames.frames import EndFrame, LLMRunFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    AssistantTurnStoppedMessage,
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
    UserTurnStoppedMessage,
)
from pipecat.services.assemblyai.stt import AssemblyAISTTService
from pipecat.services.assemblyai.tts import AssemblyAITTSService
from pipecat.services.openai.llm import OpenAILLMService
from pipecat.transports.daily.transport import DailyParams, DailyTransport
from pipecat.workers.runner import WorkerRunner

load_dotenv()

logger.remove(0)
logger.add(sys.stderr, level="DEBUG")

SYSTEM_PROMPT = """
You are a friendly, helpful voice assistant.
Start the conversation with a short greeting.
Keep responses under 2–3 sentences. Speak naturally — no markdown, no lists, no bullet points.
""".strip()

# Silero (used for barge-in) should agree with AssemblyAI's own VAD on what
# counts as speech, so both use the STT's default threshold.
VAD_THRESHOLD = 0.2


async def main(room_url: str, token: str | None = None):
    # Transport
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

    # STT: AssemblyAI-STT-3.7-Realtime-Agent
    stt = AssemblyAISTTService(
        api_key=os.environ["ASSEMBLYAI_API_KEY"],
        # AssemblyAI decides when the user has finished speaking
        vad_force_turn_endpoint=False,
        settings=AssemblyAISTTService.Settings(
            model="assemblyai-stt-3-7-realtime-agent",
            mode="balanced",
            vad_threshold=VAD_THRESHOLD,
        ),
    )

    # LLM
    llm = OpenAILLMService(api_key=os.environ["OPENAI_API_KEY"])

    # TTS: AssemblyAI-TTS-1.1
    # Name the voice and model explicitly: the plugin's default voice differs
    # from the API's default.
    tts = AssemblyAITTSService(
        api_key=os.environ["ASSEMBLYAI_API_KEY"],
        settings=AssemblyAITTSService.Settings(
            model="assemblyai-tts-1-1",
            voice="aai-kyla",
        ),
    )

    # Conversation context
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    context = LLMContext(messages)
    user_aggregator, assistant_aggregator = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(
            vad_analyzer=SileroVADAnalyzer(params=VADParams(confidence=VAD_THRESHOLD))
        ),
    )

    # Transcript logging
    @user_aggregator.event_handler("on_user_turn_stopped")
    async def on_user_turn_stopped(aggregator, strategy, message: UserTurnStoppedMessage):
        logger.info(f"[user] {message.content}")

    @assistant_aggregator.event_handler("on_assistant_turn_stopped")
    async def on_assistant_turn_stopped(aggregator, message: AssistantTurnStoppedMessage):
        if message.content:
            logger.info(f"[assistant] {message.content}")

    # Pipeline
    pipeline = Pipeline(
        [
            transport.input(),
            stt,
            user_aggregator,
            llm,
            tts,
            transport.output(),
            assistant_aggregator,
        ]
    )

    worker = PipelineWorker(pipeline, params=PipelineParams())
    runner = WorkerRunner()
    await runner.add_workers(worker)

    @transport.event_handler("on_first_participant_joined")
    async def on_first_participant_joined(transport, participant):
        logger.info(f"Participant joined: {participant['id']}")
        # Have the LLM greet the user
        await worker.queue_frames([LLMRunFrame()])

    @transport.event_handler("on_participant_left")
    async def on_participant_left(transport, participant, reason):
        await worker.queue_frame(EndFrame())

    await runner.run()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Pipecat voice agent")
    parser.add_argument("--url", required=True, help="Daily.co room URL")
    parser.add_argument("--token", default=None, help="Daily.co meeting token (optional)")
    args = parser.parse_args()

    asyncio.run(main(args.url, args.token))
