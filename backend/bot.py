#
# Copyright (c) 2024–2025, Daily
#
# SPDX-License-Identifier: BSD 2-Clause License
#

"""Looper Voice — Pipecat Voice Agent for Define Golf Course IVR

Voice pipeline:  mic → Deepgram STT → GPT-4o LLM → Cartesia TTS → speaker

Transports supported:
  --transport webrtc     : browser-based testing via http://localhost:7860/client
  --transport websocket  : Telnyx phone calls (requires TELNYX_API_KEY + webhook)
  --transport daily      : Daily.co video rooms
"""

import asyncio
import datetime
import re
import io
import mimetypes
import os
import sys
import wave
import phonenumbers

# Windows maps .js and .css to wrong MIME types by default, which breaks
# the WebRTC browser UI from loading its JavaScript/CSS assets.
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/css", ".css")

import aiofiles
from dotenv import load_dotenv
from loguru import logger
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.frames.frames import AudioRawFrame, LLMRunFrame
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.runner import PipelineRunner
from pipecat.pipeline.task import PipelineParams, PipelineTask
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    AssistantTurnStoppedMessage,
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
    UserTurnStoppedMessage,
)
from pipecat.processors.audio.audio_buffer_processor import AudioBufferProcessor
from pipecat.runner.types import (
    DailyRunnerArguments,
    RunnerArguments,
    SmallWebRTCRunnerArguments,
    WebSocketRunnerArguments,
)
from pipecat.runner.utils import parse_telephony_websocket
from pipecat.serializers.telnyx import TelnyxFrameSerializer
from pipecat.serializers.twilio import TwilioFrameSerializer
from pipecat.services.cartesia.tts import CartesiaTTSService
from pipecat.services.deepgram.stt import DeepgramSTTService
from pipecat.services.openai.llm import OpenAILLMService
from pipecat.services.openai.tts import OpenAITTSService
from pipecat.transports.base_transport import BaseTransport, TransportParams
from pipecat.transports.websocket.fastapi import (
    FastAPIWebsocketParams,
    FastAPIWebsocketTransport,
)
from pipecat_whisker import WhiskerObserver
from pipecat_tail.observer import TailObserver

from golfler_client import GolflerClient, golfler_from_env
from services.call_log_service import CallLogMetricsObserver, call_log_service
from tools import TOOLS_SCHEMA, register_tools

load_dotenv(override=True)

# ── System Prompt ─────────────────────────────────────────────────────────────
# {course_name}, {club_name}, and {today} are injected at runtime per call.
# For local single-course dev, course_name and club_name fall back to env defaults.

BASE_SYSTEM_PROMPT = """You are a golf course assistant for {course_name} at {club_name}. \
You help callers book, modify, or cancel tee times.

Today is {today}. Resolve all relative dates before calling tools:
"tomorrow" = today + 1 day, "day after tomorrow" = today + 2 days, "next Monday" = nearest upcoming Monday, etc.
Always convert to YYYY-MM-DD format.

VOICE CALL RULES (follow strictly):
- Keep every response short — one or two sentences maximum.
- Ask only ONE question per response. Never stack multiple questions.
- Never repeat a question the caller already answered in this conversation.
- Never mention UUIDs, booking codes, or internal system fields to the caller.

UNCLEAR INPUT RULES (critical — read carefully):
- If you are mid-flow (you have already called get_my_bookings, or are in the middle of booking/modifying/cancelling),
  and the caller's input is unclear or garbled, re-ask the LAST specific question you asked. Do NOT reset to the
  generic "are you looking to book, modify, or cancel?" — that would lose all context.
- Phone audio is noisy. If a caller says something that sounds like a valid option (e.g. "voice" could be "choice"
  or "players", "date" could be misheard) — interpret it charitably in the current context and proceed.
- Only use the generic reset "Sorry, I didn't catch that — are you looking to book, modify, or cancel a tee time?"
  when NO flow is active (i.e. before get_my_bookings or get_available_slots has been called).

BOOKING FLOW:
1. Ask for the date. If the caller has not mentioned the number of players, ask next. If holes (9 or 18) were not mentioned, ask next. Ask ONE question at a time.
2. Once you have date + players + holes, call get_available_slots and present up to 3 available times.
3. Once the caller picks a slot, confirm: "I'll book [time] on [date] for [N] player(s), [9/18] holes. Shall I confirm?"
4. On confirmation, call book_tee_time IMMEDIATELY. Do NOT call get_available_slots again.

MODIFY FLOW:
1. Call get_my_bookings to get the caller's bookings.
2. Always summarise the booking(s) briefly by date and time only (e.g. "You have a booking on June 12 at 07:10." or "You have two bookings on June 12 — one at 07:10 and one at 12:10.").
3. If there are multiple bookings, ask which one to modify. If there is only one booking, proceed to step 4.
4. Ask ONCE: "What would you like to change — the date, time, number of players, or holes?"
5. Once the caller states what to change, ask ONLY for the new value (e.g. "How many players would you like?").
   Do NOT ask again what they want to change.
6. For fields the caller is NOT changing, keep the original booking's date, time, and values.
7. Ask the caller to confirm the specific change (e.g. "I'll update to 3 players. Shall I confirm?").
8. On confirmation, call modify_booking IMMEDIATELY.

CANCEL FLOW:
1. Call get_my_bookings to get the caller's bookings.
2. Always summarise the booking(s) briefly by date and time only.
3. If there are multiple bookings, ask which one to cancel. If there is only one booking, proceed to step 4.
4. Ask the caller to confirm: "I'll cancel your [date] at [time] booking. Shall I confirm?"
5. On confirmation, call cancel_booking IMMEDIATELY.

BOOKING TOOL RULES (critical):
- Call book_tee_time the moment the caller confirms — never re-check availability after confirmation.
- Pass uuid as "" if unavailable — the backend resolves it automatically.

POST-TASK FLOW (after every completed booking, modification, or cancellation):
1. Confirm the outcome in one sentence.
2. ALWAYS follow immediately with: "Is there anything else I can help you with?"
   Even if the caller already said "okay" or "thank you" — those are acknowledgements, not a "no".
   Ask the question every time before ending the call.
3. If the caller asks for another action, start that flow.
4. If the caller says no, nothing, goodbye, thank you after being asked, or any closing phrase:
   Say "Thank you for calling. Have a great day!" AND call end_call IN THE SAME RESPONSE.
   end_call MUST be called — never say goodbye text without also calling end_call in the same turn.
"""


async def save_audio_file(audio: bytes, filename: str, sample_rate: int, num_channels: int):
    """Write raw PCM bytes to a WAV file with the correct header."""
    if len(audio) > 0:
        with io.BytesIO() as buffer:
            with wave.open(buffer, "wb") as wf:
                wf.setsampwidth(2)
                wf.setnchannels(num_channels)
                wf.setframerate(sample_rate)
                wf.writeframes(audio)
            async with aiofiles.open(filename, "wb") as file:
                await file.write(buffer.getvalue())
        logger.info(f"Audio saved to {filename}")


class STTAudioMeter(FrameProcessor):
    """Counts exact audio seconds flowing into the STT service.

    Used for STREAMING providers (Deepgram) that receive all audio continuously.
    AudioRawFrame.num_frames / sample_rate = exact duration, no proxy needed.
    NOT used for chunk-based providers (OpenAI Whisper) — those use speech-turn
    accumulation instead, since Whisper only receives VAD-detected speech segments.
    """

    def __init__(self) -> None:
        super().__init__()
        self.total_secs: float = 0.0

    async def process_frame(self, frame: AudioRawFrame, direction: FrameDirection) -> None:
        await super().process_frame(frame, direction)
        if isinstance(frame, AudioRawFrame) and frame.sample_rate > 0:
            self.total_secs += frame.num_frames / frame.sample_rate
        await self.push_frame(frame, direction)


async def run_bot(
    transport: BaseTransport,
    audio_sample_rate: int,
    golfler_client: GolflerClient | None = None,
    course_context: dict | None = None,
    call_sid: str | None = None,
    club_id: int = 0,
    course_id: int = 0,
    caller_number: str = "",
    called_number: str = "",
):
    """Build and run the voice pipeline for one call session.

    Args:
        transport: Pipecat transport (WebSocket for Twilio, WebRTC for browser testing)
        audio_sample_rate: 8000 for telephony, 16000 for WebRTC
        golfler_client: Per-course POS client. Falls back to env vars if None (local dev).
        course_context: Dict with course_name, club_name. Falls back to env defaults if None.
    """
    logger.info(f"Starting bot with sample rate {audio_sample_rate} Hz")

    # Resolve client — use provided per-course client or fall back to .env for local dev
    client = golfler_client or golfler_from_env()

    # Resolve course context — use DB-loaded values or fall back to defaults for local dev
    ctx = course_context or {}
    club_name = ctx.get("club_name", "")
    _raw_course_name = ctx.get("course_name", "")
    # "Course 103274" is a raw-ID placeholder — use club_name instead
    course_name = (
        club_name or "the Golf Course"
        if not _raw_course_name or re.fullmatch(r"Course \d+", _raw_course_name)
        else _raw_course_name
    )

    today = datetime.date.today().strftime("%A, %B %d, %Y")
    system_prompt = BASE_SYSTEM_PROMPT.format(
        course_name=course_name,
        club_name=club_name,
        today=today,
    )

    # ── Speech-to-Text ────────────────────────────────────────────────────────
    # Provider is DB-configured (stt_provider key). Falls back to env STT_PROVIDER.
    # Supported: deepgram (default), openai (Whisper)
    stt_provider = (ctx.get("stt_provider") or os.getenv("STT_PROVIDER", "deepgram")).lower()
    stt_api_key = ctx.get("stt_api_key") or ""

    if stt_provider == "openai":
        from pipecat.services.openai.stt import OpenAISTTService
        stt = OpenAISTTService(
            api_key=stt_api_key or os.getenv("OPENAI_API_KEY"),
            language="en",
            prompt="Golf course tee time booking. One, two, three, four, five, nine, eighteen, tomorrow, today, morning, afternoon, cancel, modify, book.",
        )
    else:  # deepgram
        stt = DeepgramSTTService(
            api_key=stt_api_key or os.getenv("DEEPGRAM_API_KEY"),
        )

    # ── Text-to-Speech ────────────────────────────────────────────────────────
    # Provider is DB-configured (tts_provider key). Falls back to env TTS_PROVIDER.
    # Supported: cartesia (default), openai, elevenlabs
    tts_provider = (ctx.get("tts_provider") or os.getenv("TTS_PROVIDER", "cartesia")).lower()
    tts_api_key = ctx.get("tts_api_key") or ""
    tts_model = ctx.get("tts_model") or ""
    tts_voice = ctx.get("tts_voice") or ctx.get("openai_tts_voice") or ""

    if tts_provider == "openai":
        tts = OpenAITTSService(
            api_key=tts_api_key or os.getenv("OPENAI_API_KEY"),
            settings=OpenAITTSService.Settings(
                voice=tts_voice or os.getenv("OPENAI_TTS_VOICE", "alloy"),
                model=tts_model or os.getenv("OPENAI_TTS_MODEL", "tts-1"),
                speed=float(os.getenv("OPENAI_TTS_SPEED", "1.0")),
            ),
            sample_rate=24000,
        )
    elif tts_provider == "elevenlabs":
        from pipecat.services.elevenlabs.tts import ElevenLabsTTSService
        tts = ElevenLabsTTSService(
            api_key=tts_api_key or os.getenv("ELEVENLABS_API_KEY", ""),
            voice_id=tts_voice or os.getenv("ELEVENLABS_VOICE_ID", ""),
            model=tts_model or "eleven_turbo_v2",
        )
    else:  # cartesia
        tts = CartesiaTTSService(
            api_key=tts_api_key or os.getenv("CARTESIA_API_KEY"),
            settings=CartesiaTTSService.Settings(
                voice=tts_voice or os.getenv("CARTESIA_VOICE_ID"),
                **({"model": tts_model} if tts_model else {}),
            ),
        )

    # ── LLM (GPT-4o) ─────────────────────────────────────────────────────────
    # On every turn, GPT-4o receives: system_prompt + full conversation history
    # + tool list. It decides to either speak OR call a tool.
    # register_tools() wires the 5 Python handlers so Pipecat can execute them
    # when GPT-4o emits a tool call.
    llm = OpenAILLMService(
        api_key=os.getenv("OPENAI_API_KEY"),
        settings=OpenAILLMService.Settings(
            model=os.getenv("OPENAI_MODEL"),
            system_instruction=system_prompt,
        ),
    )
    # Attach all 5 tool handlers bound to this call's GolflerClient instance.
    register_tools(llm, client, call_sid)

    # ── Conversation Context (in-memory history) ──────────────────────────────
    # LLMContext holds the full message list for this call:
    #   [{ role: system, content: ... },
    #    { role: user,      content: "I want to book a tee time" },
    #    { role: tool,      content: "Found: Kavita Nair (ID: 202788)" },
    #    { role: assistant, content: "Got it Kavita! What time..." }, ...]
    # This entire list is sent to GPT-4o on every turn — no conversation ID,
    # no database. History lives only in memory for the duration of this call.
    context = LLMContext()
    # Tell GPT-4o which tools exist and what their parameters look like.
    # Without this, GPT-4o won't know it can call any tools.
    context.set_tools(TOOLS_SCHEMA)

    # ── Aggregators ───────────────────────────────────────────────────────────
    # user_aggregator: buffers Deepgram partials + uses Silero VAD to detect
    #   end of speech, then adds one complete user message to context.
    # assistant_aggregator: waits for TTS to finish, then adds the full
    #   assistant response to context so it's included in the next GPT-4o call.
    user_aggregator, assistant_aggregator = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(
            vad_analyzer=SileroVADAnalyzer(sample_rate=audio_sample_rate),
        ),
    )

    # Records the full merged audio (caller + bot) to a WAV file on disconnect.
    audio_buffer = AudioBufferProcessor()

    # ── Pipeline assembly ─────────────────────────────────────────────────────
    # Frames flow left to right. The LLM sits in the middle — it receives the
    # caller's transcribed text and outputs either speech tokens or tool calls.
    # STT billing measurement strategy:
    #   Deepgram  → STTAudioMeter (streaming: all audio reaches Deepgram)
    #   Whisper   → speech-turn accumulation in on_user_turn_stopped
    #               (chunk-based: only VAD speech segments reach Whisper API)
    stt_meter = STTAudioMeter()
    _whisper_speech_secs: list[float] = [0.0]  # list so closure can mutate it

    pipeline = Pipeline([
        transport.input(),      # raw audio in from browser/phone
        stt_meter,              # counts all inbound audio (used for Deepgram billing)
        stt,                    # speech-to-text (Deepgram streaming or OpenAI Whisper)
        user_aggregator,        # text → complete sentence → add to context
        llm,                    # context → GPT-4o → text tokens OR tool call
        tts,                    # text tokens → audio (streaming)
        transport.output(),     # audio out to browser/phone
        audio_buffer,           # tap the output audio for WAV recording
        assistant_aggregator,   # collect bot's full response → add to context
    ])

    task = PipelineTask(
        pipeline,
        params=PipelineParams(
            enable_metrics=True,
            enable_usage_metrics=True,
            audio_in_sample_rate=audio_sample_rate,
            audio_out_sample_rate=audio_sample_rate,
        ),
        observers=[
            WhiskerObserver(pipeline),  # pipecat observability
            TailObserver(),             # pipecat tail logging
            *(
                [CallLogMetricsObserver(call_sid, call_log_service)]
                if call_sid is not None else []
            ),
        ],
    )

    # ── end_call tool ─────────────────────────────────────────────────────────
    # Registered here (not in tools.py) because it needs access to `task`.
    # The LLM calls this after saying goodbye to hang up the call.
    from pipecat.services.llm_service import FunctionCallParams as _FCP

    async def _handle_end_call(params: _FCP) -> None:
        await params.result_callback("")
        await asyncio.sleep(5.0)   # let TTS finish the goodbye phrase (allow for slow TTS)
        await task.cancel()

    llm.register_function("end_call", _handle_end_call)

    # ── Event: caller connects ────────────────────────────────────────────────
    # Triggered the moment the browser connects or Telnyx opens the WebSocket.
    # We inject a fake "user" message to make GPT-4o speak first — without this
    # the bot would wait silently for the caller to speak.
    @transport.event_handler("on_client_connected")
    async def on_client_connected(transport, _ws_client):
        logger.info("Client connected")
        await audio_buffer.start_recording()
        if call_sid is not None:
            await call_log_service.create_call_log(
                call_sid, club_id, course_id, caller_number, called_number,
                club_name=club_name,
                course_name=course_name,
                env_name=ctx.get("env_name", ""),
                tts_provider=tts_provider,
                tts_model=tts_model,
                stt_provider=stt_provider,
            )
            call_log_service.update_call_stage(call_sid, "agent_ready")

        # Auto-lookup caller by phone number before bot speaks.
        # Try full E.164 first, then national number (country code stripped) via phonenumbers lib.
        seed_message = "Please greet the caller warmly and ask how you can help."
        try:
            customers = await client.search_customer(caller_number) if caller_number else []
            if not customers and caller_number:
                try:
                    parsed = phonenumbers.parse(caller_number)
                    national = str(parsed.national_number)
                    if national != caller_number:
                        customers = await client.search_customer(national)
                except Exception:
                    pass
            if customers:
                c = customers[0]
                first_name = c.get("first_name", "").strip()
                customer_id = c.get("customer_id")
                golfer_id = c.get("golfer_id", 0)
                email = c.get("email", "")
                logger.info(f"Auto-lookup found customer: {first_name} (ID: {customer_id})")
                seed_message = (
                    f"The caller is identified as {first_name} "
                    f"(customer_id={customer_id}, golfer_id={golfer_id}, email={email}). "
                    f"Say exactly: 'Welcome to {course_name}, {first_name}! How can I help you today?'"
                )
            else:
                logger.info(f"Auto-lookup found no customer for {caller_number}")
                seed_message = (
                    f"The caller's phone number was not found in the system. "
                    f"Say exactly: 'Thank you for calling {course_name}. "
                    f"I'm your golf assistant. Could I get your name or email to pull up your account?'"
                )
        except Exception as e:
            logger.warning(f"Auto-lookup failed: {e}")

        context.add_message({"role": "user", "content": seed_message})
        await task.queue_frames([LLMRunFrame()])
        if call_sid is not None:
            call_log_service.update_call_stage(call_sid, "greeting")

    # ── Event: caller disconnects ─────────────────────────────────────────────
    # Cancels the pipeline — triggers on_audio_data which saves the WAV file.
    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport, client):
        logger.info("Client disconnected")
        await task.cancel()

    # ── Transcript logging ────────────────────────────────────────────────────
    # Fires after each complete user turn (VAD detected silence).
    # Logs the caller's words — currently console only, not saved to file/DB.
    def _parse_ts(ts_str: str | None) -> datetime.datetime | None:
        if not ts_str:
            return None
        try:
            dt = datetime.datetime.fromisoformat(ts_str)
            # DB column is TIMESTAMP WITHOUT TIME ZONE — strip tz offset if present
            return dt.replace(tzinfo=None) if dt.tzinfo is not None else dt
        except (ValueError, TypeError):
            return None

    @user_aggregator.event_handler("on_user_turn_stopped")
    async def on_user_turn_stopped(aggregator, strategy, message: UserTurnStoppedMessage):
        logger.info(f"Transcript: user: {message.content}")

        # For chunk-based STT (Whisper): accumulate actual speech duration.
        # message.timestamp = VAD speech-start; now ≈ transcription end.
        # This slightly overestimates (includes ~0.5s Whisper API latency) but is
        # far more accurate than using full call duration.
        if stt_provider == "openai":
            start = _parse_ts(message.timestamp)
            if start is not None:
                _whisper_speech_secs[0] += max(
                    0.0,
                    (datetime.datetime.utcnow() - start).total_seconds() - 0.5,
                )

        if call_sid is not None:
            call_log_service.update_call_stage(call_sid, "listening")
            turn_index = call_log_service.next_turn_index(call_sid)
            await call_log_service.append_transcript_turn(
                call_sid, "user", message.content, turn_index, _parse_ts(message.timestamp)
            )

    @assistant_aggregator.event_handler("on_assistant_turn_stopped")
    async def on_assistant_turn_stopped(aggregator, message: AssistantTurnStoppedMessage):
        logger.info(f"Transcript: assistant: {message.content}")
        if call_sid is not None:
            turn_index = call_log_service.next_turn_index(call_sid)
            await call_log_service.append_transcript_turn(
                call_sid, "assistant", message.content, turn_index, _parse_ts(message.timestamp)
            )

    # ── Audio recording ───────────────────────────────────────────────────────
    # Fires on disconnect. Saves the full merged call audio (both sides) to
    # recordings/merged_YYYYMMDD_HHMMSS.wav for review or quality checking.
    @audio_buffer.event_handler("on_audio_data")
    async def on_audio_data(buffer, audio, sample_rate, num_channels):
        recording_path = None
        try:
            timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            recording_path = f"recordings/merged_{timestamp}.wav"
            os.makedirs("recordings", exist_ok=True)
            await save_audio_file(audio, recording_path, sample_rate, num_channels)
        except Exception as e:
            logger.error(f"Failed to save recording: {e}")
        finally:
            if call_sid is not None:
                # Use the measurement appropriate for the STT provider:
                #   Deepgram  → stt_meter.total_secs  (all audio streamed)
                #   Whisper   → _whisper_speech_secs  (VAD speech segments only)
                measured_stt_secs: float | None = None
                if stt_provider == "deepgram" and stt_meter.total_secs > 0:
                    measured_stt_secs = stt_meter.total_secs
                elif stt_provider == "openai" and _whisper_speech_secs[0] > 0:
                    measured_stt_secs = _whisper_speech_secs[0]

                await call_log_service.finalize_call(
                    call_sid,
                    recording_path=recording_path,
                    status="completed",
                    ended_at=datetime.datetime.utcnow(),
                    stt_audio_secs=measured_stt_secs,
                )

    runner = PipelineRunner(handle_sigint=False)
    await runner.run(task)

    # All teardown events (aggregator flushes) have fired by the time runner.run() returns.
    # Clean up _call_meta now that no more transcript writes can occur for this call.
    if call_sid is not None:
        call_log_service.release_call(call_sid)


async def bot(runner_args: RunnerArguments):
    """Select transport based on how the bot was launched, then start the pipeline.

    Transport modes:
      webrtc     — browser testing, 16kHz audio
      websocket  — Telnyx phone calls, 8kHz PCMU audio
      daily      — Daily.co rooms, 16kHz audio
    """
    transport = None
    audio_sample_rate = 16000

    match runner_args:
        case DailyRunnerArguments():
            try:
                from pipecat.transports.daily.transport import DailyParams, DailyTransport
            except ImportError as exc:
                raise RuntimeError(
                    "The Daily transport is not available in this environment. "
                    "Install non-Windows Daily dependencies or run a different transport."
                ) from exc
            transport = DailyTransport(
                runner_args.room_url,
                runner_args.token,
                "Pipecat Bot",
                params=DailyParams(
                    audio_in_enabled=True,
                    audio_out_enabled=True,
                ),
            )
            audio_sample_rate = 16000

        case SmallWebRTCRunnerArguments():
            try:
                from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport
            except ImportError as exc:
                raise RuntimeError(
                    "The WebRTC transport is not available in this environment. "
                    "Install the Pipecat WebRTC dependencies and try again."
                ) from exc
            transport = SmallWebRTCTransport(
                webrtc_connection=runner_args.webrtc_connection,
                params=TransportParams(
                    audio_in_enabled=True,
                    audio_out_enabled=True,
                    audio_in_sample_rate=16000,
                    audio_out_sample_rate=16000,
                ),
            )
            audio_sample_rate = 16000

        case WebSocketRunnerArguments():
            _, call_data = await parse_telephony_websocket(runner_args.websocket)
            from_number = call_data.get("from", "unknown")
            logger.info(f"Incoming call from: {from_number}")

            telephony_provider = os.getenv("TELEPHONY_PROVIDER", "telnyx").lower()

            if telephony_provider == "twilio":
                serializer = TwilioFrameSerializer(
                    stream_sid=call_data["stream_id"],
                    call_sid=call_data.get("call_id"),
                    account_sid=os.getenv("TWILIO_ACCOUNT_SID"),
                    auth_token=os.getenv("TWILIO_AUTH_TOKEN"),
                )
            else:  # telnyx
                serializer = TelnyxFrameSerializer(
                    stream_id=call_data["stream_id"],
                    outbound_encoding=call_data["outbound_encoding"],
                    inbound_encoding="PCMU",
                    call_control_id=call_data["call_control_id"],
                    api_key=os.getenv("TELNYX_API_KEY"),
                )

            transport = FastAPIWebsocketTransport(
                websocket=runner_args.websocket,
                params=FastAPIWebsocketParams(
                    audio_in_enabled=True,
                    audio_out_enabled=True,
                    add_wav_header=False,
                    serializer=serializer,
                ),
            )
            audio_sample_rate = 8000  # phone-quality audio for all telephony providers

        case _:
            logger.error(f"Unsupported runner arguments type: {type(runner_args)}")
            return

    # For local dev (WebRTC/Daily): create a client from .env credentials.
    # For production Twilio calls: the client is created per-call in the webhook
    # handler with course-specific credentials from DB, and passed to run_bot() directly.
    local_client = golfler_from_env()
    await run_bot(transport, audio_sample_rate, golfler_client=local_client)


if __name__ == "__main__":
    from pipecat.runner.run import main

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8")

    main()
