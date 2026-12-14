"""Build a fresh exact-solver benchmark for the already trained evaluators."""

import argparse
import hashlib
import json
import random
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from time import monotonic, perf_counter

import torch

from connect4.agents import evaluate
from connect4.analysis import DEPTH
from connect4.engine import Game
from connect4.learning import LearningAgent
from connect4.neural import analyze, load_model
from connect4.solver import ExactSolver, SolverTimeout, replay
from scripts.neural_pilot import (
    ROOT,
    baseline_lines,
    board_key,
    calibrate,
    coverage,
    held_out_keys,
    latency,
    learned_lines,
    metrics,
    self_play,
)

RANGES = {"opening": (6, 13), "midgame": (14, 27), "endgame": (28, 38)}
TIMEOUTS = {"opening": 2.0, "midgame": 0.6, "endgame": 0.4}
EXPERIMENTS = ("neural-pilot", "neural-scaled")


def save_json(data, path):
    path.write_text(json.dumps(data, indent=2) + "\n")


def exclusion_keys(teachers, deadline):
    """Reconstruct all training traces, including samples filtered out in training."""
    keys = held_out_keys()
    games_per_seed = {}
    for name in EXPERIMENTS:
        path = ROOT / "experiments" / name / "results.json"
        report = json.loads(path.read_text())
        seed, games = report["args"]["seed"], report["args"]["games"]
        games_per_seed[seed] = max(games, games_per_seed.get(seed, 0))
        sequences = [
            row["moves"] for row in report["train_labels"] + report["test_labels"]
        ] + [moves for _, moves in report["calibration_positions"]]
        keys.update(board_key(replay(moves)) for moves in sequences)

    for seed, games in games_per_seed.items():
        rng = random.Random(seed)
        for _ in range(games):
            if monotonic() >= deadline:
                raise TimeoutError(
                    "Holdout budget expired reconstructing training boards."
                )
            keys.update(board_key(row.game) for row in self_play(rng, teachers))
    return keys


def sample(seed, count, excluded):
    rng = random.Random(seed)
    excluded = set(excluded)
    positions = []
    for name, (lo, hi) in RANGES.items():
        for index in range(count):
            target = lo + index * (hi - lo + 1) // count
            for _ in range(10_000):
                game, moves = Game(), []
                while len(moves) < target and not game.terminal:
                    move = rng.choice(game.legal_moves())
                    moves.append(move)
                    game = game.play(move)
                key = board_key(game)
                if len(game.legal_moves()) >= 2 and key not in excluded:
                    excluded.add(key)
                    positions.append({"stage": name, "moves": moves})
                    break
            else:
                raise RuntimeError(f"Could not sample another {name} at ply {target}.")
    return positions


def solve(row, binary, deadline):
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise TimeoutError("Holdout budget expired before an oracle query.")
    timeout = min(remaining, TIMEOUTS[row["stage"]])
    solver = ExactSolver(binary, timeout=timeout)
    try:
        scores = solver.analyze(row["moves"]).scores
    except SolverTimeout:
        scores = None
    return dict(row, scores=scores, oracle_seconds=solver.seconds, timeout=timeout)


def scores_for_top_three(rows):
    ranked = covered = solved = 0
    for row in rows:
        if row["scores"] is None:
            continue
        exact = sorted(
            (score for score in row["scores"] if score is not None), reverse=True
        )
        actual = [row["scores"][column] for column in row["columns"]]
        solved += 1
        covered += exact[0] in actual
        ranked += actual == exact[:3]
    return {
        "optimal_in_top_three": [covered, solved],
        "exact_top_three": [ranked, solved],
    }


def evaluate_models(rows, calibration, learner, deadline):
    boards = [replay(row["moves"]) for row in rows]
    calibration_boards = [replay(row["moves"]) for row in calibration]
    timing = latency(
        1000 * time_lines(baseline_lines, board)[1] for board in calibration_boards
    )
    factories = {"learned": lambda depth: partial(learned_lines, learner, depth=depth)}
    for size, folder in zip(("small", "large"), EXPERIMENTS, strict=True):
        for arm in ("self_play", "oracle_augmented"):
            path = ROOT / "experiments" / folder / f"{arm}.pt"
            factories[f"{size}_{arm}"] = partial(make_neural_run, load_model(path))

    reports = {}
    for name in ("depth_five", *factories):
        if name == "depth_five":
            depth, trials, run = DEPTH, {DEPTH: timing}, baseline_lines
        else:
            factory = factories[name]
            depth, trials = calibrate(
                factory, calibration_boards, timing["p95_ms"], deadline
            )
            run = factory(depth)
        predictions = []
        for row, board in zip(rows, boards, strict=True):
            if monotonic() >= deadline:
                raise TimeoutError("Holdout budget expired during evaluation.")
            columns, elapsed = time_lines(run, board)
            predictions.append(
                dict(row, columns=columns, column=columns[0], ms=elapsed * 1000)
            )
        groups = {
            stage: [row for row in predictions if row["stage"] == stage]
            for stage in RANGES
        }
        groups["overall"] = predictions
        reports[name] = {
            "depth": depth,
            "calibration_ms": trials,
            "metrics": {
                stage: metrics(group) | scores_for_top_three(group)
                for stage, group in groups.items()
            },
            "predictions": [
                {"columns": row["columns"], "ms": row["ms"]} for row in predictions
            ],
        }
    return timing["p95_ms"], reports


def time_lines(run, board):
    start = perf_counter()
    lines = run(board)
    return [line["column"] for line in lines], perf_counter() - start


def make_neural_run(model, depth):
    return partial(analyze, model, depth=depth)


def build_corpus(args, learned_value, deadline):
    excluded = exclusion_keys((evaluate, learned_value), deadline)
    positions = sample(args.seed, args.count, excluded)
    calibration = sample(
        args.seed + 1,
        12,
        excluded | {board_key(replay(row["moves"])) for row in positions},
    )
    print(
        f"Frozen {len(positions)} positions outside {len(excluded)} prior boards.",
        flush=True,
    )
    provenance = ExactSolver(args.solver).provenance()

    rows = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        query = partial(solve, binary=args.solver, deadline=deadline)
        for row in pool.map(query, positions):
            rows.append(row)
            if len(rows) % args.count == 0:
                print(f"Oracle coverage so far: {coverage(rows)}", flush=True)

    return {
        "seed": args.seed,
        "per_stage": args.count,
        "ranges": RANGES,
        "timeouts": TIMEOUTS,
        "excluded_boards": len(excluded),
        "coverage": coverage(rows),
        "solver": provenance,
        "positions": rows,
        "calibration_positions": calibration,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=78133)
    parser.add_argument("--count", type=int, default=120, help="Positions per stage.")
    parser.add_argument("--budget", type=int, default=300, help="Wall-clock seconds.")
    parser.add_argument("--solver", type=Path, default=ROOT / ".solver/c4solver")
    parser.add_argument(
        "--corpus", type=Path, help="Reuse exact labels from a frozen corpus."
    )
    parser.add_argument(
        "--output", type=Path, default=ROOT / "experiments/neural-holdout"
    )
    args = parser.parse_args()
    if args.count < 1 or args.budget < 1:
        parser.error("Count and budget must be positive.")
    start = monotonic()
    deadline = start + args.budget
    torch.set_num_threads(1)
    learner = LearningAgent.load()
    learned_value = learner.search.evaluator
    args.output.mkdir(parents=True, exist_ok=True)
    corpus_path = args.corpus or args.output / "corpus.json"
    if args.corpus is None:
        save_json(build_corpus(args, learned_value, deadline), corpus_path)
    raw = corpus_path.read_bytes()
    corpus = json.loads(raw)
    rows, calibration = corpus["positions"], corpus["calibration_positions"]
    target, reports = evaluate_models(rows, calibration, learned_value, deadline)
    save_json(
        {
            "corpus_sha256": hashlib.sha256(raw).hexdigest(),
            "calibration_target_ms": target,
            "reports": reports,
            "wall_seconds": monotonic() - start,
        },
        args.output / "results.json",
    )
    print(f"Finished in {monotonic() - start:.1f}s.", flush=True)


if __name__ == "__main__":
    main()
