# Distilled policy/value models

This experiment compares three networks using the same records, target losses
and holdout. The control uses the earlier 54,184-parameter architecture. The
larger model uses 1,024, 1,024, 1,024, 1,024 and 512 hidden units, a total of
3,764,744 parameters. The extra-large model uses five 1,536-unit layers and
a 768-unit layer, totaling 10,760,456 parameters. All three predict a legal
move policy and a side-to-move value, and remain experimental.

## Supervision

Board candidates come from 6,500 generated games. The native teacher returns
an estimate for every legal move within a 5 ms search budget. The offline
oracle labels a separate sample, up to 650 queries per stage. Up to half the
queries at each stage target disagreements between the native and shallow
teachers. The rest are sampled from remaining positions. An exact label
replaces the native scores for that row. Timeouts retain the estimates.

Training combines a soft policy target with a pairwise ranking loss. Exact
labels preserve ties and distinguish wins, draws and losses. Within the same
outcome, a higher oracle score is preferred. The value head learns both the
best move value at the root and the negated value for a sampled legal child.
Exact-labeled positions get five times the sampling weight. All models use
horizontal reflections, a separate validation split, and the same AdamW
settings, seed, batch size and number of scheduled updates. The extra-large
fit uses the fused implementation of AdamW. Validation regret and value
error select the checkpoint without reading the exact test labels.

The new corpus is sampled outside all source games, earlier solver
benchmarks, earlier neural tests, and their calibration positions. Board
identity groups reflections and transpositions. The trainer also masks
auxiliary child targets on reserved boards, so a held-out root cannot appear
as a supervised child. Test and calibration boards are distinct.

## Reproduce

From the repository root with Python 3.13, the optional PyTorch CPU setup
described in the [first pilot](../neural-pilot/README.md), and the optional
solver built:

```bash
g++ -std=c++20 -O3 -shared -fPIC -Wall -Wextra -Werror \
  experiments/analysis-search/search.cpp -o /tmp/connect4-analysis-search.so

python -m scripts.neural_distill_data --library /tmp/connect4-analysis-search.so \
  --output /tmp/connect4-distill-data

python -m scripts.train_neural_distill --probe
python -m scripts.train_neural_distill --data /tmp/connect4-distill-data/training.jsonl.gz \
  --corpus /tmp/connect4-distill-data/corpus.json \
  --output /tmp/connect4-distill-run --steps 8000

python -m scripts.train_neural_distill --data /tmp/connect4-distill-data/training.jsonl.gz \
  --corpus /tmp/connect4-distill-data/corpus.json \
  --output /tmp/connect4-distill-xl --models extra_large --steps 8000 --budget 5400
cp /tmp/connect4-distill-xl/extra_large.pt /tmp/connect4-distill-run/

python -m scripts.benchmark_neural_distill --library /tmp/connect4-analysis-search.so \
  --checkpoints /tmp/connect4-distill-run \
  --corpus /tmp/connect4-distill-data/corpus.json \
  --output /tmp/connect4-distill-results.json
```

Use the supplied training archive and frozen corpus to rerun against
identical labels. Regenerating data can change which oracle queries time out
and how many native search passes complete. The default wall budgets are
20 minutes for data collection and 70 minutes for training. The recorded CPU
probe took 0.14 seconds for 40 control batches and 4.16 seconds for 40 large
batches during data collection. It projected about 14 minutes of large
training for 8,000 steps, plus validation and checkpointing.

The benchmark batches neural leaf evaluations by position. All models score
every legal first move and return playable continuations. Timing includes
this work but excludes model loading, HTTP, and oracle labeling. Separate
calibration boards choose the deepest tested neural horizon within the
depth-five evaluator's p95 latency budget. Neural scores remain estimates.
