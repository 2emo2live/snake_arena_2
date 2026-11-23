"""Deadline-aware search over simultaneous Battlesnake moves."""

from __future__ import annotations

import itertools
import time
from collections import deque
from dataclasses import dataclass

from .engine import GameState, MOVES, Point, Snake, apply_moves, successful_moves

DEFAULT_TIME_BUDGET = 0.16
WIN = 100_000


@dataclass(frozen=True)
class Weights:
    territory: float = 5
    length: float = 42
    food: float = 12


def _target(head: Point, move: str) -> Point:
    dx, dy = MOVES[move]
    return head[0] + dx, head[1] + dy


def _distance(a: Point, b: Point) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def _ordered_moves(state: GameState, snake: Snake) -> list[str]:
    occupied = state.occupied_without_tails()

    def priority(move: str) -> float:
        target = _target(snake.head, move)
        x, y = target
        space = sum(
            state.in_bounds(cell := _target(target, direction)) and cell not in occupied
            for direction in MOVES
        )
        edge = min(x, y, state.width - 1 - x, state.height - 1 - y)
        food = 6 + (100 - snake.health) / 8 if target in state.food else 0
        risk = state.hazard_damage if target in state.hazards and target not in state.food else 0
        return 4 * space + edge + food - risk

    return sorted(successful_moves(state, snake.id), key=priority, reverse=True)


def _reach(
    state: GameState, snake: Snake, occupied: set[Point]
) -> tuple[dict[Point, int], int | None]:
    """Find reachable cells and the shortest survivable route to known food."""
    distances = {snake.head: 0}
    # Keep topology and health separate: the territory map describes space,
    # while health costs decide which food the snake can actually reach.
    queue = deque([snake.head])
    while queue:
        point = queue.popleft()
        distance = distances[point] + 1
        for move in MOVES:
            cell = _target(point, move)
            if state.in_bounds(cell) and cell not in occupied and cell not in distances:
                distances[cell] = distance
                queue.append(cell)

    if not state.food or state.constrictor:
        return distances, None

    if not state.hazards:
        food = min((distances[p] for p in state.food & distances.keys()), default=snake.health + 1)
        return distances, food if food <= snake.health else None

    queue_with_health = deque([(snake.head, snake.health, 0)])
    best_health = {snake.head: snake.health}
    while queue_with_health:
        point, health, distance = queue_with_health.popleft()
        for move in MOVES:
            cell = _target(point, move)
            if cell not in distances:
                continue
            if cell in state.food:
                return distances, distance + 1
            remaining = health - 1
            if cell in state.hazards:
                remaining -= state.hazard_damage
            if remaining > best_health.get(cell, 0):
                best_health[cell] = remaining
                queue_with_health.append((cell, remaining, distance + 1))
    return distances, None


def _evaluate(state: GameState, my_id: str, weights: Weights, ply: int) -> float:
    me = state.snake(my_id)
    if not state.snakes:
        return 0
    if me is None:
        return -WIN + ply
    if len(state.snakes) == 1:
        return WIN - ply

    occupied = state.occupied_without_tails()
    reach = [_reach(state, snake, occupied) for snake in state.snakes]
    territory = dict.fromkeys((snake.id for snake in state.snakes), 0)
    arrivals: dict[Point, tuple[int, int, str | None]] = {}
    for snake, (distances, _) in zip(state.snakes, reach):
        for cell, distance in distances.items():
            key = (distance, -snake.length)
            previous = arrivals.get(cell)
            if previous is None or key < previous[:2]:
                arrivals[cell] = (*key, snake.id)
            elif key == previous[:2]:
                arrivals[cell] = (*key, None)
    for _, _, owner in arrivals.values():
        if owner is not None:
            territory[owner] += 1

    scores = {}
    for snake, (distances, nearest) in zip(state.snakes, reach):
        exits = len(list(successful_moves(state, snake.id)))
        room = len(distances)
        score = weights.territory * territory[snake.id] + 2 * room + 10 * exits
        score -= 22 * max(0, min(snake.length + 3, 22) - room)
        if state.constrictor:
            scores[snake.id] = score
            continue
        if snake.tail in distances and snake.tail not in occupied:
            score += 18
        score += weights.length * snake.length + 0.7 * snake.health
        if nearest is not None:
            hunger = 1 + max(0, 65 - snake.health) / 9
            score += weights.food * hunger / (1 + nearest)
        else:
            score -= 4 * max(0, 38 - snake.health)
        scores[snake.id] = score

    return scores[my_id] - max(score for snake_id, score in scores.items() if snake_id != my_id)


class DeadlineReached(Exception):
    pass


class Searcher:
    def __init__(self, my_id: str, deadline: float, weights: Weights):
        self.my_id = my_id
        self.deadline = deadline
        self.weights = weights

    def _check_time(self) -> None:
        if time.monotonic() >= self.deadline:
            raise DeadlineReached

    def _opponent_moves(self, state: GameState, snake: Snake, target: Point, ply: int) -> list[str]:
        if len(state.snakes) == 2 and ply == 0:
            # Even a doomed move can still affect another snake this turn.
            return list(MOVES)
        moves = _ordered_moves(state, snake)
        if not moves:
            return list(MOVES) if len(state.snakes) == 2 else [max(
                MOVES, key=lambda move: state.in_bounds(_target(snake.head, move))
            )]
        if len(state.snakes) > 2 and ply > 0:
            return moves[:2]
        if len(state.snakes) > 2:
            return list(dict.fromkeys(moves[:2] + [
                move for move in moves if _target(snake.head, move) == target
            ]))
        return moves

    def _worst_reply(
        self, state: GameState, me: Snake, move: str, depth: int, ply: int, best: float
    ) -> float:
        options = [
            [move] if snake.id == self.my_id else
            self._opponent_moves(state, snake, _target(me.head, move), ply)
            for snake in state.snakes
        ]
        worst = float("inf")
        for choices in itertools.product(*options):
            self._check_time()
            child = apply_moves(state, dict(zip((snake.id for snake in state.snakes), choices)))
            worst = min(worst, self._value(child, depth - 1, ply + 1))
            if worst <= best:
                break
        return worst

    def _value(self, state: GameState, depth: int, ply: int) -> float:
        self._check_time()
        me = state.snake(self.my_id)
        if depth == 0 or len(state.snakes) <= 1 or me is None:
            return _evaluate(state, self.my_id, self.weights, ply)
        best = float("-inf")
        for move in _ordered_moves(state, me) or list(MOVES):
            best = max(best, self._worst_reply(state, me, move, depth, ply, best))
        return best

    def choose(self, state: GameState, me: Snake, moves: list[str]) -> str:
        # Preserve a fast fallback that checks immediate head-to-head threats.
        threats = {
            _target(opponent.head, move)
            for opponent in state.snakes if opponent.id != me.id and opponent.length >= me.length
            for move in successful_moves(state, opponent.id)
        }
        moves.sort(key=lambda move: _target(me.head, move) in threats)
        chosen = moves[0]
        max_depth = 3 if len(state.snakes) == 2 else 2
        for depth in range(1, max_depth + 1):
            best = float("-inf")
            candidate = chosen
            try:
                for move in [chosen] + [move for move in moves if move != chosen]:
                    score = self._worst_reply(state, me, move, depth, 0, best)
                    if score > best:
                        candidate, best = move, score
            except DeadlineReached:
                break
            chosen = candidate
            if abs(best) >= WIN - depth:
                break
        return chosen


def choose_move(
    state: GameState,
    snake_id: str,
    time_budget: float = DEFAULT_TIME_BUDGET,
    weights: Weights = Weights(),
) -> str:
    deadline = time.monotonic() + max(0.0, time_budget)
    me = state.snake(snake_id)
    if me is None:
        return "up"
    moves = _ordered_moves(state, me)
    if not moves:
        return next((move for move in MOVES if state.in_bounds(_target(me.head, move))), "up")
    if len(moves) == 1:
        return moves[0]
    return Searcher(snake_id, deadline, weights).choose(state, me, moves)
