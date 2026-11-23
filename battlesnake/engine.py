"""A small, dependency-free model of the Battlesnake board.

The model intentionally implements only the mechanics needed by the strategy.
The authoritative game engine still sends every real board in the HTTP
request; this module is used to reason about the next few moves.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Dict, Iterable, Mapping, Optional, Set, Tuple


Point = Tuple[int, int]

MOVES: Dict[str, Point] = {
    "up": (0, 1),
    "down": (0, -1),
    "left": (-1, 0),
    "right": (1, 0),
}


@dataclass(frozen=True)
class Snake:
    id: str
    name: str
    body: Tuple[Point, ...]
    health: int
    length: int

    @property
    def head(self) -> Point:
        return self.body[0]

    @property
    def tail(self) -> Point:
        return self.body[-1]


@dataclass(frozen=True)
class GameState:
    width: int
    height: int
    food: frozenset[Point]
    hazards: frozenset[Point]
    snakes: Tuple[Snake, ...]
    ruleset: str = "standard"
    turn: int = 0
    hazard_damage: int = 15

    def snake(self, snake_id: str) -> Optional[Snake]:
        for snake in self.snakes:
            if snake.id == snake_id:
                return snake
        return None

    @property
    def constrictor(self) -> bool:
        return self.ruleset == "constrictor"

    def in_bounds(self, point: Point) -> bool:
        x, y = point
        return 0 <= x < self.width and 0 <= y < self.height

    def occupied_without_tails(self) -> Set[Point]:
        """Cells that remain occupied after all snakes advance one square."""
        occupied: Set[Point] = set()
        for snake in self.snakes:
            occupied.update(snake.body if self.constrictor else snake.body[:-1])
        return occupied


def _point(value: object, default: Point = (0, 0)) -> Point:
    if isinstance(value, Mapping):
        value = (value["x"], value["y"])
    if not isinstance(value, (list, tuple)) or len(value) < 2:
        return default
    try:
        return int(value[0]), int(value[1])
    except (TypeError, ValueError):
        return default


def _points(values: object) -> frozenset[Point]:
    if not isinstance(values, (list, tuple)):
        return frozenset()
    return frozenset(_point(value) for value in values)


def parse_state(payload: Mapping[str, object]) -> Tuple[GameState, Snake]:
    """Convert an Arena API request into an immutable state."""
    board_value = payload.get("board", {})
    board: Mapping[str, object] = board_value if isinstance(board_value, Mapping) else {}
    width = max(1, int(board.get("width", 11)))
    height = max(1, int(board.get("height", 11)))

    snakes = []
    raw_snakes = board.get("snakes", [])
    if isinstance(raw_snakes, list):
        for raw in raw_snakes:
            if not isinstance(raw, Mapping):
                continue
            raw_body = raw.get("body", [])
            if not isinstance(raw_body, list) or not raw_body:
                continue
            body = tuple(_point(segment) for segment in raw_body)
            snakes.append(
                Snake(
                    id=str(raw.get("id", "")),
                    name=str(raw.get("name", "")),
                    body=body,
                    health=int(raw.get("health", 100)),
                    length=int(raw.get("length", len(body))),
                )
            )

    game_value = payload.get("game", {})
    game: Mapping[str, object] = game_value if isinstance(game_value, Mapping) else {}
    rules_value = game.get("ruleset", {})
    rules: Mapping[str, object] = rules_value if isinstance(rules_value, Mapping) else {}
    settings_value = rules.get("settings", {})
    settings: Mapping[str, object] = (
        settings_value if isinstance(settings_value, Mapping) else {}
    )

    you_value = payload.get("you", {})
    you_raw: Mapping[str, object] = you_value if isinstance(you_value, Mapping) else {}
    you_id = str(you_raw.get("id", ""))
    you = next((snake for snake in snakes if snake.id == you_id), None)
    if you is None and snakes:
        you = max(snakes, key=lambda snake: snake.length)
    if you is None:
        you = Snake("", "", ((0, 0),), 0, 0)

    state = GameState(
        width=width,
        height=height,
        food=_points(board.get("food", [])),
        hazards=_points(board.get("hazards", [])),
        snakes=tuple(snakes),
        ruleset=("constrictor" if game.get("map") == "constrictor" else
                 str(rules.get("name", "standard")).lower()),
        turn=max(0, int(payload.get("turn", game.get("turn", 0)))),
        hazard_damage=max(0, int(settings.get("hazardDamagePerTurn", 14))),
    )
    return state, you


def successful_moves(state: GameState, snake_id: str) -> Iterable[str]:
    """Yield moves that do not immediately hit a wall or a persistent segment."""
    snake = state.snake(snake_id)
    if snake is None or not snake.body:
        return
    persistent = state.occupied_without_tails()
    for name, (dx, dy) in MOVES.items():
        target = snake.head[0] + dx, snake.head[1] + dy
        if not state.in_bounds(target) or target in persistent:
            continue
        damage = state.hazard_damage if target in state.hazards else 0
        if not state.constrictor and target not in state.food and snake.health <= 1 + damage:
            continue
        yield name


def apply_moves(
    state: GameState, moves: Mapping[str, str]
) -> GameState:
    """Advance one simultaneous turn with the known food and hazards."""
    moved: dict[str, Snake] = {}
    eaten: Set[Point] = set()
    for snake in state.snakes:
        move = moves.get(snake.id)
        if move not in MOVES:
            continue
        dx, dy = MOVES[move]
        target = snake.head[0] + dx, snake.head[1] + dy
        body = (target,) + snake.body[:-1]
        health = snake.health
        if state.constrictor:
            # Growth duplicates the post-move tail, so a stacked tail persists.
            body += (body[-1],)
            health = 100
        elif target in state.food:
            body += (body[-1],)
            eaten.add(target)
            health = 100
        else:
            damage = state.hazard_damage if target in state.hazards else 0
            health -= 1 + damage
        if health > 0 and state.in_bounds(target):
            moved[snake.id] = replace(snake, body=body, health=health, length=len(body))

    occupied = {cell for snake in moved.values() for cell in snake.body[1:]}
    head_lengths: dict[Point, list[int]] = {}
    for snake in moved.values():
        head_lengths.setdefault(snake.head, []).append(snake.length)

    survivors = tuple(
        snake for snake in moved.values()
        if snake.head not in occupied
        and sum(length >= snake.length for length in head_lengths[snake.head]) == 1
    )
    return replace(state, food=state.food - eaten, snakes=survivors, turn=state.turn + 1)
