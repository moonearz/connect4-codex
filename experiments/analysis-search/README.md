# Native analysis search experiment

This experiment gives the existing learned evaluator more search within a
fixed response budget. It compiles a standalone C++20 bitboard search with
alpha-beta pruning, a table for positions reached by multiple move orders,
and tactical extensions for forced replies. Every legal first move is scored
with a full search window. The search returns the last complete ranking when
the time check stops a deeper pass. The 8 ms budget is checked periodically
and excludes Python overhead. Returned lines are estimates, even when the
search finds a forced win.

The native learned evaluator uses the existing TD model weights and the same
features without its final tanh. The monotone transform does not change search
comparisons. The Python wrapper uses ctypes. The experiment does not link
against Pascal Pons's solver, read any oracle labels during analysis, or run
through the web app.

## Reproduce

From the repository root, with Python 3.13, the optional neural benchmark
dependencies, and a C++20 compiler:

```bash
g++ -std=c++20 -O3 -shared -fPIC -Wall -Wextra -Werror \
  experiments/analysis-search/search.cpp -o /tmp/connect4-analysis-search.so
python -m scripts.compare_analysis_search \
  --library /tmp/connect4-analysis-search.so --output /tmp/connect4-analysis-search.json
```

The recorded run used GCC 14.2.0. The benchmark records binary and corpus
hashes. Deeper passes can finish or time out on different positions depending
on the machine. The compiled evaluator itself needs no PyTorch. The benchmark
reuses helpers from the earlier neural experiments.

The pilot's 73 solved positions were used to compare three scoring variants
and search budgets. The selected configuration uses the learned scoring
variant, a maximum depth of 20 and an 8 ms budget. It matched 73 of 73 first
moves and 71 of 73 full top-three rankings in its development measurement.
That configuration was frozen before running on the 360-position holdout.

## Holdout results

Only 330 of the 360 boards have exact labels. Latency uses all 360. Exact
top-three agreement compares the sequence of oracle scores for the ranked
columns, allowing ties. The oracle does not participate in timed requests.

| Evaluator | Exact first move | Exact top three | Win/draw preserved | Median ms | p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Depth five | 303/330 | 269/330 | 232/243 | 4.77 | 33.28 |
| Learned depth four | 303/330 | 268/330 | 236/243 | 0.62 | 12.43 |
| Native learned search | 315/330 | 290/330 | 238/243 | 0.12 | 8.07 |

Compared with learned depth four, native search corrected 18 first-move
misses while introducing six, for a paired exact McNemar p-value of 0.023.
It corrected 28 top-three misses while introducing six (p = 0.00020).
These are paired comparisons on this benchmark. The corpus includes related
positions and excludes openings that the oracle could not solve within budget.

| Stage | Native exact first move | Native exact top three | Learned depth-four exact first move |
| --- | ---: | ---: | ---: |
| Opening | 80/90 | 56/90 | 72/90 |
| Midgame | 115/120 | 114/120 | 112/120 |
| Endgame | 120/120 | 120/120 | 119/120 |

One opening metric moved in the other direction. The native top three
contained an optimal move on 87 of 90 solved openings versus 89 of 90
for learned depth four. Across all solved positions, those counts were
327 of 330 versus 326 of 330. Neither evaluator guarantees exact rankings
on new positions.

See [per-position results](results.json) and the
[independent corpus](../neural-holdout/README.md).
