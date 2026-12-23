"""Reproducible experiments for the Quoridor AI (CSE472s, Section 3.5).

What this script measures
-------------------------
1. Win rates of AI-vs-AI matchups (default 50 games each, sides alternate):
       easy vs medium, easy vs hard, medium vs hard        (required table/chart)
       hard vs random, hard vs greedy                      (strength targets)
2. Alpha-beta pruning: nodes searched per move with and without alpha-beta at
   the same fixed depth, on the same positions (default 20 positions, depth 3).
3. Iterative deepening: the depth the Hard AI completes within its 2 s limit.
4. Weight sensitivity: a position where changing one evaluation weight changes
   the move the AI chooses (Section 3.4 asks for one such example).

Why the random opening?
-----------------------
Easy (greedy), Medium (fixed-depth minimax) and the greedy baseline are fully
deterministic. Without variation, "50 games with sides alternating" would just
repeat the same two games 25 times. So every game starts with a few random
legal pawn moves (``--opening-plies``, default 4 = 2 per player) chosen with
a seeded RNG. Both sides get the same number of random moves, and the seed
makes the whole run repeatable.

Usage
-----
    python experiments.py --smoke                       # quick check (~1-2 min)
    python experiments.py --output results.json         # full run (~1-2 h)
    python experiments.py --output results.json --jobs 2   # use 2 CPU cores
    python make_figures.py results.json                 # tables and charts

A game that reaches ``--max-plies`` without a winner is counted as a draw.
Draws count as half a win in the win rates.
"""

import argparse
import json
import os
import platform
import random
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from datetime import datetime

from ailogic import EvaluationWeights, QuoridorAI
from gamelogic import QuoridorEngine

# (strategy controlling "side A", strategy controlling "side B")
MATCHUPS = (
    ("easy", "medium"),
    ("easy", "hard"),
    ("medium", "hard"),
    ("hard", "random"),
    ("hard", "greedy"),
)
BASELINES = ("random", "greedy")
HARD_TIME_LIMIT = 2.0


# ----------------------------------------------------------------------
# Small helpers
# ----------------------------------------------------------------------
def apply_move(game, move):
    """Apply an AI move tuple to the engine. Return True if it was legal."""
    if move is None:
        return False
    kind, payload = move
    if kind == "pawn":
        return game.move_pawn(*payload)
    if kind == "wall":
        return game.place_wall(*payload)
    return False


def choose_move(ai, game, strategy):
    if strategy in BASELINES:
        return ai.get_baseline_move(game, strategy)
    return ai.get_best_move(game, strategy)


def walls_of(game, player):
    return game.p1_walls if player == 1 else game.p2_walls


# ----------------------------------------------------------------------
# 1. Matchups
# ----------------------------------------------------------------------
def play_game(task):
    """Play one AI-vs-AI game. ``task`` is a dict so it can run in a worker."""
    side_a, side_b = task["side_a"], task["side_b"]
    a_player = task["a_player"]  # which engine player (1 moves first) side A is
    strategy = {a_player: side_a, 3 - a_player: side_b}
    rng = random.Random(task["seed"])
    game = QuoridorEngine()
    ais = {p: QuoridorAI(ai_id=p, time_limit=HARD_TIME_LIMIT, seed=task["seed"] * 10 + p)
           for p in (1, 2)}

    move_times = {side_a: [], side_b: []}
    hard_depths, walls_used = [], {side_a: 0, side_b: 0}
    plies = 0
    while not game.game_over and plies < task["max_plies"]:
        player = game.current_turn
        name = strategy[player]
        if plies < task["opening_plies"]:
            # Random opening (see module docstring); never a winning move.
            options = [m for m in game.get_legal_pawn_moves(player)
                       if m[0] != (game.p1_goal_row if player == 1 else game.p2_goal_row)]
            move = ("pawn", rng.choice(options))
        else:
            started = time.perf_counter()
            move = choose_move(ais[player], game, name)
            move_times[name].append(time.perf_counter() - started)
            if name == "hard":
                hard_depths.append(ais[player].last_search_stats["depth_reached"])
        if not apply_move(game, move):
            raise RuntimeError(f"{name} played an illegal move {move} "
                               f"(game seed {task['seed']}, ply {plies})")
        if move[0] == "wall":
            walls_used[name] += 1
        plies += 1

    winner = strategy[game.winner] if game.game_over else None
    return {
        "side_a": side_a, "side_b": side_b,
        "first_player": strategy[1],
        "winner": winner,               # strategy name, or None for a draw
        "plies": plies,
        "walls_used": walls_used,
        "avg_move_seconds": {k: (statistics.mean(v) if v else 0.0) for k, v in move_times.items()},
        "max_move_seconds": {k: (max(v) if v else 0.0) for k, v in move_times.items()},
        "hard_depths": hard_depths,
        "seed": task["seed"],
    }


def summarize_matchup(side_a, side_b, games):
    n = len(games)
    wins = {side_a: 0, side_b: 0}
    for g in games:
        if g["winner"] is not None:
            wins[g["winner"]] += 1
    draws = n - wins[side_a] - wins[side_b]
    starts = {side_a: sum(g["first_player"] == side_a for g in games),
              side_b: sum(g["first_player"] == side_b for g in games)}
    # Wins when moving first vs second, per strategy.
    wins_first = {s: sum(g["winner"] == s and g["first_player"] == s for g in games)
                  for s in (side_a, side_b)}

    def avg(key, s):
        values = [g[key][s] for g in games if g[key][s] > 0]
        return statistics.mean(values) if values else 0.0

    depths = [d for g in games for d in g["hard_depths"]]
    return {
        "players": [side_a, side_b],
        "games": n,
        "wins": wins,
        "draws": draws,
        "win_rates": {s: (wins[s] + draws / 2) / n for s in (side_a, side_b)},
        "games_started_first": starts,
        "wins_when_moving_first": wins_first,
        "average_plies": statistics.mean(g["plies"] for g in games),
        "average_walls_used": {s: statistics.mean(g["walls_used"][s] for g in games)
                               for s in (side_a, side_b)},
        "average_move_seconds": {s: avg("avg_move_seconds", s) for s in (side_a, side_b)},
        "max_move_seconds": {s: max(g["max_move_seconds"][s] for g in games)
                             for s in (side_a, side_b)},
        "hard_average_depth": statistics.mean(depths) if depths else None,
        "per_game": games,
    }


def run_matchups(games, seed, max_plies, opening_plies, jobs, log):
    tasks = []
    for index, (a, b) in enumerate(MATCHUPS):
        for g in range(games):
            tasks.append({
                "side_a": a, "side_b": b,
                "a_player": 1 if g % 2 == 0 else 2,  # alternate who moves first
                "seed": seed + 1000 * index + g,
                "max_plies": max_plies, "opening_plies": opening_plies,
            })
    results = []
    started = time.perf_counter()
    if jobs > 1:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            for i, r in enumerate(pool.map(play_game, tasks), 1):
                results.append(r)
                log(f"  game {i}/{len(tasks)}: {r['side_a']} vs {r['side_b']} -> "
                    f"{r['winner'] or 'draw'} ({r['plies']} plies, "
                    f"{time.perf_counter() - started:.0f}s elapsed)")
    else:
        for i, t in enumerate(tasks, 1):
            r = play_game(t)
            results.append(r)
            log(f"  game {i}/{len(tasks)}: {r['side_a']} vs {r['side_b']} -> "
                f"{r['winner'] or 'draw'} ({r['plies']} plies, "
                f"{time.perf_counter() - started:.0f}s elapsed)")
    summaries = []
    for a, b in MATCHUPS:
        games_ab = [r for r in results if r["side_a"] == a and r["side_b"] == b]
        summaries.append(summarize_matchup(a, b, games_ab))
    return summaries


# ----------------------------------------------------------------------
# Test positions for the search benchmarks
# ----------------------------------------------------------------------
def random_positions(count, seed):
    """Mid-game positions from random play with pawn moves AND walls.

    Walls are kept on both sides so the search has to consider wall moves,
    which is where most of the branching (and the pruning) happens.
    """
    rng = random.Random(seed)
    positions = []
    while len(positions) < count:
        game = QuoridorEngine()
        for _ in range(rng.randint(4, 20)):
            player = game.current_turn
            if walls_of(game, player) > 4 and rng.random() < 0.35:
                r, c, o = rng.randrange(1, 16, 2), rng.randrange(1, 16, 2), rng.choice("HV")
                if game.place_wall(r, c, o):
                    continue
            goal = game.p1_goal_row if player == 1 else game.p2_goal_row
            options = [m for m in game.get_legal_pawn_moves(player) if m[0] != goal]
            if not options:
                break
            game.move_pawn(*rng.choice(options))
        if not game.game_over and walls_of(game, 1) > 0 and walls_of(game, 2) > 0:
            positions.append(game)
    return positions


def position_text(game):
    """Compact ASCII board (row 0 at the top), used in the report."""
    lines = []
    for r in range(17):
        line = ""
        for c in range(17):
            if r % 2 == 0 and c % 2 == 0:
                line += "1" if (r, c) == game.p1_pos else "2" if (r, c) == game.p2_pos else "."
            elif game.board[r][c] == 1:
                line += "#"
            else:
                line += " "
        lines.append(line.rstrip())
    return "\n".join(lines)


# ----------------------------------------------------------------------
# 2. Alpha-beta node counts
# ----------------------------------------------------------------------
def pruning_one(task):
    game = task["game"]
    ai = QuoridorAI(ai_id=game.current_turn)
    t0 = time.perf_counter()
    move_plain, plain = ai.search_fixed_depth(game, task["depth"], use_alpha_beta=False)
    t1 = time.perf_counter()
    move_ab, pruned = ai.search_fixed_depth(game, task["depth"], use_alpha_beta=True)
    t2 = time.perf_counter()
    return {"nodes_without_alpha_beta": plain, "nodes_with_alpha_beta": pruned,
            "seconds_without": t1 - t0, "seconds_with": t2 - t1,
            "same_move": move_plain == move_ab,
            "walls_left": [game.p1_walls, game.p2_walls]}


def benchmark_pruning(positions, depth, jobs):
    tasks = [{"game": g, "depth": depth} for g in positions]
    if jobs > 1:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            rows = list(pool.map(pruning_one, tasks))
    else:
        rows = [pruning_one(t) for t in tasks]
    plain = [r["nodes_without_alpha_beta"] for r in rows]
    pruned = [r["nodes_with_alpha_beta"] for r in rows]
    return {
        "positions": len(rows),
        "depth_plies": depth,
        "average_nodes_without_alpha_beta": statistics.mean(plain),
        "average_nodes_with_alpha_beta": statistics.mean(pruned),
        "average_saving_percent": 100 * (1 - sum(pruned) / sum(plain)),
        "average_seconds_without": statistics.mean(r["seconds_without"] for r in rows),
        "average_seconds_with": statistics.mean(r["seconds_with"] for r in rows),
        "same_move_count": sum(r["same_move"] for r in rows),
        "per_position": rows,
    }


# ----------------------------------------------------------------------
# 3. Iterative deepening depth of the Hard AI
# ----------------------------------------------------------------------
def hard_depth_one(task):
    game = task["game"]
    ai = QuoridorAI(ai_id=game.current_turn, time_limit=HARD_TIME_LIMIT, seed=task["seed"])
    move = ai.get_best_move(game, "hard")
    check = QuoridorAI._clone(game)
    if not apply_move(check, move):
        raise RuntimeError(f"Hard AI returned an illegal move {move}")
    stats = ai.last_search_stats
    return {"depth_reached": stats["depth_reached"], "elapsed_seconds": stats["elapsed_seconds"],
            "nodes": stats["nodes"]}


def benchmark_hard_depth(positions, seed, jobs):
    tasks = [{"game": g, "seed": seed + i} for i, g in enumerate(positions)]
    if jobs > 1:
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            rows = list(pool.map(hard_depth_one, tasks))
    else:
        rows = [hard_depth_one(t) for t in tasks]
    depths = [r["depth_reached"] for r in rows]
    elapsed = [r["elapsed_seconds"] for r in rows]
    return {
        "positions": len(rows),
        "time_limit_seconds": HARD_TIME_LIMIT,
        "average_depth_reached": statistics.mean(depths),
        "minimum_depth_reached": min(depths),
        "maximum_depth_reached": max(depths),
        "depth_histogram": {str(d): depths.count(d) for d in sorted(set(depths))},
        "average_elapsed_seconds": statistics.mean(elapsed),
        "maximum_elapsed_seconds": max(elapsed),
        "average_nodes": statistics.mean(r["nodes"] for r in rows),
        "per_position": rows,
    }


# ----------------------------------------------------------------------
# 4. Weight sensitivity example (Section 3.4)
# ----------------------------------------------------------------------
def weight_sensitivity(positions, depth=2, variants=None):
    """Find positions where changing one weight changes the chosen move."""
    base = EvaluationWeights()
    if variants is None:
        variants = {
            "wall_difference=0": replace(base, wall_difference=0.0),
            "wall_difference=8": replace(base, wall_difference=8.0),
            "path_difference=2": replace(base, path_difference=2.0),
            "mobility=3": replace(base, mobility=3.0),
        }
    examples = []
    changed_counts = {name: 0 for name in variants}
    for index, game in enumerate(positions):
        player = game.current_turn
        default_move, _ = QuoridorAI(ai_id=player, weights=base).search_fixed_depth(
            game, depth, use_alpha_beta=True)
        for name, weights in variants.items():
            move, _ = QuoridorAI(ai_id=player, weights=weights).search_fixed_depth(
                game, depth, use_alpha_beta=True)
            if move != default_move:
                changed_counts[name] += 1
                if len(examples) < 3 and not any(e["variant"] == name for e in examples):
                    examples.append({
                        "position_index": index,
                        "player_to_move": player,
                        "walls_left": {"p1": game.p1_walls, "p2": game.p2_walls},
                        "board": position_text(game),
                        "variant": name,
                        "move_with_default_weights": default_move,
                        "move_with_changed_weight": move,
                    })
    return {
        "search_depth": depth,
        "default_weights": asdict(base),
        "positions_tested": len(positions),
        "positions_where_move_changed": changed_counts,
        "examples": examples,
    }


# ----------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------
def run_all(args, log):
    report = {
        "configuration": {
            "date": datetime.now().isoformat(timespec="seconds"),
            "command": " ".join(sys.argv),
            "python": platform.python_version(),
            "machine": f"{platform.system()} {platform.machine()}, {os.cpu_count()} CPU cores",
            "seed": args.seed,
            "games_per_matchup": args.games,
            "opening_random_plies": args.opening_plies,
            "max_plies_per_game": args.max_plies,
            "pruning_positions": args.positions,
            "pruning_depth_plies": args.depth,
            "hard_depth_positions": args.hard_depth_positions,
            "medium_depth_plies": 3,
            "hard_time_limit_seconds": HARD_TIME_LIMIT,
            "evaluation_weights": asdict(EvaluationWeights()),
            "easy": "greedy pawn move chosen by the evaluation function",
            "random_baseline": "uniformly random legal pawn move (never places walls)",
            "greedy_baseline": "pawn move with the best evaluation after one ply (never places walls)",
            "jobs": args.jobs,
        }
    }
    t0 = time.perf_counter()
    log(f"[1/4] Matchups: {len(MATCHUPS)} x {args.games} games")
    report["matchups"] = run_matchups(args.games, args.seed, args.max_plies,
                                      args.opening_plies, args.jobs, log)
    for m in report["matchups"]:
        a, b = m["players"]
        log(f"      {a} vs {b}: {m['wins'][a]}-{m['wins'][b]} (draws {m['draws']})")

    samples = random_positions(max(args.positions, args.hard_depth_positions), args.seed)
    log(f"[2/4] Alpha-beta node counts on {args.positions} positions, depth {args.depth}")
    report["alpha_beta_node_counts"] = benchmark_pruning(samples[:args.positions], args.depth, args.jobs)
    log(f"      saving {report['alpha_beta_node_counts']['average_saving_percent']:.1f}%")

    log(f"[3/4] Hard iterative deepening on {args.hard_depth_positions} positions")
    report["hard_iterative_deepening"] = benchmark_hard_depth(
        samples[:args.hard_depth_positions], args.seed, args.jobs)
    log(f"      average depth {report['hard_iterative_deepening']['average_depth_reached']:.2f}")

    log("[4/4] Weight sensitivity")
    report["weight_sensitivity"] = weight_sensitivity(samples[:args.positions])
    log(f"      {report['weight_sensitivity']['positions_where_move_changed']}")
    report["configuration"]["total_seconds"] = round(time.perf_counter() - t0, 1)
    return report


def main():
    parser = argparse.ArgumentParser(description="Quoridor AI experiments (Section 3.5)")
    parser.add_argument("--games", type=int, default=50, help="games per matchup (default 50)")
    parser.add_argument("--positions", type=int, default=20,
                        help="positions for the alpha-beta comparison (default 20)")
    parser.add_argument("--hard-depth-positions", type=int, default=20,
                        help="positions for the Hard depth benchmark (default 20)")
    parser.add_argument("--depth", type=int, default=3, help="depth for node counts (default 3)")
    parser.add_argument("--seed", type=int, default=472026)
    parser.add_argument("--max-plies", type=int, default=300,
                        help="plies before a game counts as a draw (default 300)")
    parser.add_argument("--opening-plies", type=int, default=4,
                        help="random pawn moves at the start of each game (default 4)")
    parser.add_argument("--jobs", type=int, default=1, help="parallel worker processes")
    parser.add_argument("--output", default=None, help="save the JSON report to this file")
    parser.add_argument("--smoke", action="store_true",
                        help="tiny run to check that everything works")
    args = parser.parse_args()
    if args.smoke:
        args.games, args.positions, args.hard_depth_positions = 2, 2, 2
        args.depth, args.max_plies = 2, 60
    if min(args.games, args.positions, args.hard_depth_positions, args.depth, args.max_plies) < 1:
        parser.error("games, positions, depth and max-plies must be positive")

    def log(message):
        print(message, file=sys.stderr, flush=True)

    report = run_all(args, log)
    text = json.dumps(report, indent=2)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        log(f"Saved {args.output} ({report['configuration']['total_seconds']} s)")
    else:
        print(text)


if __name__ == "__main__":
    main()
