import asyncio
import json
import logging
from datetime import datetime

from sqlalchemy import update

from config import settings
from database import get_session_factory
from models import CallLog, CallTranscriptTurn
import math

from pipecat.frames.frames import MetricsFrame
from pipecat.metrics.metrics import LLMUsageMetricsData, TTSUsageMetricsData
from pipecat.observers.base_observer import BaseObserver, FramePushed

logger = logging.getLogger(__name__)


class CallLogService:
    def __init__(self) -> None:
        # Token accumulators — popped by finalize_call
        self._accumulators: dict[str, dict] = {}
        # Per-call metadata (call_log_id + turn_count) — survives finalize_call
        # so transcript events that fire during teardown can still write turns.
        # Cleaned up by release_call() after runner.run() completes.
        self._call_meta: dict[str, dict] = {}
        # SSE subscribers — one asyncio.Queue per connected dashboard client
        self._subscribers: set[asyncio.Queue] = set()

    # ------------------------------------------------------------------
    # SSE pub/sub
    # ------------------------------------------------------------------

    def subscribe(self, queue: asyncio.Queue) -> None:
        self._subscribers.add(queue)

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        self._subscribers.discard(queue)

    def _snapshot(self) -> dict:
        now = datetime.utcnow()
        calls = []
        for call_sid, meta in self._call_meta.items():
            started = meta.get("started_at")
            duration = int((now - started).total_seconds()) if started else 0
            last_tool_at = meta.get("last_tool_at")
            calls.append({
                "call_sid": call_sid,
                "caller_number": meta.get("caller_number", ""),
                "called_number": meta.get("called_number", ""),
                "club_id": meta.get("club_id", 0),
                "course_id": meta.get("course_id", 0),
                "club_name": meta.get("club_name", ""),
                "course_name": meta.get("course_name", ""),
                "env_name": meta.get("env_name", ""),
                "started_at": started.isoformat() if started else None,
                "duration_secs": max(0, duration),
                "turn_count": meta.get("turn_count", 0),
                "call_stage": meta.get("call_stage", "initiated"),
                "last_tool": meta.get("last_tool", ""),
                "last_tool_secs_ago": (
                    int((now - last_tool_at).total_seconds()) if last_tool_at else None
                ),
            })
        calls.sort(key=lambda c: c["started_at"] or "", reverse=True)
        return {"calls": calls, "count": len(calls)}

    def _snapshot_json(self) -> str:
        return json.dumps(self._snapshot())

    async def _broadcast(self) -> None:
        if not self._subscribers:
            return
        payload = self._snapshot_json()
        for q in list(self._subscribers):
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                pass  # slow consumer — skip this tick

    def _schedule_broadcast(self) -> None:
        if not self._subscribers:
            return
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(self._broadcast())
        except RuntimeError:
            pass  # no event loop — called from outside async context

    # ------------------------------------------------------------------
    # Write: call start
    # ------------------------------------------------------------------

    async def create_call_log(
        self,
        call_sid: str,
        club_id: int = 0,
        course_id: int = 0,
        caller_number: str = "",
        called_number: str = "",
        club_name: str = "",
        course_name: str = "",
        env_name: str = "",
        tts_provider: str = "",
        tts_model: str = "",
        stt_provider: str = "",
    ) -> None:
        self._accumulators[call_sid] = {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "tts_characters": 0,
            "tts_provider": tts_provider,
            "tts_model": tts_model,
            "stt_provider": stt_provider,
        }
        self._call_meta[call_sid] = {
            "call_log_id": None,
            "turn_count": 0,
            "started_at": datetime.utcnow(),
            "caller_number": caller_number,
            "called_number": called_number,
            "club_id": club_id,
            "course_id": course_id,
            "club_name": club_name,
            "course_name": course_name,
            "env_name": env_name,
            "call_stage": "initiated",
            "last_tool": "",
            "last_tool_at": None,
        }
        # Broadcast immediately after state is set — before DB write — so SSE
        # and the /admin/live polling endpoint see the call at the same time.
        await self._broadcast()
        try:
            async with get_session_factory()() as session:
                async with session.begin():
                    row = CallLog(
                        call_sid=call_sid,
                        club_id=club_id,
                        course_id=course_id,
                        caller_number=caller_number,
                        called_number=called_number,
                        started_at=datetime.utcnow(),
                        call_status="initiated",
                    )
                    session.add(row)
                    await session.flush()
                    self._call_meta[call_sid]["call_log_id"] = row.id
        except Exception as e:
            logger.error("[create_call_log] call_sid=%s: %s", call_sid, e)

    # ------------------------------------------------------------------
    # Accumulate: synchronous, zero DB latency (called from Pipecat observer)
    # ------------------------------------------------------------------

    def update_call_stage(self, call_sid: str, stage: str) -> None:
        meta = self._call_meta.get(call_sid)
        if meta:
            meta["call_stage"] = stage
            self._schedule_broadcast()

    def update_last_tool(self, call_sid: str, tool_name: str) -> None:
        meta = self._call_meta.get(call_sid)
        if meta:
            meta["last_tool"] = tool_name
            meta["last_tool_at"] = datetime.utcnow()
            self._schedule_broadcast()

    def accumulate_tokens(
        self, call_sid: str, prompt_delta: int, completion_delta: int
    ) -> None:
        if call_sid not in self._accumulators:
            self._accumulators[call_sid] = {"prompt_tokens": 0, "completion_tokens": 0, "tts_characters": 0}
        self._accumulators[call_sid]["prompt_tokens"] += prompt_delta
        self._accumulators[call_sid]["completion_tokens"] += completion_delta

    def accumulate_tts_chars(self, call_sid: str, char_delta: int) -> None:
        if call_sid not in self._accumulators:
            self._accumulators[call_sid] = {"prompt_tokens": 0, "completion_tokens": 0, "tts_characters": 0}
        self._accumulators[call_sid]["tts_characters"] += char_delta

    # ------------------------------------------------------------------
    # Turn index: atomic get-and-increment, survives finalize_call
    # ------------------------------------------------------------------

    def next_turn_index(self, call_sid: str) -> int:
        meta = self._call_meta.get(call_sid)
        if meta is None:
            return 0
        idx = meta["turn_count"]
        meta["turn_count"] = idx + 1
        return idx

    # ------------------------------------------------------------------
    # Write: transcript turn
    # ------------------------------------------------------------------

    async def append_transcript_turn(
        self,
        call_sid: str,
        role: str,
        content: str,
        turn_index: int,
        timestamp: datetime | None,
    ) -> None:
        call_log_id = (self._call_meta.get(call_sid) or {}).get("call_log_id")
        if call_log_id is None:
            logger.warning(
                "[append_transcript_turn] no call_log_id for call_sid=%s — skipping", call_sid
            )
            return
        try:
            async with get_session_factory()() as session:
                async with session.begin():
                    session.add(
                        CallTranscriptTurn(
                            call_log_id=call_log_id,
                            call_sid=call_sid,
                            role=role,
                            content=content,
                            turn_index=turn_index,
                            timestamp=timestamp,
                        )
                    )
        except Exception as e:
            logger.error("[append_transcript_turn] call_sid=%s: %s", call_sid, e)

    # ------------------------------------------------------------------
    # Cleanup: called after runner.run() completes (all events have fired)
    # ------------------------------------------------------------------

    def release_call(self, call_sid: str) -> None:
        self._call_meta.pop(call_sid, None)
        self._schedule_broadcast()

    # ------------------------------------------------------------------
    # Write: call end (idempotent — called twice per call)
    # ------------------------------------------------------------------

    async def finalize_call(
        self,
        call_sid: str,
        *,
        status: str | None = None,
        duration_secs: int | None = None,
        ended_at: datetime | None = None,
        recording_path: str | None = None,
        caller_number: str | None = None,
        called_number: str | None = None,
        stt_audio_secs: float | None = None,
    ) -> None:
        totals = self._accumulators.pop(call_sid, {})
        prompt = totals.get("prompt_tokens", 0)
        completion = totals.get("completion_tokens", 0)
        tts_chars = totals.get("tts_characters", 0)
        # Read directly from accumulator — do NOT fall back to env vars here.
        # finalize_call is called twice; the second call gets an empty dict and the
        # env fallback would overwrite the correct provider written by the first call.
        tts_provider = totals.get("tts_provider", "")
        tts_model    = totals.get("tts_model", "")
        stt_provider = totals.get("stt_provider", "")

        update_values: dict = {}

        # Auto-compute duration from stored started_at when ended_at is provided
        if ended_at is not None and duration_secs is None:
            meta = self._call_meta.get(call_sid, {})
            started = meta.get("started_at")
            if started:
                duration_secs = max(0, int((ended_at - started).total_seconds()))

        # LLM tokens — only flush when we have real data (guards against second call zeroing them)
        llm_cost = 0.0
        if prompt + completion > 0:
            llm_cost = self.calculate_llm_cost(prompt, completion)
            update_values["prompt_tokens"] = prompt
            update_values["completion_tokens"] = completion
            update_values["total_tokens"] = prompt + completion
            update_values["estimated_cost_usd"] = llm_cost

        # Always record which providers were used for this call
        if tts_provider:
            update_values["tts_provider"] = tts_provider
        if tts_model:
            update_values["tts_model"] = tts_model
        if stt_provider:
            update_values["stt_provider"] = stt_provider

        # TTS characters
        tts_cost = 0.0
        if tts_chars > 0:
            tts_cost = self.calculate_tts_cost(tts_chars, tts_provider, tts_model)
            update_values["tts_characters"] = tts_chars
            update_values["tts_cost_usd"] = tts_cost

        # STT — billed per second.
        # Prefer stt_audio_secs measured by STTAudioMeter (exact frame count).
        # Fall back to call duration as proxy only when meter value is unavailable
        # (e.g. webrtc local dev, or calls logged before the meter was added).
        stt_cost = 0.0
        resolved_stt_secs = stt_audio_secs if stt_audio_secs is not None and stt_audio_secs > 0 \
            else (float(duration_secs) if duration_secs is not None else 0.0)
        if resolved_stt_secs > 0:
            stt_cost = self.calculate_stt_cost(resolved_stt_secs, stt_provider)
            update_values["stt_audio_secs"] = resolved_stt_secs
            update_values["stt_cost_usd"] = stt_cost

        # Twilio — billed per minute, ceiling
        twilio_cost = 0.0
        if duration_secs is not None and duration_secs > 0:
            twilio_cost = self.calculate_twilio_cost(duration_secs)
            update_values["twilio_cost_usd"] = twilio_cost

        # Total across all services.
        # finalize_call is called twice per call: once with LLM/TTS metrics, once with
        # duration/recording. The second call pops an empty accumulator so llm_cost and
        # tts_cost are 0 — only write total_cost_usd when we have the full picture so
        # the second call doesn't overwrite the correct total with a partial one.
        total_cost = round(llm_cost + tts_cost + stt_cost + twilio_cost, 6)
        if llm_cost > 0 or tts_cost > 0:
            update_values["total_cost_usd"] = total_cost

        if status is not None:
            update_values["call_status"] = status
        if duration_secs is not None:
            update_values["duration_secs"] = duration_secs
        if ended_at is not None:
            update_values["ended_at"] = ended_at
        if recording_path is not None:
            update_values["recording_path"] = recording_path
        if caller_number is not None:
            update_values["caller_number"] = caller_number
        if called_number is not None:
            update_values["called_number"] = called_number

        if not update_values:
            return

        try:
            async with get_session_factory()() as session:
                async with session.begin():
                    result = await session.execute(
                        update(CallLog)
                        .where(CallLog.call_sid == call_sid)
                        .values(**update_values)
                    )
                    if result.rowcount == 0:
                        logger.warning(
                            "[finalize_call] no row found for call_sid=%s", call_sid
                        )
        except Exception as e:
            logger.error("[finalize_call] call_sid=%s: %s", call_sid, e)

    # ------------------------------------------------------------------
    # Pure cost functions — subject to property-based testing
    # ------------------------------------------------------------------

    def calculate_llm_cost(self, prompt_tokens: int, completion_tokens: int) -> float:
        return round(
            (prompt_tokens * settings.GPT4O_PROMPT_PRICE_PER_1K / 1000.0)
            + (completion_tokens * settings.GPT4O_COMPLETION_PRICE_PER_1K / 1000.0),
            6,
        )

    # Keep old name as alias so existing tests/callers don't break
    def calculate_cost(self, prompt_tokens: int, completion_tokens: int) -> float:
        return self.calculate_llm_cost(prompt_tokens, completion_tokens)

    def calculate_tts_cost(self, characters: int, provider: str = "", model: str = "") -> float:
        provider = (provider or settings.TTS_PROVIDER).lower()
        if provider == "openai":
            rate = (
                settings.OPENAI_TTS_HD_PRICE_PER_1K_CHARS
                if model == "tts-1-hd"
                else settings.OPENAI_TTS_1_PRICE_PER_1K_CHARS
            )
        elif provider == "elevenlabs":
            rate = settings.ELEVENLABS_PRICE_PER_1K_CHARS
        else:  # cartesia (default)
            rate = settings.CARTESIA_PRICE_PER_1K_CHARS
        return round(characters * rate / 1000.0, 6)

    def calculate_stt_cost(self, audio_secs: float, provider: str = "") -> float:
        provider = (provider or "deepgram").lower()
        if provider == "openai":
            return round(audio_secs * settings.OPENAI_WHISPER_PRICE_PER_SEC, 6)
        else:  # deepgram (default)
            return round(audio_secs * settings.DEEPGRAM_PRICE_PER_SEC, 6)

    def calculate_twilio_cost(self, duration_secs: int) -> float:
        minutes = math.ceil(duration_secs / 60)
        return round(minutes * settings.TWILIO_INBOUND_PRICE_PER_MIN, 6)


class CallLogMetricsObserver(BaseObserver):
    def __init__(self, call_sid: str, service: "CallLogService") -> None:
        super().__init__()
        self._call_sid = call_sid
        self._service = service

    async def on_push_frame(self, data: FramePushed) -> None:
        try:
            if not isinstance(data.frame, MetricsFrame):
                return
            for item in data.frame.data:
                if isinstance(item, LLMUsageMetricsData):
                    self._service.accumulate_tokens(
                        self._call_sid,
                        item.value.prompt_tokens,
                        item.value.completion_tokens,
                    )
                elif isinstance(item, TTSUsageMetricsData):
                    self._service.accumulate_tts_chars(self._call_sid, item.value)
        except Exception as e:
            logger.error("[CallLogMetricsObserver] call_sid=%s: %s", self._call_sid, e)


call_log_service = CallLogService()
