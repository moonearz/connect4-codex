"""Run the CPU-only Connect Four policy/value pilot (requires PyTorch)."""

import argparse
import json
import math
import platform
import random
import statistics
from collections import Counter
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from time import monotonic, perf_counter

import torch
from torch.nn import functional as F

from connect4.agents import evaluate
from connect4.analysis import DEPTH, analyze_position, rank_moves
from connect4.engine import COLS, ROWS, Game
from connect4.learning import LearningAgent
from connect4.neural import DEFAULT_WIDTHS, PolicyValue, analyze, encode, load_model
from connect4.solver import ExactSolver, SolverTimeout, outcome, replay
from connect4.tactics import tactical_moves

ROOT = Path(__file__).resolve().parents[1]
STAGES = {"opening": (0, 13), "midgame": (14, 27), "endgame": (28, 41)}


def stage(moves):
    return next(name for name, (lo, hi) in STAGES.items() if lo <= len(moves) <= hi)


def mirror(bits):
    column_bits = (1 << ROWS) - 1
    return sum(
        ((bits >> (c * (ROWS + 1))) & column_bits) << ((COLS - 1 - c) * (ROWS + 1))
        for c in range(COLS)
    )


def board_key(game):
    """Group move-order transpositions and horizontal reflections."""
    return min(game.bits, tuple(map(mirror, game.bits)))


def held_out_keys():
    def traces(obj):
        if isinstance(obj, list):
            for value in obj:
                yield from traces(value)
        elif isinstance(obj, dict):
            for key, value in obj.items():
                if key in {"moves", "played_moves"} and isinstance(value, list):
                    if all(type(move) is int for move in value):
                        yield value
                else:
                    yield from traces(value)

    keys = set()
    for path in sorted((ROOT / "experiments").glob("solver*/results.json")):
        for moves in traces(json.loads(path.read_text())):
            game = Game()
            for move in moves:
                game = game.play(move)
                keys.add(board_key(game))
    return keys


@dataclass
class Example:
    moves: tuple
    game: Game
    policy: tuple
    value: int


def self_play(rng, teachers):
    history, moves, game = [], [], Game()
    opening_length = rng.randint(2, 9)
    # Rotate between existing heuristic alpha-beta and learned alpha-beta.
    seats = rng.choices(teachers, k=2)
    while not game.terminal:
        ranking = rank_moves(game, 2, seats[game.turn])
        best = ranking[0][0]
        choices = tuple(line[0] for score, line in ranking if score == best)
        history.append((tuple(moves), game, choices))
        if len(moves) < opening_length:
            column = rng.choice(game.legal_moves())
        elif rng.random() < 0.18:
            column = rng.choice(ranking[:3])[1][0]
        else:
            column = rng.choice(choices)
        moves.append(column)
        game = game.play(column)
    return [
        Example(moves, position, choices, reward(game.winner, position.turn))
        for moves, position, choices in history
    ]


def reward(winner, turn):
    return 0 if winner is None else (1 if winner == turn else -1)


def sample_positions(rng, count, excluded):
    selected = []
    for name, (lo, hi) in STAGES.items():
        # Skip the nearly identical first moves. Leave at least four spaces
        # at the end so sampling positions with meaningful choices terminates.
        lo, hi = max(4, lo), min(38, hi)
        for index in range(count):
            target = lo + index * (hi - lo + 1) // count
            for _ in range(5000):
                game, moves = Game(), []
                while len(moves) < target and not game.terminal:
                    move = rng.choice(game.legal_moves())
                    moves.append(move)
                    game = game.play(move)
                key = board_key(game)
                if (
                    not game.terminal
                    and len(game.legal_moves()) >= 2
                    and key not in excluded
                ):
                    excluded.add(key)
                    selected.append((name, tuple(moves)))
                    break
            else:
                raise RuntimeError(f"Could not sample a distinct {name} board.")
    return selected


def oracle_queries(solver, positions, timeout, deadline):
    rows = []
    for name, moves in positions:
        remaining = deadline - monotonic()
        if remaining <= 0:
            break
        solver.timeout = min(timeout, remaining)
        try:
            scores = solver.analyze(moves).scores
        except SolverTimeout:
            scores = None
        rows.append({"stage": name, "moves": moves, "scores": scores})
    return rows


def coverage(rows):
    return {
        name: {
            "attempted": sum(row["stage"] == name for row in rows),
            "solved": sum(
                row["stage"] == name and row["scores"] is not None for row in rows
            ),
        }
        for name in STAGES
    }


def training_tensors(samples, labels):
    inputs, masks, policies, values, weights = [], [], [], [], []
    for example in samples:
        moves, game = example.moves, example.game
        choices, value, weight = example.policy, example.value, 1
        if moves in labels:
            scores = labels[moves]
            best_score = max(score for score in scores if score is not None)
            choices = tuple(c for c, score in enumerate(scores) if score == best_score)
            value, weight = outcome(best_score), 4

        encoded = encode(game)
        mask = [c in game.legal_moves() for c in range(COLS)]
        policy = [1 / len(choices) if c in choices else 0.0 for c in range(COLS)]
        inputs.extend(
            [
                encoded,
                [
                    value
                    for i in range(0, len(encoded), COLS)
                    for value in reversed(encoded[i : i + COLS])
                ],
            ]
        )
        masks.extend([mask, mask[::-1]])
        policies.extend([policy, policy[::-1]])
        values.extend([value, value])
        weights.extend([weight, weight])
    return (
        torch.tensor(inputs, dtype=torch.float32),
        torch.tensor(masks, dtype=torch.bool),
        torch.tensor(policies, dtype=torch.float32),
        torch.tensor(values, dtype=torch.float32),
        torch.tensor(weights, dtype=torch.float32),
    )


def train(samples, labels, seed, steps, deadline, widths=DEFAULT_WIDTHS):
    torch.manual_seed(seed)
    model = PolicyValue(widths)
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.002)
    boards, masks, policies, values, weights = training_tensors(samples, labels)
    generator = torch.Generator().manual_seed(seed)
    batches = torch.multinomial(
        weights, steps * 128, replacement=True, generator=generator
    )
    start = perf_counter()
    for batch in batches.view(-1, 128):
        if monotonic() >= deadline:
            raise TimeoutError("Pilot budget expired during training.")
        logits, value = model(boards[batch])
        logits = logits.masked_fill(~masks[batch], -1e9)
        loss = F.cross_entropy(logits, policies[batch]) + F.mse_loss(
            value, values[batch]
        )
        optimizer.zero_grad()
        loss.backward()
        optimizer.step()
    return model.eval(), {
        "batch_seconds": perf_counter() - start,
        "last_loss": loss.item(),
    }


def measure(run, boards):
    result = []
    for board in boards:
        start = perf_counter()
        column = run(board)[0]["column"]
        result.append((column, 1000 * (perf_counter() - start)))
    return result


def learned_lines(learner, game, depth):
    return [
        {"column": line[0], "line": line, "score": score}
        for score, line in rank_moves(game, depth, learner, tactical_moves)[:3]
    ]


def baseline_lines(game):
    return analyze_position.__wrapped__(game)[:3]


def latency(samples):
    times = sorted(samples)
    return {
        "median_ms": statistics.median(times),
        "p95_ms": times[math.ceil(0.95 * len(times)) - 1],
    }


def calibrate(factory, boards, budget_ms, deadline):
    trials = {}
    for depth in range(2, 7):
        if monotonic() >= deadline:
            raise TimeoutError("Pilot budget expired during calibration.")
        timing = latency(ms for _, ms in measure(factory(depth), boards))
        trials[depth] = timing
        if timing["p95_ms"] > budget_ms:
            break
    suitable = [
        depth for depth, timing in trials.items() if timing["p95_ms"] <= budget_ms
    ]
    depth = max(suitable, default=min(trials))
    return depth, trials


def metrics(rows):
    times = [row["ms"] for row in rows]
    solved = [row for row in rows if row["scores"] is not None]
    opportunities = preserved = matches = informative = informative_preserved = 0
    for row in solved:
        scores = [score for score in row["scores"] if score is not None]
        best = max(scores)
        chosen = row["scores"][row["column"]]
        matches += chosen == best
        if best >= 0:
            opportunities += 1
            preserved += outcome(chosen) == outcome(best)
        if any(outcome(score) != outcome(best) for score in scores):
            informative += 1
            informative_preserved += outcome(chosen) == outcome(best)
    return {
        "solved": len(solved),
        "win_draw_preserved": [preserved, opportunities],
        "informative_outcome_preserved": [informative_preserved, informative],
        "exact_top_move": [matches, len(solved)],
        **(latency(times) if times else {"median_ms": None, "p95_ms": None}),
    }


def timed_probe(args, solver, teachers):
    rng = random.Random(args.seed)
    start = perf_counter()
    samples = [example for _ in range(8) for example in self_play(rng, teachers)]
    game_seconds = perf_counter() - start
    positions = sample_positions(rng, 2, set())
    start = perf_counter()
    rows = oracle_queries(solver, positions, args.timeout, monotonic() + 10)
    solver_seconds = perf_counter() - start
    _, fit = train(samples, {}, args.seed, 50, monotonic() + 10)
    return {
        "games": 8,
        "game_seconds": game_seconds,
        "oracle_seconds": solver_seconds,
        "oracle_coverage": coverage(rows),
        "batches": 50,
        "batch_seconds": fit["batch_seconds"],
    }


def frozen_test(path, excluded):
    rows = json.loads(path.read_text())["test_labels"]
    for row in rows:
        game = replay(row["moves"])
        key = board_key(game)
        if game.terminal or key in excluded or stage(row["moves"]) != row["stage"]:
            raise ValueError("Frozen test contains an invalid or overlapping position.")
        excluded.add(key)
    return rows


def independent_keys(path):
    if not path.is_file():
        return set()
    corpus = json.loads(path.read_text())
    return {
        board_key(replay(row["moves"]))
        for group in ("positions", "calibration_positions")
        for row in corpus[group]
    }


def experiment(args, solver, teachers, deadline):
    excluded = held_out_keys()
    if not args.historical_split:
        for folder in ("neural-holdout", "neural-distill"):
            path = ROOT / "experiments" / folder / "corpus.json"
            excluded.update(independent_keys(path))
    rng = random.Random(args.seed)
    test_rows = (
        frozen_test(args.reference / "results.json", excluded)
        if args.reference
        else None
    )
    if test_rows is None:
        test = sample_positions(
            random.Random(args.seed + 1), args.test_per_stage, excluded
        )
    calibration = sample_positions(random.Random(args.seed + 2), 8, excluded)
    samples = []
    for _ in range(args.games):
        if monotonic() >= deadline:
            raise TimeoutError("Pilot budget expired during self-play.")
        samples.extend(
            sample
            for sample in self_play(rng, teachers)
            if board_key(sample.game) not in excluded
        )

    print(f"Generated {len(samples):,} training examples.", flush=True)
    # Label one observed orientation/order per board group, then propagate its
    # scores to every training occurrence with the appropriate reflection.
    pool = {board_key(sample.game): sample for sample in samples}
    strata = {
        name: [sample.moves for sample in pool.values() if stage(sample.moves) == name]
        for name in STAGES
    }
    attempts = []
    for name, moves in strata.items():
        attempts.extend(
            (name, item)
            for item in rng.sample(moves, min(len(moves), args.labels_per_stage))
        )
    rng.shuffle(attempts)
    if test_rows is None:
        test_rows = oracle_queries(solver, test, args.timeout, deadline - 30)
        if len(test_rows) != len(test):
            raise TimeoutError("Pilot budget could not cover the full test corpus.")
    train_rows = oracle_queries(solver, attempts, args.timeout, deadline - 25)

    print(f"Oracle coverage: {coverage(train_rows)}", flush=True)
    canonical_labels = {}
    for row in train_rows:
        if row["scores"] is not None:
            game = replay(row["moves"])
            key = board_key(game)
            canonical_labels[key] = (
                row["scores"] if game.bits == key else row["scores"][::-1]
            )
    labels = {}
    for sample in samples:
        key = board_key(sample.game)
        if key in canonical_labels:
            scores = canonical_labels[key]
            labels[sample.moves] = scores if sample.game.bits == key else scores[::-1]

    args.output.mkdir(parents=True, exist_ok=True)
    models, training = {}, {}
    for name, targets in (("self_play", {}), ("oracle_augmented", labels)):
        if name == "oracle_augmented" and not targets:
            raise RuntimeError("No oracle labels resolved for the augmentation arm.")
        model, training[name] = train(
            samples, targets, args.seed, args.steps, deadline, args.widths
        )
        path = args.output / f"{name}.pt"
        torch.save({"widths": model.widths, "weights": model.state_dict()}, path)
        models[name] = load_model(path)
        print(f"Trained {name} in {training[name]['batch_seconds']:.1f}s.", flush=True)

    if args.reference:
        for name in ("self_play", "oracle_augmented"):
            models[f"pilot_{name}"] = load_model(args.reference / f"{name}.pt")

    calibration_boards = [replay(moves) for _, moves in calibration]
    baseline_timing = latency(
        ms for _, ms in measure(baseline_lines, calibration_boards)
    )
    budget = baseline_timing["p95_ms"]
    factories = {
        "learned": lambda depth: partial(learned_lines, teachers[1], depth=depth),
        **{name: partial(neural_runner, model) for name, model in models.items()},
    }
    test_boards = [replay(row["moves"]) for row in test_rows]
    reports = {}
    for name in ("depth_five", *factories):
        if monotonic() >= deadline:
            raise TimeoutError("Pilot budget expired during evaluation.")
        if name == "depth_five":
            depth, trials, run = DEPTH, {DEPTH: baseline_timing}, baseline_lines
        else:
            factory = factories[name]
            depth, trials = calibrate(factory, calibration_boards, budget, deadline)
            run = factory(depth)
        predictions = [
            dict(row, column=column, ms=ms)
            for row, (column, ms) in zip(
                test_rows, measure(run, test_boards), strict=True
            )
        ]
        reports[name] = {
            "depth": depth,
            "calibration_ms": trials,
            "overall": metrics(predictions),
            **{
                name: metrics([row for row in predictions if row["stage"] == name])
                for name in STAGES
            },
            "predictions": [
                {"column": row["column"], "ms": row["ms"]} for row in predictions
            ],
        }
    return {
        "training": training,
        "parameters": {
            name: sum(param.numel() for param in model.parameters())
            for name, model in models.items()
        },
        "training_examples": len(samples),
        "training_unique_by_stage": dict(
            Counter(stage(sample.moves) for sample in pool.values())
        ),
        "oracle_supervised_examples": sum(sample.moves in labels for sample in samples),
        "train_coverage": coverage(train_rows),
        "test_coverage": coverage(test_rows),
        "train_labels": train_rows,
        "test_labels": test_rows,
        "calibration_positions": calibration,
        "calibration_budget_ms": budget,
        "reports": reports,
    }


def neural_runner(model, depth):
    return partial(analyze, model, depth=depth)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", action="store_true")
    parser.add_argument(
        "--historical-split",
        action="store_true",
        help="Reproduce a run recorded before the independent holdout was added.",
    )
    parser.add_argument("--solver", type=Path, default=ROOT / ".solver/c4solver")
    parser.add_argument(
        "--output", type=Path, default=ROOT / "experiments/neural-pilot"
    )
    parser.add_argument("--widths", type=int, nargs="+", default=DEFAULT_WIDTHS)
    parser.add_argument(
        "--reference",
        type=Path,
        help="Reuse a prior test set and benchmark its checkpoints.",
    )
    parser.add_argument("--seed", type=int, default=12026)
    parser.add_argument("--games", type=int, default=400)
    parser.add_argument("--labels-per-stage", type=int, default=100)
    parser.add_argument("--test-per-stage", type=int, default=32)
    parser.add_argument("--steps", type=int, default=1200)
    parser.add_argument("--timeout", type=float, default=0.40)
    parser.add_argument("--budget", type=float, default=180)
    args = parser.parse_args()
    if min(args.games, args.labels_per_stage, args.test_per_stage, args.steps) < 1:
        parser.error("Game, label, test and training counts must be positive.")
    if any(width < 1 for width in args.widths):
        parser.error("Layer widths must be positive.")
    if args.reference and args.reference.resolve() == args.output.resolve():
        parser.error("Output and reference directories must differ.")
    if not math.isfinite(args.budget) or args.budget <= 30:
        parser.error(
            "Set a finite budget greater than the 30-second evaluation reserve."
        )
    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    solver = ExactSolver(args.solver, timeout=args.timeout)
    learner = LearningAgent.load()
    teachers = (evaluate, lambda game: 1000 * learner.value(game))
    start = monotonic()
    if args.probe:
        print(json.dumps(timed_probe(args, solver, teachers), indent=2))
        return
    report = experiment(args, solver, teachers, start + args.budget)
    report["args"] = vars(args) | {
        "solver": args.solver.name,
        "output": args.output.name,
        "reference": args.reference.name if args.reference else None,
    }
    report["environment"] = {
        "python": platform.python_version(),
        "torch": torch.__version__,
        "threads": 1,
    }
    report["solver"] = solver.provenance()
    report["wall_seconds"] = monotonic() - start
    path = args.output / "results.json"
    path.write_text(json.dumps(report, indent=2) + "\n")
    print(f"Pilot finished in {report['wall_seconds']:.1f}s. Results: {path}")


if __name__ == "__main__":
    main()
