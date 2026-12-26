"""Desktop companion watcher: stream agent/build steps to a Grok Spot."""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from typing import Any


def post_json(url: str, payload: dict[str, Any], timeout: float = 5.0) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as response:
        body = response.read().decode("utf-8")
    return json.loads(body) if body else {}


def get_json(url: str, timeout: float = 5.0) -> dict[str, Any]:
    with urllib.request.urlopen(url, timeout=timeout) as response:
        body = response.read().decode("utf-8")
    return json.loads(body) if body else {}


def default_base(host: str, port: int) -> str:
    host = host.rstrip("/")
    if host.startswith("http://") or host.startswith("https://"):
        return host
    return f"http://{host}:{port}"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="grok-spot-watch",
        description="Stream live agent or build steps to a Grok Spot companion display.",
    )
    parser.add_argument("--host", default="grok-spot.local", help="Spot hostname or URL")
    parser.add_argument("--port", type=int, default=8742)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="Print /status JSON")
    step = sub.add_parser("step", help="Push a running step")
    step.add_argument("title")
    step.add_argument("--detail", default="")
    step.add_argument("--id")
    done = sub.add_parser("done", help="Mark the current task finished (wink + chime)")
    done.add_argument("title", nargs="?", default="Done")
    done.add_argument("--detail", default="")
    tail = sub.add_parser("tail", help="Tail a JSONL file of {title,status} events")
    tail.add_argument("path")
    tail.add_argument("--poll", type=float, default=0.4)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    base = default_base(args.host, args.port)
    try:
        if args.cmd == "status":
            print(json.dumps(get_json(f"{base}/status"), indent=2))
            return 0
        if args.cmd == "step":
            payload: dict[str, Any] = {"type": "step", "title": args.title, "status": "running", "detail": args.detail}
            if args.id:
                payload["id"] = args.id
            print(json.dumps(post_json(f"{base}/companion/events", payload), indent=2))
            return 0
        if args.cmd == "done":
            print(
                json.dumps(
                    post_json(
                        f"{base}/companion/complete",
                        {"title": args.title, "detail": args.detail},
                    ),
                    indent=2,
                )
            )
            return 0
        if args.cmd == "tail":
            return _tail(base, args.path, args.poll)
    except urllib.error.URLError as exc:
        print(f"grok-spot-watch: cannot reach {base}: {exc}", file=sys.stderr)
        return 1
    return 0


def _tail(base: str, path: str, poll: float) -> int:
    offset = 0
    while True:
        try:
            with open(path, encoding="utf-8") as handle:
                handle.seek(offset)
                chunk = handle.read()
                offset = handle.tell()
        except FileNotFoundError:
            time.sleep(poll)
            continue
        for line in chunk.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                payload = {"type": "step", "title": line, "status": "running"}
            if not isinstance(payload, dict):
                continue
            payload.setdefault("type", "step")
            url = f"{base}/companion/complete" if payload.get("type") in {"done", "complete"} else f"{base}/companion/events"
            try:
                post_json(url, payload)
            except urllib.error.URLError as exc:
                print(f"watch push failed: {exc}", file=sys.stderr)
        time.sleep(poll)


if __name__ == "__main__":
    raise SystemExit(main())
