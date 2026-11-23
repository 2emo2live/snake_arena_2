from __future__ import annotations

import unittest

from battlesnake.engine import GameState, Snake, apply_moves, parse_state, successful_moves
from battlesnake.strategy import choose_move


def state(*snakes: Snake, food=(), hazards=(), width=11, height=11, ruleset="duel"):
    return GameState(
        width=width,
        height=height,
        food=frozenset(food),
        hazards=frozenset(hazards),
        snakes=tuple(snakes),
        ruleset=ruleset,
    )


class EngineTests(unittest.TestCase):
    def test_equal_head_collision_eliminates_both(self):
        left = Snake("left", "left", ((1, 5), (0, 5)), 100, 2)
        right = Snake("right", "right", ((3, 5), (4, 5)), 100, 2)
        board = state(left, right)
        board = apply_moves(board, {"left": "right", "right": "left"})
        self.assertEqual(board.snakes, ())

    def test_longer_snake_survives_head_collision(self):
        left = Snake("left", "left", ((1, 5), (0, 5), (0, 4)), 100, 3)
        right = Snake("right", "right", ((3, 5), (4, 5)), 100, 2)
        board = state(left, right)
        board = apply_moves(board, {"left": "right", "right": "left"})
        self.assertEqual([snake.id for snake in board.snakes], ["left"])

    def test_vacated_tail_can_be_entered_on_same_turn(self):
        me = Snake("me", "me", ((2, 5), (2, 4)), 100, 2)
        other = Snake("other", "other", ((4, 6), (3, 6), (3, 5)), 100, 3)
        board = state(me, other)
        board = apply_moves(board, {"me": "right", "other": "right"})
        self.assertEqual([snake.id for snake in board.snakes], ["me", "other"])

    def test_food_in_hazard_restores_health_and_duplicates_new_tail(self):
        me = Snake("me", "", ((1, 1), (0, 1)), 1, 2)
        board = state(me, food=[(2, 1)], hazards=[(2, 1)])
        self.assertEqual(list(successful_moves(board, "me")), ["right"])
        after = apply_moves(board, {"me": "right"})
        self.assertEqual(after.snakes[0].body, ((2, 1), (1, 1), (1, 1)))
        self.assertEqual(after.snakes[0].health, 100)
        self.assertFalse(after.food)

    def test_constrictor_grows_without_starving(self):
        me = Snake("me", "", ((1, 1), (0, 1), (0, 1)), 1, 3)
        after = apply_moves(state(me, ruleset="constrictor"), {"me": "right"})
        self.assertEqual(after.snakes[0].body, ((2, 1), (1, 1), (0, 1), (0, 1)))
        self.assertEqual(after.snakes[0].health, 100)

    def test_arena_coordinates_and_turn(self):
        board, me = parse_state({
            "turn": 9,
            "game": {"ruleset": {"name": "standard"}, "map": "constrictor"},
            "board": {
                "snakes": [{"id": "me", "body": [{"x": 1, "y": 2}, {"x": 1, "y": 1}]}],
                "food": [{"x": 3, "y": 3}],
                "hazards": [{"x": 2, "y": 3}],
            },
            "you": {"id": "me"},
        })
        self.assertEqual(me.body, ((1, 2), (1, 1)))
        self.assertEqual(board.turn, 9)
        self.assertEqual(board.food, {(3, 3)})
        self.assertEqual(board.hazards, {(2, 3)})
        self.assertTrue(board.constrictor)

    def test_search_checks_head_to_head_at_the_root(self):
        me = Snake("me", "", ((1, 3), (1, 2), (1, 1)), 100, 3)
        other = Snake("other", "", ((3, 3), (3, 4), (4, 4), (4, 3)), 100, 4)
        board = state(me, other, food=[(2, 3)])
        self.assertNotEqual(choose_move(board, "me"), "right")


if __name__ == "__main__":
    unittest.main()
