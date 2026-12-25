"""Direct Grok Voice realtime WebSocket client."""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Protocol

from grok_spot.protocol import (
    AUDIO_DELTA_EVENTS,
    TRANSCRIPT_DELTA_EVENTS,
    USER_TRANSCRIPT_EVENTS,
    build_session_update,
    decode_audio_delta,
    encode_audio_append,
    extract_function_call,
    function_call_output,
    is_goodbye,
    parse_server_message,
    response_create,
)
from grok_spot.tools import ToolRegistry

logger = logging.getLogger("grok_spot.realtime")

EventCallback = Callable[[dict[str, Any]], Awaitable[None] | None]


class WebSocketLike(Protocol):
    async def send(self, data: str | bytes) -> None: ...
    async def recv(self) -> str | bytes: ...
    async def close(self) -> None: ...


@dataclass
class SessionState:
    speaking: bool = False
    listening: bool = False
    thinking: bool = False
    user_transcript: str = ""
    assistant_transcript: str = ""
    pending_tool_outputs: int = 0
    awaiting_tool_followup: bool = False
    closed: bool = False
    last_error: str | None = None
    events: list[str] = field(default_factory=list)


class RealtimeClient:
    def __init__(
        self,
        *,
        url: str,
        api_key: str,
        instructions: str,
        voice: str,
        tools: ToolRegistry,
        sample_rate: int = 24000,
        reasoning_effort: str | None = "none",
        goodbye_phrases: list[str] | None = None,
        on_audio: Callable[[bytes], None] | None = None,
        on_interrupt: Callable[[], None] | None = None,
        on_state: Callable[[SessionState], None] | None = None,
        connect: Callable[..., Awaitable[WebSocketLike]] | None = None,
    ):
        self.url = url
        self.api_key = api_key
        self.instructions = instructions
        self.voice = voice
        self.tools = tools
        self.sample_rate = sample_rate
        self.reasoning_effort = reasoning_effort
        self.goodbye_phrases = goodbye_phrases or ["goodbye", "stop"]
        self.on_audio = on_audio
        self.on_interrupt = on_interrupt
        self.on_state = on_state
        self._connect = connect
        self.ws: WebSocketLike | None = None
        self.state = SessionState()
        self._recv_task: asyncio.Task[None] | None = None
        self._closed = asyncio.Event()
        self.goodbye_requested = False

    def session_payload(self) -> dict[str, Any]:
        return build_session_update(
            instructions=self.instructions,
            voice=self.voice,
            tools=self.tools.session_tools(),
            sample_rate=self.sample_rate,
            reasoning_effort=self.reasoning_effort,
        )

    def _notify(self) -> None:
        if self.on_state:
            self.on_state(self.state)

    async def send_json(self, payload: dict[str, Any]) -> None:
        if self.ws is None:
            raise RuntimeError("websocket is not connected")
        await self.ws.send(json.dumps(payload))

    async def send_audio(self, pcm16: bytes) -> None:
        if not pcm16 or self.ws is None:
            return
        await self.send_json(encode_audio_append(pcm16))

    async def connect(self) -> None:
        if self._connect is not None:
            self.ws = await self._connect(
                self.url,
                additional_headers={"Authorization": f"Bearer {self.api_key}"},
            )
        else:
            import websockets

            self.ws = await websockets.connect(
                self.url,
                additional_headers={"Authorization": f"Bearer {self.api_key}"},
                max_size=8 * 1024 * 1024,
            )
        await self.send_json(self.session_payload())
        self._closed.clear()
        self._recv_task = asyncio.create_task(self._recv_loop(), name="grok-spot-realtime-recv")

    async def close(self) -> None:
        self.state.closed = True
        self._closed.set()
        if self._recv_task:
            self._recv_task.cancel()
            try:
                await self._recv_task
            except (asyncio.CancelledError, Exception):
                pass
            self._recv_task = None
        if self.ws is not None:
            try:
                await self.ws.close()
            except Exception:
                pass
            self.ws = None
        self._notify()

    async def wait_closed(self) -> None:
        await self._closed.wait()

    async def _recv_loop(self) -> None:
        assert self.ws is not None
        try:
            while not self.state.closed:
                raw = await self.ws.recv()
                await self.handle_raw(raw)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            logger.warning("realtime receive loop ended: %s", exc)
            self.state.last_error = str(exc)
        finally:
            self.state.closed = True
            self._closed.set()
            self._notify()

    async def handle_raw(self, raw: str | bytes | dict[str, Any]) -> dict[str, Any]:
        event = parse_server_message(raw)
        await self.handle_event(event)
        return event

    async def handle_event(self, event: dict[str, Any]) -> None:
        event_type = str(event.get("type") or "")
        self.state.events.append(event_type)

        if event_type == "error":
            self.state.last_error = json.dumps(event.get("error") or event)
            logger.error("realtime error: %s", self.state.last_error)
            self._notify()
            return

        if event_type in AUDIO_DELTA_EVENTS or event_type == "binary.audio":
            audio = event.get("audio") if event_type == "binary.audio" else decode_audio_delta(event)
            self.state.speaking = True
            self.state.thinking = False
            if audio and self.on_audio:
                self.on_audio(audio if isinstance(audio, bytes) else bytes(audio))
            self._notify()
            return

        if event_type in TRANSCRIPT_DELTA_EVENTS:
            delta = str(event.get("delta") or "")
            self.state.assistant_transcript += delta
            self._notify()
            return

        if event_type in {"response.output_audio_transcript.done", "response.audio_transcript.done"}:
            transcript = event.get("transcript")
            if transcript:
                self.state.assistant_transcript = str(transcript)
            self._notify()
            return

        if event_type in USER_TRANSCRIPT_EVENTS:
            transcript = str(event.get("transcript") or "")
            if transcript:
                self.state.user_transcript = transcript
            if event_type.endswith("completed") and is_goodbye(transcript, self.goodbye_phrases):
                self.goodbye_requested = True
            self._notify()
            return

        if event_type == "input_audio_buffer.speech_started":
            self.state.listening = True
            self.state.thinking = False
            if self.state.speaking:
                # Server VAD already barges in; the client only has to drop local playback.
                self.state.speaking = False
                if self.on_interrupt:
                    self.on_interrupt()
            self._notify()
            return

        if event_type == "input_audio_buffer.speech_stopped":
            self.state.listening = False
            self.state.thinking = True
            self._notify()
            return

        if event_type == "response.created":
            self.state.thinking = True
            self.state.assistant_transcript = ""
            self._notify()
            return

        if event_type == "response.function_call_arguments.done":
            await self._handle_function_call(event)
            return

        if event_type in {"response.output_audio.done", "response.audio.done"}:
            self.state.speaking = False
            self._notify()
            return

        if event_type == "response.done":
            self.state.speaking = False
            self.state.thinking = False
            if self.state.awaiting_tool_followup:
                self.state.awaiting_tool_followup = False
                self.state.pending_tool_outputs = 0
                await self.send_json(response_create())
            self._notify()
            return

        self._notify()

    async def _handle_function_call(self, event: dict[str, Any]) -> None:
        call = extract_function_call(event)
        if not call or not call.get("call_id") or not call.get("name"):
            return
        self.state.thinking = True
        self.state.pending_tool_outputs += 1
        result = self.tools.execute_json(str(call["name"]), call.get("arguments") or {})
        await self.send_json(function_call_output(str(call["call_id"]), result))
        self.state.awaiting_tool_followup = True
        self._notify()

    async def dispatch_tool_call_loop(self, events: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Test helper: feed a sequence of server events through the tool loop."""
        for event in events:
            await self.handle_event(event)
        return list(self.state.events)
