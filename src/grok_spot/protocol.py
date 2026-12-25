"""Grok Voice realtime protocol helpers: parsing, session payloads, goodbye detection."""

from __future__ import annotations

import base64
import json
from typing import Any

AUDIO_DELTA_EVENTS = {
    "response.output_audio.delta",
    "response.audio.delta",
}
TRANSCRIPT_DELTA_EVENTS = {
    "response.output_audio_transcript.delta",
    "response.audio_transcript.delta",
}
USER_TRANSCRIPT_EVENTS = {
    "conversation.item.input_audio_transcription.completed",
    "conversation.item.input_audio_transcription.updated",
}


def parse_server_message(raw: str | bytes | dict[str, Any]) -> dict[str, Any]:
    if isinstance(raw, dict):
        event = dict(raw)
    elif isinstance(raw, bytes):
        try:
            event = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return {"type": "binary.audio", "audio": raw}
    else:
        event = json.loads(raw)
    if not isinstance(event, dict) or "type" not in event:
        raise ValueError("Realtime event must be a JSON object with a type field")
    return event


def encode_audio_append(pcm16: bytes) -> dict[str, Any]:
    return {
        "type": "input_audio_buffer.append",
        "audio": base64.b64encode(pcm16).decode("ascii"),
    }


def decode_audio_delta(event: dict[str, Any]) -> bytes:
    payload = event.get("delta") or event.get("audio") or ""
    if isinstance(payload, bytes):
        return payload
    if not payload:
        return b""
    return base64.b64decode(payload)


def function_call_output(call_id: str, output: Any) -> dict[str, Any]:
    if not isinstance(output, str):
        output = json.dumps(output, ensure_ascii=False)
    return {
        "type": "conversation.item.create",
        "item": {
            "type": "function_call_output",
            "call_id": call_id,
            "output": output,
        },
    }


def response_create() -> dict[str, str]:
    return {"type": "response.create"}


def response_cancel() -> dict[str, str]:
    return {"type": "response.cancel"}


def build_session_update(
    *,
    instructions: str,
    voice: str,
    tools: list[dict[str, Any]],
    sample_rate: int = 24000,
    reasoning_effort: str | None = "none",
    turn_detection: str | None = "server_vad",
) -> dict[str, Any]:
    session: dict[str, Any] = {
        "voice": voice,
        "instructions": instructions,
        "turn_detection": {"type": turn_detection} if turn_detection else None,
        "audio": {
            "input": {
                "format": {"type": "audio/pcm", "rate": sample_rate},
                "transcription": {"model": "grok-transcribe"},
            },
            "output": {"format": {"type": "audio/pcm", "rate": sample_rate}},
        },
        "tools": tools,
    }
    if reasoning_effort:
        session["reasoning"] = {"effort": reasoning_effort}
    return {"type": "session.update", "session": session}


def is_goodbye(transcript: str, phrases: list[str]) -> bool:
    text = " ".join(transcript.lower().strip().split())
    if not text:
        return False
    for phrase in phrases:
        needle = phrase.lower().strip()
        if not needle:
            continue
        if text == needle or text.startswith(needle + " ") or text.endswith(" " + needle) or f" {needle} " in f" {text} ":
            return True
    return False


def extract_function_call(event: dict[str, Any]) -> dict[str, Any] | None:
    if event.get("type") != "response.function_call_arguments.done":
        return None
    arguments = event.get("arguments") or "{}"
    if isinstance(arguments, str):
        try:
            parsed = json.loads(arguments) if arguments else {}
        except json.JSONDecodeError:
            parsed = {"_raw": arguments}
    elif isinstance(arguments, dict):
        parsed = arguments
    else:
        parsed = {}
    return {
        "name": event.get("name"),
        "call_id": event.get("call_id"),
        "arguments": parsed,
    }
