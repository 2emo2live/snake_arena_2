"""WSGI entry point for managed Python hosting."""

import json
import logging
import time
from http import HTTPStatus

from battlesnake.strategy import DEFAULT_TIME_BUDGET
from server import META, move_response, read_json

logger = logging.getLogger(__name__)


def application(environ, start_response, *, max_budget=DEFAULT_TIME_BUDGET):
    started = time.monotonic()
    method = environ["REQUEST_METHOD"]
    path = environ.get("PATH_INFO", "").rstrip("/")
    status = HTTPStatus.OK

    if method == "GET" and not path:
        payload = META
    elif method == "POST" and path in ("/start", "/end"):
        payload = {}
    elif method == "POST" and path == "/move":
        try:
            request = read_json(environ["wsgi.input"], environ.get("CONTENT_LENGTH"))
            payload = move_response(request, started, max_budget=max_budget)
        except (ValueError, TypeError, KeyError) as exc:
            logger.warning("Invalid move request: %s", exc)
            status, payload = HTTPStatus.BAD_REQUEST, {"error": "bad request"}
        except Exception:
            logger.exception("Move failed")
            payload = {"move": "down"}
    else:
        status, payload = HTTPStatus.NOT_FOUND, {"error": "not found"}

    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    start_response(f"{status.value} {status.phrase}", [
        ("Content-Type", "application/json"),
        ("Content-Length", str(len(body))),
    ])
    return [body]
