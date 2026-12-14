# Pilot results

The recorded run finished in **66.7 seconds** on one CPU thread. It produced
9,685 self-play examples before mirroring. The solver labeled 232 distinct
training boards, covering 235 examples before mirroring. The two checkpoints
produce estimates and the web analysis continues to use its existing evaluator.

## Oracle coverage

| Stage | Training solved / queried | Test solved / queried |
| --- | ---: | ---: |
| Opening | 32/100 | 9/32 |
| Midgame | 100/100 | 32/32 |
| Endgame | 100/100 | 32/32 |

The 0.40-second queries resolved 73 of 96 test boards. The nine solved
openings are too few and too selected by runtime for an opening-strength
conclusion. The empty board was outside the tested opening range.

## Top-three analysis

Depths were selected on a separate calibration set against a 37.7 ms
95th-percentile target. A top move agrees if its exact score ties for best.
Win/draw preservation is measured where the side to move can force a
win or draw. Timings in milliseconds include ranking and continuations.

| Stage | Evaluator | Depth | Win/draw preserved | Exact top move | Median ms | p95 ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Overall | Depth-five evaluator | 5 | 53/54 | 69/73 | 5.49 | 30.87 |
| Overall | Existing learned evaluator | 4 | 53/54 | 69/73 | 0.75 | 11.55 |
| Overall | Neural self-play | 3 | 51/54 | 65/73 | 8.66 | 16.05 |
| Overall | Neural + oracle | 3 | 51/54 | 66/73 | 6.80 | 19.04 |
| Opening | Depth-five evaluator | 5 | 4/5 | 5/9 | 20.01 | 38.44 |
| Opening | Existing learned evaluator | 4 | 4/5 | 5/9 | 8.50 | 14.80 |
| Opening | Neural self-play | 3 | 4/5 | 5/9 | 13.67 | 21.10 |
| Opening | Neural + oracle | 3 | 4/5 | 5/9 | 12.03 | 20.92 |
| Midgame | Depth-five evaluator | 5 | 24/24 | 32/32 | 5.49 | 40.07 |
| Midgame | Existing learned evaluator | 4 | 24/24 | 32/32 | 0.52 | 7.90 |
| Midgame | Neural self-play | 3 | 23/24 | 29/32 | 8.87 | 12.31 |
| Midgame | Neural + oracle | 3 | 23/24 | 30/32 | 6.88 | 14.93 |
| Endgame | Depth-five evaluator | 5 | 25/25 | 32/32 | 0.27 | 2.59 |
| Endgame | Existing learned evaluator | 4 | 25/25 | 32/32 | 0.10 | 0.51 |
| Endgame | Neural self-play | 3 | 24/25 | 31/32 | 1.98 | 9.02 |
| Endgame | Neural + oracle | 3 | 24/25 | 31/32 | 1.29 | 6.24 |

The learned evaluator matched depth five on the measured quality metrics
and was faster than both neural models at the median and the 95th percentile.
Adding oracle labels improved exact agreement by one position versus
self-play alone, with no change in win/draw preservation. This is a single
seed pilot and does not establish a general improvement from augmentation.

See [the reproducibility instructions](README.md) and [per-position results](results.json).
