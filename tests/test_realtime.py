import base64
import json

import pytest

from grok_spot.protocol import (
    build_session_update,
    decode_audio_delta,
    encode_audio_append,
    is_goodbye,
    parse_server_message,
)
from grok_spot.realtime import RealtimeClient
from grok_spot.tools import ToolRegistry


class FakeWebSocket:
    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.closed = False

    async def send(self, data: str | bytes) -> None:
        if isinstance(data, bytes):
            self.sent.append({"type": "binary", "audio": data})
        else:
            self.sent.append(json.loads(data))

    async def recv(self) -> str:
        raise RuntimeError("recv is unused in unit tests")

    async def close(self) -> None:
        self.closed = True


def test_parse_server_messages_and_audio_roundtrip() -> None:
    event = parse_server_message('{"type":"session.created","session":{"id":"abc"}}')
    assert event["type"] == "session.created"
    pcm = b"\x01\x00\x02\x00"
    append = encode_audio_append(pcm)
    assert append["type"] == "input_audio_buffer.append"
    decoded = decode_audio_delta({"delta": append["audio"]})
    assert decoded == pcm
    binary = parse_server_message(b"\x00\x01")
    assert binary["type"] == "binary.audio"


def test_session_config_payload_shape(tools: ToolRegistry) -> None:
    client = RealtimeClient(
        url="wss://api.grok.com/v1/realtime?model=grok-voice-latest",
        api_key="test",
        instructions="You are grok-spot.",
        voice="ara",
        tools=tools,
        sample_rate=24000,
        reasoning_effort="none",
    )
    payload = client.session_payload()
    assert payload["type"] == "session.update"
    session = payload["session"]
    assert session["voice"] == "ara"
    assert session["turn_detection"]["type"] == "server_vad"
    assert session["audio"]["input"]["format"] == {"type": "audio/pcm", "rate": 24000}
    assert session["audio"]["output"]["format"]["rate"] == 24000
    tool_types = {item["type"] for item in session["tools"]}
    assert "web_search" in tool_types
    names = {item.get("name") for item in session["tools"] if item["type"] == "function"}
    assert "remember_fact" in names
    assert "set_timer" in names
    built = build_session_update(
        instructions="hi",
        voice="leo",
        tools=[{"type": "x_search"}],
        sample_rate=24000,
    )
    assert built["session"]["tools"][0]["type"] == "x_search"


@pytest.mark.asyncio
async def test_tool_call_dispatch_loop(tools: ToolRegistry, memory) -> None:
    ws = FakeWebSocket()
    audio_chunks: list[bytes] = []
    client = RealtimeClient(
        url="wss://example.invalid",
        api_key="test",
        instructions="test",
        voice="ara",
        tools=tools,
        on_audio=audio_chunks.append,
        goodbye_phrases=["goodbye", "stop"],
    )
    client.ws = ws

    pcm = b"\x10\x00\x20\x00"
    await client.handle_event(
        {
            "type": "response.output_audio.delta",
            "delta": base64.b64encode(pcm).decode("ascii"),
        }
    )
    assert audio_chunks == [pcm]

    await client.handle_event(
        {
            "type": "response.function_call_arguments.done",
            "name": "remember_fact",
            "call_id": "call_1",
            "arguments": json.dumps({"content": "Alex likes espresso", "category": "preference"}),
        }
    )
    await client.handle_event(
        {
            "type": "response.function_call_arguments.done",
            "name": "set_timer",
            "call_id": "call_2",
            "arguments": json.dumps({"duration_seconds": 15, "label": "tea"}),
        }
    )
    outputs = [msg for msg in ws.sent if msg.get("type") == "conversation.item.create"]
    assert len(outputs) == 2
    assert outputs[0]["item"]["call_id"] == "call_1"
    assert "espresso" in outputs[0]["item"]["output"]
    assert not any(msg.get("type") == "response.create" for msg in ws.sent)

    await client.handle_event({"type": "response.done"})
    assert ws.sent[-1]["type"] == "response.create"
    recalled = memory.recall_memory("espresso")
    assert recalled["facts"]


@pytest.mark.asyncio
async def test_barge_in_and_goodbye(tools: ToolRegistry) -> None:
    interrupted = {"value": False}
    client = RealtimeClient(
        url="wss://example.invalid",
        api_key="test",
        instructions="test",
        voice="ara",
        tools=tools,
        on_interrupt=lambda: interrupted.__setitem__("value", True),
        goodbye_phrases=["goodbye", "stop"],
    )
    client.ws = FakeWebSocket()
    client.state.speaking = True
    await client.handle_event({"type": "input_audio_buffer.speech_started"})
    assert interrupted["value"] is True
    assert client.state.listening is True
    await client.handle_event(
        {
            "type": "conversation.item.input_audio_transcription.completed",
            "transcript": "okay goodbye",
        }
    )
    assert client.goodbye_requested is True
    assert is_goodbye("please stop", ["stop"]) is True
    assert is_goodbye("what's the weather", ["stop"]) is False


@pytest.mark.asyncio
async def test_unknown_tool_returns_error(tools: ToolRegistry) -> None:
    ws = FakeWebSocket()
    client = RealtimeClient(
        url="wss://example.invalid",
        api_key="test",
        instructions="test",
        voice="ara",
        tools=tools,
    )
    client.ws = ws
    await client.handle_event(
        {
            "type": "response.function_call_arguments.done",
            "name": "not_a_real_tool",
            "call_id": "call_x",
            "arguments": "{}",
        }
    )
    output = ws.sent[0]["item"]["output"]
    assert "unknown tool" in output
