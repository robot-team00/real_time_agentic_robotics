# Result: more layouts, 0–2 and 8–12 (2026-12-29, once each, all 8 finished, $6.75)

Isaac Sim 6.1 with the unofficial port, RTX 4000 Ada, EPYC 7352, no other simulation (checked before and after every episode). Commit 3cab5ba. Criteria in `../plans/locate-layouts-0-2-and-8-12.md` (fixed before the run). Tables `table_new.txt` and `table_all.txt`, statistics `stats.txt`. Layouts 3–7 come from `closedloc-20261229T022650Z`.

| | New 8: stock / locate | All 13: stock / locate | Layouts 0–7: check / locate |
|---|---|---|---|
| Success | 8/8, 8/8 | 11/13, 13/13 | 7/8, 8/8 |
| To the first grasp (s) | 402 / 112 | 686 / 190 | 476 / 104 |
| After it (s) | 878 / 1155 | 1699 / 1802 | 1057 / 1142 |
| Total model time (s) | 1281 / 1267 | 2385 / 1992 | 1533 / 1247 |
| Geometric mean of the total ratios [95 %] | 0.89 [0.66, 1.21] | 0.78 [0.58, 1.03] | 0.75 [0.57, 1.01] |
| Wilcoxon p (total) | 0.64 | 0.22 | 0.11 |
| Planning calls | 228 / 148 | 420 / 230 | 152 / 137 |

- **The main criterion is met:** the time to the first grasp was lower in all 8 new layouts, 28 % in sum (criterion: at least 7, at most 60 %). Over all 13 it was lower in every one, also 28 %.
- **We do not write that the total model time fell.** The sum over the new 8 is 0.99 times stock, lower in 4 and higher in 4.
- The time of the planning model alone went from 2385 to 1504 s over the 13 layouts (geometric mean 0.57 [0.42, 0.77], p = 0.006; a comparison that was not fixed beforehand). In exchange the picture checks took 488 s (24 % of the total, 310 checks).
- Output tokens per second: stock 80, check 94, locate 90.
- Position error 0–10 mm (24 new bowls), no waiting.

## The time after the first grasp (looked at afterwards)
- Episodes in which a bowl was lost while lifting or carrying (sorted by reading the records): stock 4/13 (layouts 1, 4, 5, 7), check 3/8 (1, 2, 4), locate 5/13 (1, 2, 4, 5, 7). About one in three whatever the condition, and it comes back on the same layouts.
- Layout 8 (locate): with all three bowls stacked, the model tried to correct the tilt of the top one, knocked the stack over and rebuilt it. From step 13 on this took 198 s and 23 calls. Whether going back without the correction would have been a success cannot be checked (the arms never went to the starting pose).
- These 6 episodes hold 1275 of the 1802 s after the first grasp (71 %). The other 7 took 638 s of model time in all; stock took 1002 s on the same layouts (picked after seeing the results, so not used as an effect).
- The automatic count of `slips.py` (31 events) is not used as a number of drops. It mixes in jaws that slipped off while being pushed on, and thin rims that read as closed jaws. For the same reason its hint that "a tilted hand loses fewer bowls" is no evidence.
- (Corrected 2026-12-29: the detailed analysis of the dropped bowls is in `../results/checks-and-drops.md`. Only bowls 160 mm wide were dropped.)
- For the same reason the state check gave a false alarm and stopped the plan on layout 0 (step 5) and layout 8 (step 10).

Limits: one episode per layout. The records compared with are a day older. The first pictures of these layouts were used in the offline test of locating.

**Added by the review of 2026-12-29.** (1) The 310 checks include 10 that the state decided without a call; 300 were picture checks. (2) "No waiting" is by the wall clock, and the simulator runs slower than real time. The opening move lasts 0.76 s, the small call 1.5–2.3 s: in real time the robot would wait about 1.1 s per episode.
