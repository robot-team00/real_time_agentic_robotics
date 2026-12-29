# More layouts: 0–2, 8–12 (written before the run, 2026-12-29)

> English translation, made on 2026-12-29. The Korean original (in `runs/closedloc-plan-20261228/` on the pod) is the frozen text (its hash was taken before the runs) and has not been changed.

**Run.** Condition "locate" (commit 3cab5ba, settings as in `../plans/locate-rerun-layouts-3-7.md`) on layouts 0, 1, 2, 8, 9, 10, 11, 12, once each, in this order, one at a time. Not started while another simulation is running. The accumulated cost is computed after every episode, and the run stops if it exceeds $10. If it stops, only the finished layouts are reported, and we say so.

**Comparison.** Existing records: stock 0–12 (13), check 0–7 (8). For "locate" on layouts 3–7 the valid second run (`closedloc-20261229T022650Z`) is used.

**Main criterion (the 8 new layouts only).** If the model time to the first grasp is shorter than stock on at least 7 of the 8 and its sum is at most 60 %, the early shortening is taken to show on other layouts too.

**Secondary**
- Total model time against stock: Wilcoxon signed-rank test (two-sided) on the log ratios of the 13 layouts, with the geometric mean of the ratios and a bootstrap 95 % interval. The values of the 8 new ones are also given separately. Five of the values are known already, so we write "fell" only if the sum falls on the 8 new ones too.
- Against check (8 layouts): ratio and interval only.
- Success: as a paired table. The power is too low, so no difference is claimed.
- Also reported: the time after the first grasp, and how often a carried bowl was lost.

**To be stated as limits.** The first pictures of these layouts were used in the offline test of locating. One episode per layout. The records compared with are a day older, so the output tokens per second are given as well.
