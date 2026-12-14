"""Compare a fixed native search configuration on frozen solver positions."""

import argparse
import hashlib
import json
from functools import partial
from math import comb
from pathlib import Path

from connect4.fast_analysis import NativeAnalysis
from connect4.learning import LearningAgent
from connect4.solver import replay
from scripts.neural_holdout import scores_for_top_three, time_lines
from scripts.neural_pilot import ROOT, STAGES, baseline_lines, learned_lines, metrics


def assess(run, corpus):
    predictions = []
    for row in corpus:
        columns, seconds = time_lines(run, replay(row["moves"]))
        predictions.append(
            dict(row, columns=columns, column=columns[0], ms=seconds * 1000)
        )
    groups = {
        stage: [row for row in predictions if row["stage"] == stage] for stage in STAGES
    }
    groups["overall"] = predictions
    return {
        "metrics": {
            name: metrics(group) | scores_for_top_three(group)
            for name, group in groups.items()
        },
        "predictions": [
            {"columns": row["columns"], "ms": row["ms"]} for row in predictions
        ],
    }


def paired(corpus, candidate, baseline, metric):
    improved = regressed = 0
    for row, new, old in zip(corpus, candidate, baseline, strict=True):
        if row["scores"] is None:
            continue
        scores = row["scores"]
        ideal = sorted((x for x in scores if x is not None), reverse=True)

        def correct(record, scores=scores, ideal=ideal):
            columns = record["columns"]
            if metric == "exact_top_move":
                return scores[columns[0]] == ideal[0]
            return [scores[c] for c in columns] == ideal[:3]

        improved += correct(new) and not correct(old)
        regressed += correct(old) and not correct(new)
    discordant = improved + regressed
    probability = sum(comb(discordant, k) for k in range(min(improved, regressed) + 1))
    return {
        "improved": improved,
        "regressed": regressed,
        "two_sided_p": min(1.0, 2 * probability / 2**discordant),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", required=True, type=Path)
    parser.add_argument(
        "--corpus", type=Path, default=ROOT / "experiments/neural-holdout/corpus.json"
    )
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    raw = args.corpus.read_bytes()
    corpus = json.loads(raw)["positions"]
    learned = LearningAgent.load().search.evaluator
    native_config = {"mode": 1, "depth": 20, "milliseconds": 8}
    methods = {
        "depth_five": baseline_lines,
        "learned_depth_four": partial(learned_lines, learned, depth=4),
        "native": NativeAnalysis(args.library, **native_config),
    }
    results = {name: assess(run, corpus) for name, run in methods.items()}
    comparison = {
        name: {
            metric: paired(
                corpus, results["native"]["predictions"], report["predictions"], metric
            )
            for metric in ("exact_top_move", "exact_top_three")
        }
        for name, report in results.items()
        if name != "native"
    }
    report = {
        "corpus_sha256": hashlib.sha256(raw).hexdigest(),
        "library_sha256": hashlib.sha256(args.library.read_bytes()).hexdigest(),
        "native_config": native_config,
        "comparison": comparison,
        "results": results,
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
