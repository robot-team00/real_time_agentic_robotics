# Does the distance between hand and bowl centre cause the drops? (written before the run, 2026-12-29)

> English translation, made on 2026-12-29. The Korean original (in `runs/distance-20261229T050807Z/` on the pod) is the frozen text (its hash was taken before the runs) and has not been changed.

**Question.** A hint found after seeing the earlier trial (`runs/grasp-20261229T041539Z`): with the hand 74 mm from the bowl's centre 1/14 were dropped, at 78 mm 3/13, at 82 mm 6/13. It is one of about ten things looked at, so it has to be checked with new data.

**Method.** No model, $0 of API. `tools/grasp_trials.py --design distance`. The same 10 large bowls (layouts 1, 2, 4, 5, 7), and for each bowl the eight combinations of distance 74/82 mm x angle 0/35 degrees x place on the rim +8/-8 degrees once, 8 rounds, 80 grasps. The hand height is fixed at z 0.808, which the model used most. No condition of the earlier trial (z 0.803, 0.812, place 0 degrees) is repeated. For every bowl, distance, angle and place come equally often first and second in the episode. The moves and the definition of a drop are those of the earlier trial.

**Main test.** 40 pairs of 82 mm and 74 mm with the same bowl, angle and place. The four pairs of one bowl are not independent, so we use an exact test (two-sided) that flips the signs of the 10 sums of differences by bowl in all ways. If p < 0.05 and 82 mm drops more, we write "the distance is a cause". Otherwise we do not. The data of the earlier trial are not pooled.

**Secondary (not used for a verdict).** Sign test on the pairs, results by angle, the difference between the angles. The values recomputed without the grasps in which the first bowl touched the second, found from the pictures.

**Procedure.** Round 0 is used to check that the hand reaches the new places (±8 degrees). If the moves have to be changed, round 0 is thrown away and run again, and we say so. The number of rounds is not changed while looking at results: the verdict comes after all 80.

**To be stated as limits.** Only 10 bowls of two kinds (7, 8). The result is about the simulator's contact model. Even if the cause is confirmed, whether telling the model really reduces the drops has to be tested separately.
