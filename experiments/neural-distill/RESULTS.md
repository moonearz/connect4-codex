# Distillation and scale results

Data collection took **425.9 seconds** and produced 72,000 training boards
plus 384 validation boards. The exact solver completed 1,645 of 1,950
training queries. The fresh test corpus contains 360 boards, of which 338
have exact labels. Future pilot training excludes this corpus by default.

| Stage | Training oracle solved / queried | Test oracle solved / queried |
| --- | ---: | ---: |
| Opening | 348/650 | 98/120 |
| Midgame | 647/650 | 120/120 |
| Endgame | 650/650 | 120/120 |

## Training

| Model | Parameters | Completed updates | Selected update | Fit time |
| --- | ---: | ---: | ---: | ---: |
| Same-size control | 54,184 | 8,000 | 6,000 | 26.3 s |
| Large | 3,764,744 | 8,000 | 8,000 | 469.9 s |
| Extra-large | 10,760,456 | 8,000 | 8,000 | 1004.1 s |

Data collection and fits took about 32 minutes in total. The 3.8-million-
parameter fit and the 10.8-million-parameter fit used two CPU threads.
Validation alone selected checkpoints. The trainer masked 2,536
candidate child targets in the reflected training records because they
belonged to reserved validation, calibration, test or earlier sets.

## Frozen test results

Neural search horizons were selected using a **39.5 ms p95** calibration
target on 36 separate boards. Latency below includes all 360 test requests.
Exact agreement treats tied oracle scores as equivalent. The 22 unresolved
test positions were all openings.

| Evaluator | Depth | Exact first move | Exact top three | Wins/draws preserved | Median ms | p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Current depth-five analysis | 5 | 313/338 | 277/338 | 244/253 | 6.80 | 38.69 |
| Existing learned evaluator | 4 | 312/338 | 283/338 | 246/253 | 0.87 | 11.97 |
| Compiled learned search | Up to 20 | 327/338 | 306/338 | 248/253 | 0.17 | 8.10 |
| Prior 54k neural model | 3 | 305/338 | 261/338 | 241/253 | 0.78 | 9.02 |
| Distilled 54k control | 3 | 311/338 | 276/338 | 243/253 | 0.74 | 9.38 |
| Distilled 3.8M | 3 | 313/338 | 274/338 | 246/253 | 2.83 | 26.49 |
| Distilled 10.8M | 2 | 311/338 | 267/338 | 243/253 | 6.10 | 16.52 |

| Neural model | Raw policy, exact first | Raw policy, exact first in openings | Search, exact first in openings |
| --- | ---: | ---: | ---: |
| Prior 54k neural model | 143/338 | 52/98 | 74/98 |
| Distilled 54k control | 147/338 | 53/98 | 79/98 |
| Distilled 3.8M | 187/338 | 77/98 | 83/98 |
| Distilled 10.8M | 194/338 | 74/98 | 82/98 |

The 54k control improved on the prior 54k checkpoint at the same
search depth. This supports improving supervision before scaling.
The 3.8M network matched the current analysis on exact first moves with
a lower p95. It delivered the highest exact first-move agreement of the
neural searches, while the 54k control led neural top-three agreement.
Relative to the prior checkpoint, the 3.8M model corrected 20 top-three
misses and introduced seven (paired two-sided p = 0.019, unadjusted).
Its eight additional first-move matches were not significant by the same test.

The 10.8M model had the strongest raw policy overall. Its extra inference
cost restricted search to two plies, and it ranked fewer complete top
threes correctly than either smaller distilled model. The compiled search
led every top-move quality metric and had the lowest median and tail
latency on this corpus. These results cover one training seed and a
limited set of solvable openings. All neural models remain experimental.

See [reproduction commands](README.md) and [per-position results](results.json).
