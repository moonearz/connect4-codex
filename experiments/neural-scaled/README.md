# Larger neural evaluator

This run scales the earlier [CPU pilot](../neural-pilot/README.md) from
14,888 to 54,184 parameters. The larger network has shared hidden layers of
widths 192, 128 and 96. It trains for 5,000 steps on 3,000 self-play games,
with and without oracle labels. Both arms use the same initialization and seed.
The run scales the model, training data and training steps together, so a
difference from the pilot cannot be attributed to model size alone.

Follow the CPU pilot setup, then run from the repo root:

```bash
python scripts/neural_pilot.py \
  --historical-split --games 3000 --labels-per-stage 240 --steps 5000 --widths 192 128 96 \
  --reference experiments/neural-pilot --output /tmp/connect4-neural-scaled \
  --budget 300
```

The run reuses the pilot's 96 held-out boards and their recorded exact labels,
including the original unresolved positions. It excludes those boards and
their reflections from training. It recalibrates both old checkpoints, both
new checkpoints and the existing evaluators on the same machine. Test
agreement is measured on the 73 positions with known oracle scores. The
frozen set makes this a paired comparison against the pilot, rather than
an independent replication.

The original probe projected about 50 seconds of self-play and 111 seconds
for up to 720 training oracle queries at the measured average query cost,
plus fitting and evaluation. The oracle timeout remains 0.40 seconds per
query. The full experiment has a 300-second budget on one CPU thread.

Load either checkpoint with `connect4.neural.load_model`. It also supports
the original checkpoints. All neural analysis lines are estimates.
