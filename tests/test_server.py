from __future__ import annotations

import json
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

from server import Handler


class RecordingHandler(Handler):
    budgets = []

    def strategy(self, state, snake_id, budget):
        self.budgets.append(budget)
        return super().strategy(state, snake_id, budget)


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), RecordingHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_metadata(self):
        with urllib.request.urlopen(self.url + "/", timeout=2) as response:
            meta = json.load(response)
        self.assertEqual(meta["apiversion"], "1")

    def test_move_response(self):
        payload = {
            "game": {"id": "test", "ruleset": {"name": "duel", "settings": {}}},
            "turn": 3,
            "board": {
                "width": 11,
                "height": 11,
                "food": [[5, 5]],
                "hazards": [],
                "snakes": [
                    {"id": "mine", "name": "mine", "health": 90, "body": [[1, 2], [1, 1]]},
                    {"id": "other", "name": "other", "health": 90, "body": [[9, 8], [9, 9]]},
                ],
            },
            "you": {"id": "mine", "name": "mine", "health": 90, "body": [[1, 2], [1, 1]]},
        }
        request = urllib.request.Request(
            self.url + "/move",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=2) as response:
            result = json.load(response)
        self.assertIn(result["move"], {"up", "down", "left", "right"})

    def test_arena_move_with_short_timeout_uses_legal_fallback(self):
        me = {"id": "mine", "health": 1, "length": 2,
              "body": [{"x": 1, "y": 1}, {"x": 0, "y": 1}]}
        payload = {
            "game": {"timeout": 15, "ruleset": {"name": "standard"}},
            "turn": 4,
            "board": {"width": 11, "height": 11, "food": [{"x": 2, "y": 1}],
                      "hazards": [], "snakes": [me]},
            "you": me,
        }
        request = urllib.request.Request(
            self.url + "/move",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=2) as response:
            self.assertEqual(json.load(response), {"move": "right"})
        self.assertLessEqual(RecordingHandler.budgets[-1], 0)


if __name__ == "__main__":
    unittest.main()
