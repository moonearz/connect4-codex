"""Collect full-move native search targets and selective oracle labels."""

import argparse
import gzip
import hashlib
import json
import random
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from time import monotonic

from connect4.agents import evaluate
from connect4.fast_analysis import NativeAnalysis
from connect4.learning import LearningAgent
from connect4.solver import ExactSolver, SolverTimeout, replay
from scripts.neural_holdout import sample, save_json, solve
from scripts.neural_pilot import (
    ROOT,
    STAGES,
    board_key,
    coverage,
    held_out_keys,
    independent_keys,
    self_play,
    stage,
)

ORACLE_TIMEOUTS = {"opening": 0.7, "midgame": 0.45, "endgame": 0.3}


def launch_queries(rows, call):
    with ThreadPoolExecutor(max_workers=2) as pool:
        yield from pool.map(call, rows)


def check_deadline(deadline):
    if monotonic() >= deadline:
        raise TimeoutError("Data collection budget exhausted.")


def prior_reservations():
    excluded = held_out_keys()
    excluded.update(independent_keys(ROOT / "experiments/neural-holdout/corpus.json"))
    for name in ("neural-pilot", "neural-scaled"):
        path = ROOT / "experiments" / name / "results.json"
        report = json.loads(path.read_text())
        rows = report["train_labels"] + report["test_labels"]
        moves = [row["moves"] for row in rows]
        moves.extend(seq for _, seq in report["calibration_positions"])
        excluded.update(board_key(replay(seq)) for seq in moves)
        if report["args"]["seed"] != 12026:
            raise ValueError("Reconstruction requires the recorded pilot seed.")
    return excluded


def source_positions(games, teachers, reserved, deadline):
    rng = random.Random(12026)
    pool = {}
    for index in range(games):
        check_deadline(deadline)
        for row in self_play(rng, teachers):
            key = board_key(row.game)
            if key not in reserved:
                pool.setdefault(key, row)
        if (index + 1) % 2000 == 0:
            print(f"Replayed {index + 1:,} games.", flush=True)
    return pool


def teacher_row(item, teacher, deadline):
    split, example = item
    check_deadline(deadline)
    scores = [None] * 7
    for row in teacher(example.game, limit=7):
        scores[row["column"]] = row["score"]
    best = max(score for score in scores if score is not None)
    return {
        "split": split,
        "stage": stage(example.moves),
        "moves": example.moves,
        "teacher": scores,
        "disagreement": not any(scores[c] == best for c in example.policy),
        "scores": None,
    }


def oracle_candidates(rows, limit, rng):
    candidates = []
    for name in STAGES:
        group = [
            row for row in rows if row["stage"] == name and row["split"] == "train"
        ]
        rng.shuffle(group)
        disputed = [row for row in group if row["disagreement"]]
        selected = disputed[: limit // 2]
        used = {tuple(row["moves"]) for row in selected}
        uniform = [row for row in group if tuple(row["moves"]) not in used]
        candidates.extend(selected + uniform[: limit - len(selected)])
    return candidates


def label_training(row, binary, deadline):
    check_deadline(deadline)
    timeout = min(ORACLE_TIMEOUTS[row["stage"]], deadline - monotonic())
    if timeout <= 0:
        raise TimeoutError("Oracle budget exhausted.")
    solver = ExactSolver(binary, timeout=timeout)
    try:
        scores = solver.analyze(row["moves"]).scores
    except SolverTimeout:
        scores = None
    return dict(row, scores=scores, oracle_seconds=solver.seconds)


def build(args):
    start = monotonic()
    deadline = start + args.budget
    learner = LearningAgent.load()
    reserved = prior_reservations()
    pool = source_positions(
        args.games, (evaluate, learner.search.evaluator), reserved, deadline
    )
    excluded = reserved | pool.keys()
    test = sample(args.seed + 1, args.test_per_stage, excluded)
    excluded.update(board_key(replay(row["moves"])) for row in test)
    calibration = sample(args.seed + 2, 12, excluded)

    rng = random.Random(args.seed)
    strata = {name: [] for name in STAGES}
    for example in pool.values():
        strata[stage(example.moves)].append(example)
    items = []
    for group in strata.values():
        rng.shuffle(group)
        items.extend(("dev", row) for row in group[:128])
        items.extend(
            ("train", row) for row in group[128 : 128 + args.teacher_per_stage]
        )

    teacher = NativeAnalysis(
        args.library, mode=1, depth=20, milliseconds=args.teacher_ms
    )
    print(f"Labeling {len(items):,} examples with the native teacher.", flush=True)
    rows = list(
        launch_queries(items, partial(teacher_row, teacher=teacher, deadline=deadline))
    )
    candidates = oracle_candidates(rows, args.oracle_per_stage, rng)
    print(
        f"Querying the exact solver on {len(candidates):,} training positions.",
        flush=True,
    )
    exact = list(
        launch_queries(
            candidates, partial(label_training, binary=args.solver, deadline=deadline)
        )
    )
    exact_by_moves = {row["moves"]: row for row in exact}
    rows = [exact_by_moves.get(row["moves"], row) for row in rows]
    print(f"Training oracle coverage: {coverage(exact)}", flush=True)
    frozen = list(
        launch_queries(test, partial(solve, binary=args.solver, deadline=deadline))
    )

    args.output.mkdir(parents=True, exist_ok=True)
    with gzip.open(args.output / "training.jsonl.gz", "wt", compresslevel=6) as stream:
        for row in rows:
            stream.write(json.dumps(row, separators=(",", ":")) + "\n")
    save_json(
        {"positions": frozen, "calibration_positions": calibration},
        args.output / "corpus.json",
    )
    save_json(
        {
            "seed": args.seed,
            "games": args.games,
            "teacher_ms": args.teacher_ms,
            "teacher_sha256": hashlib.sha256(args.library.read_bytes()).hexdigest(),
            "oracle_sha256": hashlib.sha256(args.solver.read_bytes()).hexdigest(),
            "oracle_timeouts": ORACLE_TIMEOUTS,
            "teacher_per_stage": args.teacher_per_stage,
            "oracle_per_stage": args.oracle_per_stage,
            "test_per_stage": args.test_per_stage,
            "rows": dict(Counter(row["split"] for row in rows)),
            "train_oracle": coverage(exact),
            "test_oracle": coverage(frozen),
            "seconds": monotonic() - start,
        },
        args.output / "data-report.json",
    )
    print(f"Data ready in {monotonic() - start:.1f}s.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--solver", type=Path, default=ROOT / ".solver/c4solver")
    parser.add_argument("--games", type=int, default=6500)
    parser.add_argument("--teacher-per-stage", type=int, default=24000)
    parser.add_argument("--teacher-ms", type=float, default=5)
    parser.add_argument("--oracle-per-stage", type=int, default=650)
    parser.add_argument("--test-per-stage", type=int, default=120)
    parser.add_argument("--seed", type=int, default=320812)
    parser.add_argument("--budget", type=float, default=1200)
    args = parser.parse_args()
    if args.games < 3000:
        parser.error(
            "At least 3000 games are needed to exclude the prior training boards."
        )
    if min(args.teacher_per_stage, args.oracle_per_stage, args.test_per_stage) < 1:
        parser.error("Position counts must be positive.")
    if not 0 < args.budget < float("inf"):
        parser.error("Budget must be finite and positive.")
    build(args)


if __name__ == "__main__":
    main()
