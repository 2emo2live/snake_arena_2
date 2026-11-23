import io
import json
import unittest
from wsgiref.util import setup_testing_defaults
from wsgiref.validate import validator

from wsgi import application


class WsgiTests(unittest.TestCase):
    def request(self, method, path, payload=None):
        raw = json.dumps(payload).encode() if payload is not None else b""
        environ = {}
        setup_testing_defaults(environ)
        environ.update(REQUEST_METHOD=method, PATH_INFO=path, QUERY_STRING="", CONTENT_LENGTH=str(len(raw)))
        environ["wsgi.input"] = io.BytesIO(raw)
        response = []

        def start_response(status, headers):
            response.extend((status, dict(headers)))

        iterator = validator(application)(environ, start_response)
        try:
            body = b"".join(iterator)
        finally:
            iterator.close()
        self.assertEqual(response[1]["Content-Type"], "application/json")
        self.assertEqual(int(response[1]["Content-Length"]), len(body))
        return response[0], json.loads(body)

    def test_root_and_lifecycle(self):
        status, meta = self.request("GET", "/")
        self.assertEqual(status, "200 OK")
        self.assertEqual(meta["apiversion"], "1")
        for path in ("/start", "/end"):
            self.assertEqual(self.request("POST", path), ("200 OK", {}))
        self.assertEqual(self.request("GET", "/unknown")[0], "404 Not Found")

    def test_move_with_arena_coordinates(self):
        me = {"id": "bot", "health": 1,
              "body": [{"x": 1, "y": 1}, {"x": 0, "y": 1}]}
        payload = {
            "game": {"timeout": 500}, "turn": 4, "you": me,
            "board": {"width": 11, "height": 11, "snakes": [me],
                      "food": [{"x": 2, "y": 1}], "hazards": []},
        }
        self.assertEqual(self.request("POST", "/move", payload), ("200 OK", {"move": "right"}))
