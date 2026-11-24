"""Play reproducible smoke games and compare evaluation weights with the official CLI."""

import argparse
import contextlib
import functools
import json
import os
import random
import subprocess
import tempfile
import threading
import time
from collections import Counter
from dataclasses import replace
from http.server import ThreadingHTTPServer
from pathlib import Path

from battlesnake.engine import MOVES, successful_moves
from battlesnake.strategy import DEFAULT_TIME_BUDGET, Weights, choose_move
from server import Handler


def simple_move(policy, state, snake_id, _budget):
    snake = state.snake(snake_id)
    moves = list(successful_moves(state, snake_id))
    if not moves:
        return "up"
    if policy == "random":
        return random.Random(f"{state.turn}:{snake.body}").choice(moves)

    def distance(move):
        dx, dy = MOVES[move]
        x, y = snake.head
        return min((abs(x + dx - fx) + abs(y + dy - fy) for fx, fy in state.food),
                   default=0)

    return min(moves, key=distance)


def pressure_move(state, snake_id, budget):
    """Play a food-oriented opening while avoiding equal or longer heads."""
    me = state.snake(snake_id)
    if state.turn >= 35 or me is None:
        return choose_move(state, snake_id, budget)
    opponent = next((snake for snake in state.snakes if snake.id != snake_id), None)
    if opponent is None:
        return choose_move(state, snake_id, budget)

    def target(head, move):
        dx, dy = MOVES[move]
        return head[0] + dx, head[1] + dy

    threatened = (
        {target(opponent.head, move) for move in successful_moves(state, opponent.id)}
        if opponent.length >= me.length else set()
    )
    occupied = state.occupied_without_tails()

    def priority(move):
        head = target(me.head, move)
        exits = sum(
            state.in_bounds(cell := target(head, direction)) and cell not in occupied
            for direction in MOVES
        )
        distance = min(
            (abs(head[0] - x) + abs(head[1] - y) for x, y in state.food),
            default=state.width + state.height,
        )
        center_distance = abs(state.width // 2 - head[0]) + abs(state.height // 2 - head[1])
        return head not in threatened, exits > 0, -distance, exits, center_distance

    return max(successful_moves(state, snake_id), key=priority, default="up")


@contextlib.contextmanager
def endpoint(strategy, max_budget=DEFAULT_TIME_BUDGET):
    timings = []
    errors = []

    class BenchHandler(Handler):
        def strategy(self, state, snake_id, budget):
            return strategy(state, snake_id, min(budget, max_budget))

        def _send(self, status, body):
            if self.path == "/move" and (status != 200 or body.get("move") not in MOVES):
                errors.append((status, body))
            super()._send(status, body)

        def do_POST(self):
            start = time.monotonic()
            super().do_POST()
            if self.path == "/move":
                timings.append((time.monotonic() - start) * 1000)

        def log_message(self, *_args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), BenchHandler) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}", timings, errors
        finally:
            server.shutdown()
            thread.join()


MODES = {
    "Duels": ("standard", "standard", 2),
    "Standard": ("standard", "standard", 4),
    "Royale": ("royale", "royale", 4),
    "Constrictor": ("constrictor", "empty", 4),
}


def match(cli, mode, players, seed):
    rules, board_map, size = MODES[mode]
    if len(players) != size:
        raise ValueError(f"{mode} needs {size} players")
    with tempfile.TemporaryDirectory(prefix="snake-replay-") as folder:
        replay = Path(folder, "game.jsonl")
        command = [cli, "play", "-W", "11", "-H", "11", "-s", "-t", "500",
                   "-g", rules, "-m", board_map, "-r", str(seed), "-o", str(replay)]
        for name, url in players:
            command += ["-n", name, "-u", url]
        result = subprocess.run(command, check=True, capture_output=True, text=True, timeout=150)
        logs = result.stdout + result.stderr
        if not replay.is_file() or any(line.startswith("ERROR") for line in logs.splitlines()):
            raise RuntimeError(logs)
        lines = replay.read_text().splitlines()
        summary = json.loads(lines[-1])
        if "isDraw" not in summary:
            raise RuntimeError(result.stdout + result.stderr)
        frames = [frame for frame in map(json.loads, lines[:-1]) if "board" in frame]
        latencies = [
            float(snake["latency"])
            for frame in frames
            for snake in frame["board"]["snakes"] + [frame["you"]]
            if snake.get("name") == "candidate" and snake.get("latency")
        ]
        if max(latencies, default=0) >= 500:
            raise RuntimeError(f"CLI recorded a timeout in {mode}, seed {seed}")
        return summary["winnerName"] or "draw", len(frames), max(latencies, default=0)


def series(cli, candidate, opponents, seeds):
    results = Counter()
    max_latency = 0
    for opponent_name, opponent in opponents:
        for seed in seeds:
            players = [("candidate", candidate), (opponent_name, opponent)]
            for lineup in (players, players[::-1]):
                winner, _, latency = match(cli, "Duels", lineup, seed)
                results["win" if winner == "candidate" else "draw" if winner == "draw" else "loss"] += 1
                max_latency = max(max_latency, latency)
    return dict(results), max_latency


def margin(results):
    return results.get("win", 0) - results.get("loss", 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cli", help="Path to official Battlesnake CLI v1.2.3")
    parser.add_argument("action", choices=("smoke", "tune"))
    parser.add_argument("--pairs", type=int, default=2, help="Seed pairs per opponent and split")
    parser.add_argument("--budget-ms", type=int, default=45, help="Maximum search time per move")
    parser.add_argument("--one-core", action="store_true", help="Pin benchmark and CLI to one Linux CPU")
    args = parser.parse_args()
    if args.pairs <= 0:
        parser.error("--pairs must be positive")
    if not 1 <= args.budget_ms <= int(DEFAULT_TIME_BUDGET * 1000):
        parser.error("--budget-ms is outside the supported server budget")
    if args.one_core:
        if not hasattr(os, "sched_setaffinity"):
            parser.error("--one-core requires Linux CPU affinity")
        os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})

    cli = str(Path(args.cli).resolve())
    baseline = Weights()
    local_endpoint = functools.partial(endpoint, max_budget=args.budget_ms / 1000)
    with contextlib.ExitStack() as stack:
        food = stack.enter_context(local_endpoint(functools.partial(simple_move, "food")))[0]
        current, timings, errors = stack.enter_context(local_endpoint(choose_move))
        if args.action == "smoke":
            random_bot = stack.enter_context(local_endpoint(functools.partial(simple_move, "random")))[0]
            for mode, (_, _, size) in MODES.items():
                players = [("candidate", current), ("food", food)]
                if size == 4:
                    players += [("random", random_bot), ("food2", food)]
                winner, turns, latency = match(cli, mode, players, 31415)
                print(f"{mode}: winner={winner}, frames={turns}, CLI max={latency:g} ms", flush=True)
        else:
            pressure = stack.enter_context(local_endpoint(pressure_move))[0]
            opponents = [("baseline", current), ("food", food), ("pressure", pressure)]
            train = range(31415, 31415 + args.pairs)
            holdout = range(61703, 61703 + args.pairs)
            reference, _ = series(cli, current, opponents, train)
            print(f"Training baseline: {reference}", flush=True)
            trials = []
            for weights in (replace(baseline, territory=7), replace(baseline, length=65)):
                with local_endpoint(functools.partial(choose_move, weights=weights)) as (url, samples, failures):
                    summary, latency = series(cli, url, opponents, train)
                    timings.extend(samples)
                    errors.extend(failures)
                trials.append((summary, weights))
                print(f"Training {weights}: {summary}, CLI max={latency:g} ms", flush=True)
            results, weights = max(trials, key=lambda trial: margin(trial[0]))
            reference_holdout, _ = series(cli, current, opponents, holdout)
            with local_endpoint(functools.partial(choose_move, weights=weights)) as (url, samples, failures):
                checks, latency = series(cli, url, opponents, holdout)
                head_to_head, _ = series(cli, url, [("baseline", current)], holdout)
                timings.extend(samples)
                errors.extend(failures)
            better = (margin(results) > margin(reference) and
                      margin(checks) > margin(reference_holdout) and margin(head_to_head) > 0)
            promote = better and args.one_core and timings and max(timings) < 500 and not errors
            print(f"Holdout baseline={reference_holdout}, {weights}={checks}, "
                  f"direct={head_to_head}, CLI max={latency:g} ms, "
                  f"promote={bool(promote)}", flush=True)
        maximum = max(timings, default=0)
        print(f"Local server /move: {len(timings)} samples, max={maximum:.1f} ms", flush=True)
        if not timings or maximum >= 500 or errors:
            raise SystemExit(f"HTTP timing or response check failed: {errors[:3]}")


if __name__ == "__main__":
    main()
