# Independent analysis benchmark

This is a fresh test of the existing evaluators and all four neural
checkpoints. The 360 test positions use seed 78133 and have 120 positions per
stage. Positions are sampled from uniformly random legal move sequences, with
target plies spread across 6–13, 14–27 and 28–38. Every position has at least
two legal moves. The earliest five plies and complete games are outside this
benchmark.

Before sampling, the script reconstructs the games from both training runs
and excludes all boards in those traces. It also excludes their oracle queries,
test and calibration boards, and the previous solver benchmark traces.
Board identity ignores move order and groups mirrored positions. A separate
36-position calibration set is drawn with seed 78134 and is disjoint from the
test set. Training commands reserve both sets by default. Keep these positions
out of training and use a fresh holdout when making further model choices
based on this report.

The exact solver gets up to 2 seconds per opening, 0.6 seconds per midgame and
0.4 seconds per endgame query, with two simultaneous solver processes.
`corpus.json` records the sample, oracle scores and query durations. Timed-out
positions remain part of the sample and are included in latency measurements.
Move-quality metrics only use positions with exact scores.

The analysis benchmark runs on one CPU thread and calibrates the search
depths against the depth-five evaluator's p95 on the separate calibration set.
Top-three ordering compares the sequence of exact scores for the returned
moves against the oracle's best three scores, treating tied moves as
equivalent. This measures ranking fidelity on sampled positions. It does
not establish exact scores or optimality on unseen positions.

## Reproduce

Use the Python and PyTorch setup from the [neural pilot](../neural-pilot/README.md).
To rerun only evaluation with identical labels, run from the repository root:

```bash
python -m scripts.neural_holdout \
  --corpus experiments/neural-holdout/corpus.json --output /tmp/connect4-holdout-eval
```

To regenerate the seed-selected corpus and query the solver again, ensure the
optional solver is built and run:

```bash
python -m scripts.neural_holdout --seed 78133 --count 120 --budget 300 \
  --output /tmp/connect4-holdout-new
```

Exact outcomes are deterministic on completed queries. Which queries time out
can vary by machine, so use the frozen file for comparisons.
