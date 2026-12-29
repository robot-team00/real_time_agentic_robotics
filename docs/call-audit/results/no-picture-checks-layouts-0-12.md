# Locate first without picture checks: result (2026-12-29)

The plan (`../plans/no-picture-checks-layouts-0-12.md`), the analysis (`analyse.py`) and the run script were fixed before the run (`frozen.sha256`, all three unchanged). Code: commit `7ce6a42`. 13 episodes of `stack_bowls`, layouts 0-12, Opus 5.6 at effort medium, 2026-12-29 07:58-09:15 UTC. Isaac Sim 6.1 with the unofficial port, RTX 4000 Ada, EPYC 7352, no other simulation running. No technical failure, nothing repeated or left out.

| 13 layouts | stock | locate, picture checks | **state: locate, no picture checks** |
|---|---|---|---|
| success | 11 | 13 | **12** |
| planning calls | 420 | 230 | **185** |
| picture checks | 0 | 300 | **0** |
| cost | $11.71 | $10.72 | **$4.71** |
| model time | 2385 s | 1992 s | **1058 s** |
| model time to the first grasp | 686 s | 190 s | **181 s** |
| output tokens, planning model | 191k | 135k | **96k** |
| robot motion | 198 s | 216 s | 189 s |

## Against stock (the main comparison)

| | ratio of sums | geometric mean [95 %] | lower in | p |
|---|---|---|---|---|
| cost | 0.40 | 0.36 [0.28, 0.49] | 12 of 13 | 0.0005 |
| model time | 0.44 | 0.38 [0.28, 0.51] | 12 of 13 | 0.0007 |
| cost, both succeeded | 0.30 | 0.31 [0.26, 0.37] | 11 of 11 | 0.0010 |
| model time, both succeeded | 0.31 | 0.31 [0.25, 0.39] | 11 of 11 | 0.0010 |

**All three criteria are met for both measures**: p < 0.025, at least 10 successes (12), and lower where both succeeded.

With the layouts averaged by bowl shape (6 shapes): cost 0.30, model time 0.31, lower in 6 of 6, p = 0.031, the smallest value 6 pairs can give.

## Against locate with picture checks (secondary)

Cost 0.44 (geometric mean 0.41 [0.30, 0.57]), model time 0.53 (0.48 [0.35, 0.70]). The estimate from the records had been cost 0.55 and time 0.63 of stock, on the assumption that the agent behaves the same. It did better, because the planning model was also called less often (230 to 185). A likely reason: the checks had stopped 41 sequences, each of which costs a new planning call; the state stopped 4.

## What qualifies this

- **Part of the time is the speed of the API.** It gave 91 output tokens per second here and 80 in the stock runs of the day before. By output tokens alone the ratio is 0.50, not 0.44. Cost does not depend on the speed.
- **Equal success is not shown.** 12, 13 and 11 of 13 cannot be told apart.
- **The one failure is what a picture check might have caught earlier.** Layout 5: bowls slipped or were pushed several times and the episode ran out of steps. Stock failed there too; locate with checks succeeded. Layout 7 also lost a bowl, recovered, and cost more than stock ($0.92 against $0.64; stock gave up there). Both have the 160 mm bowl that gets lost in every condition.
- **One episode per layout, on layouts seen during development.** The confirmation belongs to the new layouts of the joint experiment.
- **It is not the pictures alone.** The limits of the state check and the wording of the instructions changed too (`../plans/no-picture-checks-layouts-0-12.md`).
- The steps "several moves per call" and "locate first" were not separated here.
- The stock agent was allowed 60 planning calls on layouts 3-12, this condition 40. Only stock on layout 5 went beyond 40 (60, failed), and the comparison of layouts where both succeeded leaves it out. No episode here used more than 31.
- Simulated time stands still while the model thinks, so these are sums of model time, not a real-time run.

Files: `runs.txt`, `map.txt`, `analysis.txt` (every layout), `L*.log`.
