"""Evaluate original and distilled models on a fresh exact-labeled corpus."""

import argparse
import hashlib
import json
from functools import partial
from pathlib import Path

import torch

from connect4.fast_analysis import NativeAnalysis
from connect4.learning import LearningAgent
from connect4.neural import analyze_batched, encode, load_model
from connect4.solver import replay
from scripts.compare_analysis_search import assess, paired
from scripts.neural_holdout import save_json, time_lines
from scripts.neural_pilot import ROOT, baseline_lines, latency, learned_lines


@torch.inference_mode()
def policy_only(model, board):
    logits, _ = model(torch.tensor(encode(board), dtype=torch.float32))
    scores = logits.tolist()
    moves = sorted(board.legal_moves(), key=scores.__getitem__, reverse=True)
    return [{"column": c, "line": (c,), "exact": False} for c in moves[:3]]


def load_neural_runs(checkpoints, calibration, cap):
    models = {
        "prior_large": ROOT / "experiments/neural-scaled/oracle_augmented.pt",
        "distilled_control": checkpoints / "control.pt",
        "distilled_large": checkpoints / "large.pt",
    }
    extra = checkpoints / "extra_large.pt"
    if extra.is_file():
        models["distilled_extra_large"] = extra
    runs, trials, policies = {}, {}, {}
    for name, path in models.items():
        model = load_model(path)
        policies[name] = partial(policy_only, model)
        timings = {}
        for depth in range(1, 5):
            run = partial(analyze_batched, model, depth=depth)
            timings[depth] = latency(
                1000 * time_lines(run, game)[1] for game in calibration
            )
            if timings[depth]["p95_ms"] > cap:
                break
        viable = [depth for depth, timing in timings.items() if timing["p95_ms"] <= cap]
        depth = max(viable, default=1)
        runs[name] = partial(analyze_batched, model, depth=depth)
        trials[name] = {
            "depth": depth,
            "calibration": timings,
            "checkpoint_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
    return runs, trials, policies


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", required=True, type=Path)
    parser.add_argument("--library", required=True, type=Path)
    parser.add_argument("--checkpoints", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    torch.set_num_threads(1)
    raw = args.corpus.read_bytes()
    corpus = json.loads(raw)
    rows = corpus["positions"]
    calibration = [replay(row["moves"]) for row in corpus["calibration_positions"]]
    cap = latency(1000 * time_lines(baseline_lines, board)[1] for board in calibration)[
        "p95_ms"
    ]
    neural, selections, policies = load_neural_runs(args.checkpoints, calibration, cap)
    learner = LearningAgent.load()
    methods = {
        "depth_five": baseline_lines,
        "learned": partial(learned_lines, learner.search.evaluator, depth=4),
        "native": NativeAnalysis(args.library, mode=1, depth=20, milliseconds=8),
        **neural,
    }
    reports = {}
    for name, run in methods.items():
        print(f"Evaluating {name}.", flush=True)
        reports[name] = assess(run, rows)
    policy_reports = {}
    for name, run in policies.items():
        policy_reports[name] = assess(run, rows)["metrics"]
    comparisons = {}
    for candidate in ("distilled_large", "distilled_extra_large"):
        if candidate not in reports:
            continue
        comparisons[candidate] = {}
        for baseline in ("prior_large", "distilled_control", "native"):
            comparisons[candidate][baseline] = {
                metric: paired(
                    rows,
                    reports[candidate]["predictions"],
                    reports[baseline]["predictions"],
                    metric,
                )
                for metric in ("exact_top_move", "exact_top_three")
            }
    save_json(
        {
            "corpus_sha256": hashlib.sha256(raw).hexdigest(),
            "calibration_p95_ms": cap,
            "calibration_positions": len(calibration),
            "selections": selections,
            "paired_comparisons": comparisons,
            "reports": reports,
            "raw_policy_metrics": policy_reports,
        },
        args.output,
    )


if __name__ == "__main__":
    main()
