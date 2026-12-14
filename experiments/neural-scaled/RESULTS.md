# Larger evaluator results

The run finished in **167.5 seconds** on one CPU thread. It generated
74,992 examples before mirroring. The oracle labeled 576 distinct training
boards, covering 595 examples before mirroring. The test set is frozen from
the earlier pilot. The opening subset has only nine solved boards.

## Oracle coverage

| Stage | Training solved / queried | Frozen test solved / queried |
| --- | ---: | ---: |
| Opening | 96/240 | 9/32 |
| Midgame | 240/240 | 32/32 |
| Endgame | 240/240 | 32/32 |

## Top-three analysis

Search depths were calibrated against the same 40.7 ms p95 target, set by
the current depth-five evaluator on 24 separate calibration boards. Test
latency includes all 96 requests. Exact agreement accepts any move tied for
the best solver score. Win/draw preservation counts positions where the
side to move had a forced win or draw.

| Stage | Evaluator | Depth | Win/draw preserved | Exact top move | Median ms | p95 ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Overall | Depth-five evaluator | 5 | 53/54 | 69/73 | 5.24 | 29.72 |
| Overall | Existing learned evaluator | 5 | 53/54 | 68/73 | 1.35 | 27.34 |
| Overall | Small self-play | 3 | 51/54 | 65/73 | 6.32 | 11.86 |
| Overall | Small self-play + oracle | 3 | 51/54 | 66/73 | 7.01 | 11.83 |
| Overall | Large self-play | 3 | 52/54 | 68/73 | 6.82 | 12.49 |
| Overall | Large self-play + oracle | 3 | 51/54 | 64/73 | 7.39 | 14.16 |
| Opening | Depth-five evaluator | 5 | 4/5 | 5/9 | 20.92 | 33.52 |
| Opening | Existing learned evaluator | 5 | 4/5 | 4/9 | 19.15 | 40.23 |
| Opening | Small self-play | 3 | 4/5 | 5/9 | 10.42 | 12.69 |
| Opening | Small self-play + oracle | 3 | 4/5 | 5/9 | 10.33 | 12.05 |
| Opening | Large self-play | 3 | 4/5 | 6/9 | 10.75 | 13.26 |
| Opening | Large self-play + oracle | 3 | 4/5 | 3/9 | 10.80 | 14.67 |
| Midgame | Depth-five evaluator | 5 | 24/24 | 32/32 | 5.24 | 20.08 |
| Midgame | Existing learned evaluator | 5 | 24/24 | 32/32 | 1.17 | 16.99 |
| Midgame | Small self-play | 3 | 23/24 | 29/32 | 6.75 | 10.17 |
| Midgame | Small self-play + oracle | 3 | 23/24 | 30/32 | 7.92 | 12.39 |
| Midgame | Large self-play | 3 | 24/24 | 31/32 | 6.82 | 12.49 |
| Midgame | Large self-play + oracle | 3 | 23/24 | 30/32 | 8.14 | 13.41 |
| Endgame | Depth-five evaluator | 5 | 25/25 | 32/32 | 0.23 | 2.21 |
| Endgame | Existing learned evaluator | 5 | 25/25 | 32/32 | 0.09 | 0.46 |
| Endgame | Small self-play | 3 | 24/25 | 31/32 | 1.19 | 3.56 |
| Endgame | Small self-play + oracle | 3 | 24/25 | 31/32 | 1.38 | 3.90 |
| Endgame | Large self-play | 3 | 24/25 | 31/32 | 1.37 | 3.54 |
| Endgame | Large self-play + oracle | 3 | 24/25 | 31/32 | 1.58 | 4.39 |

Large self-play gained three exact matches and preserved one additional win
or draw compared with small self-play at the same search depth. It finished
one exact match and one preserved outcome behind depth five, with lower p95
but a higher median. Its p95 was also lower than the calibrated learned
baseline, which preserved one more win or draw and had a lower median.

The larger oracle-augmented arm preserved the same number of wins and draws
as the smaller oracle-augmented arm and lost two exact matches. The study
uses one training seed, sparse oracle training supervision, and a small
solved test set. It does not establish that adding oracle labels harms
quality generally or that the learned differences extend to unsolved openings.

See [reproduction instructions](README.md) and [per-position results](results.json).
