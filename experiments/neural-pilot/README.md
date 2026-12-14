# CPU policy/value pilot

This experiment compares two small PyTorch models on ranked position analysis.
Both models have two shared dense layers of widths 96 and 64, seven policy
logits and a bounded side-to-move value. The search scores each legal root move
with a full alpha-beta window, uses logits to order moves and uses the value at
the depth limit. The returned lines are playable estimates. The solver is the
only source of exact labels.

## Reproduce

From the repository root with Python 3.13 and a C++ compiler:

```bash
python3.13 -m venv .venv
. .venv/bin/activate
# Linux CPU wheel used for the recorded run. On macOS use the normal PyPI wheel.
python -m pip install torch==2.9.1 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -e '.[neural]'
python scripts/setup_solver.py
python scripts/neural_pilot.py --probe
python scripts/neural_pilot.py --historical-split --budget 113 --output /tmp/connect4-neural-rerun
```

The probe measured 0.131 seconds for eight games, 0.925 seconds for six solver
queries (four solved) and 0.050 seconds for 50 optimizer steps. This projected
roughly 7 seconds for 400 games, 61 seconds for up to 396 solver queries and
3 seconds for both fits, plus calibration and benchmarking. The final run
allowed 113 seconds on one CPU thread with a 0.40-second oracle timeout.
Solver coverage near a deadline and depth calibration can vary by machine.
The commands record the actual labels and calibrated depths in `results.json`.

Both runs use seed 12026, 400 games, the same initial weights, 1,200 AdamW steps
and batches of 128. The existing heuristic and learned evaluators supply
depth-two self-play move targets. Random openings and occasional alternative
moves diversify the trajectories. Game outcomes supply value targets.
The augmented run replaces targets for solved training boards with their exact
win/draw/loss and uniform probability over all moves tied for best exact score.
Those positions receive four times the sampling weight. Unresolved positions
retain their self-play targets. Horizontal reflections augment both runs.

The fresh test and calibration sets were selected before training. Membership
uses the canonical board under reflection, so alternate move orders or mirrored
positions cannot cross sets. Previously recorded solver benchmark positions
and their played continuations were excluded by the same board key.
Test positions required at least two legal columns and were sampled at
plies 4–13, 14–27 and 28–38 for opening, midgame and endgame respectively.

The depth-five baseline runs the current uncached analysis. The learned baseline
uses the existing TD evaluator with tactical pruning below the root and ranks
all legal first moves. Search depths are calibrated independently on 24 separate
boards against the depth-five 95th-percentile latency. Calibration starts at
depth two and selects the deepest tested depth within the budget. Timings are per top-three request in
process, including ranking and continuations. Model loading, HTTP and solver
time are excluded. Accuracy uses solved test positions. Latency uses all test
positions, including those the oracle could not solve.

## Try a trained checkpoint

```python
import torch

from connect4.neural import analyze, load_model
from connect4.solver import replay

torch.set_num_threads(1)
model = load_model("experiments/neural-pilot/self_play.pt")
print(analyze(model, replay([3, 2, 3, 2]), depth=3, limit=3))
```

`score` is from the player-to-move perspective. The normal web install does
not load PyTorch or either checkpoint.
