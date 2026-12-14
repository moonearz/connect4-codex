# Independent benchmark results

The oracle solved **330 of 360** positions. The benchmark took 119.6 seconds,
including reconstruction of training traces, oracle queries, and evaluation.
The published corpus excludes 66,628 canonical boards from the prior runs.

| Stage | Plies | Solved / sampled |
| --- | ---: | ---: |
| Opening | 6–13 | 90/120 |
| Midgame | 14–27 | 120/120 |
| Endgame | 28–38 | 120/120 |

All 30 unresolved boards were openings. The opening metrics represent the
positions solvable within two seconds. They cannot describe all early boards.

Search depths were calibrated against a 29.8 ms p95 target. The top-three
columns treat tied exact scores as equivalent. Latency includes all boards.

| Stage | Evaluator | Depth | Exact first move | Optimal in top three | Exact ordered top three | Win/draw preserved | Median ms | p95 ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Overall | Depth-five evaluator | 5 | 303/330 | 321/330 | 269/330 | 232/243 | 4.33 | 30.92 |
| Overall | Existing learned evaluator | 4 | 303/330 | 326/330 | 268/330 | 236/243 | 0.61 | 11.20 |
| Overall | Small self-play | 3 | 282/330 | 312/330 | 232/330 | 224/243 | 6.08 | 13.21 |
| Overall | Small self-play + oracle | 3 | 284/330 | 316/330 | 234/330 | 224/243 | 5.79 | 13.66 |
| Overall | Large self-play | 3 | 286/330 | 316/330 | 242/330 | 227/243 | 6.94 | 14.88 |
| Overall | Large self-play + oracle | 3 | 288/330 | 318/330 | 243/330 | 227/243 | 6.94 | 14.45 |
| Opening | Depth-five evaluator | 5 | 70/90 | 84/90 | 48/90 | 53/60 | 18.47 | 41.44 |
| Opening | Existing learned evaluator | 4 | 72/90 | 89/90 | 47/90 | 56/60 | 7.66 | 14.22 |
| Opening | Small self-play | 3 | 58/90 | 77/90 | 32/90 | 47/60 | 10.42 | 14.19 |
| Opening | Small self-play + oracle | 3 | 58/90 | 80/90 | 31/90 | 49/60 | 10.88 | 19.93 |
| Opening | Large self-play | 3 | 60/90 | 82/90 | 37/90 | 50/60 | 11.37 | 15.37 |
| Opening | Large self-play + oracle | 3 | 64/90 | 84/90 | 37/90 | 53/60 | 11.68 | 16.24 |
| Midgame | Depth-five evaluator | 5 | 114/120 | 117/120 | 103/120 | 85/88 | 4.58 | 24.76 |
| Midgame | Existing learned evaluator | 4 | 112/120 | 117/120 | 102/120 | 86/88 | 0.58 | 8.51 |
| Midgame | Small self-play | 3 | 107/120 | 116/120 | 86/120 | 85/88 | 6.22 | 12.75 |
| Midgame | Small self-play + oracle | 3 | 110/120 | 117/120 | 90/120 | 84/88 | 6.31 | 11.07 |
| Midgame | Large self-play | 3 | 107/120 | 115/120 | 92/120 | 83/88 | 7.48 | 15.43 |
| Midgame | Large self-play + oracle | 3 | 107/120 | 115/120 | 91/120 | 81/88 | 7.01 | 13.69 |
| Endgame | Depth-five evaluator | 5 | 119/120 | 120/120 | 118/120 | 94/95 | 0.19 | 1.92 |
| Endgame | Existing learned evaluator | 4 | 119/120 | 120/120 | 119/120 | 94/95 | 0.10 | 0.66 |
| Endgame | Small self-play | 3 | 117/120 | 119/120 | 114/120 | 92/95 | 1.09 | 4.95 |
| Endgame | Small self-play + oracle | 3 | 116/120 | 119/120 | 113/120 | 91/95 | 1.04 | 3.75 |
| Endgame | Large self-play | 3 | 119/120 | 119/120 | 113/120 | 94/95 | 1.39 | 6.03 |
| Endgame | Large self-play + oracle | 3 | 117/120 | 119/120 | 115/120 | 93/95 | 1.72 | 4.71 |

The existing learned evaluator matched the current evaluator in exact first
moves and preserved four more oracle wins or draws. It had the lowest median
and p95 on this run. The current evaluator led exact top-three ranking by
one board. Neither had perfect agreement.

The best neural model was the larger oracle-augmented checkpoint. It matched
288 of 330 exact first moves, including 64 of 90 solved openings. The larger
self-play checkpoint matched 286 and 60 respectively. The same two checkpoints
ranked in the opposite order on the previous small benchmark. Both remain
estimates. This comparison does not establish an improvement from oracle
augmentation across training seeds.

See the [reproduction commands](README.md), [frozen corpus](corpus.json)
and [per-position predictions](results.json).
