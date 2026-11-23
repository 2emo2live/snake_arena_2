#!/usr/bin/env python3
"""HTTP entry point compatible with arena.battlesnake.com."""

from __future__ import annotations

import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict
try:
    from battlesnake import choose_move, parse_state
    from battlesnake.strategy import DEFAULT_TIME_BUDGET
except ImportError as exc:  # pragma: no cover - useful for a broken deployment
    print("Unable to import the Battlesnake package:", exc, file=sys.stderr)
    raise


META = {
    "apiversion": "1",
    "color": "#22c55e",
    "head": "default",
    "tail": "default",
    "version": "1.1.0",
}

MAX_BODY_SIZE = 2_000_000


def read_json(stream, content_length):
    try:
        length = int(content_length or 0)
    except ValueError:
        length = 0
    if length <= 0 or length > MAX_BODY_SIZE:
        return {}
    value = json.loads(stream.read(length).decode("utf-8"))
    return value if isinstance(value, dict) else {}


def move_response(payload, started, strategy=choose_move, *, max_budget=DEFAULT_TIME_BUDGET):
    state, you = parse_state(payload)
    timeout = max(0, int(payload.get("game", {}).get("timeout", 500)))
    reserve = min(100, max(15, timeout * 0.25))
    available = (timeout - reserve) / 1000 - (time.monotonic() - started)
    return {"move": strategy(state, you.id, min(max_budget, available))}


class Handler(BaseHTTPRequestHandler):
    server_version = "SnakeGPT/1.0"
    protocol_version = "HTTP/1.1"
    strategy = staticmethod(choose_move)

    def log_message(self, fmt: str, *args: Any) -> None:
        # Arena receives many requests; keep enough information for diagnosis.
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _send(self, status: int, body: Any) -> None:
        data = json.dumps(body, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    def _read_json(self) -> Dict[str, Any]:
        return read_json(self.rfile, self.headers.get("Content-Length"))

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        if self.path.rstrip("/") in ("", "/"):
            self._send(200, META)
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler API
        started = time.monotonic()
        if self.path.rstrip("/") not in ("/start", "/move", "/end"):
            self._send(404, {"error": "not found"})
            return
        try:
            payload = self._read_json()
            if self.path.rstrip("/") == "/move":
                self._send(200, move_response(payload, started, self.strategy))
            else:
                self._send(200, {})
        except (ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
            sys.stderr.write("bad request: %s\n" % exc)
            self._send(400, {"error": "bad request"})
        except Exception as exc:  # pragma: no cover - last-resort protocol safety
            sys.stderr.write("move failed: %s\n" % exc)
            # The arena expects a direction even when a strategy bug occurs.
            self._send(200, {"move": "down"})


def main() -> None:
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    print(f"SnakeGPT listening on http://{host}:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
