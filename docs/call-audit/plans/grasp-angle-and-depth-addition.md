# Addition to the plan (written after seeing round 0 and before running rounds 1–3, 2026-12-29)

> English translation, made on 2026-12-29. The Korean original (in `runs/grasp-20261229T041539Z/` on the pod) is the frozen text (its hash was taken before the runs) and has not been changed.

1. **Order corrected.** In the first schedule all 40 grasps had the straight grasp first in the episode and the tilted one second. That was a mistake: angle and order were fully confounded. Now rounds 0 and 3 begin with the straight grasp and rounds 1 and 2 with the tilted one. Each angle comes first 10 times and second 10 times, and each arm moves first in half of the cases. The content of round 0 does not change, so it is kept. The moves (position, angle, depth) were not changed.
2. **The criteria stay as they are** (`../plans/grasp-angle-and-depth.md` and `analyse.py` were fixed before the result of round 0 was seen). As a secondary result the drops are also counted by first and second.
3. **Reading of the records corrected.** `grasp_trials.py --score` counted requests that had been asked again for being out of reach as if they had been played. The 10 verdicts of round 0 are the same as before the correction.
4. **Seen in round 0** (not used for a verdict): dropped 2/5 straight, 1/5 tilted. In the head-camera pictures the bowl to be grasped second was in its place on all five layouts (`r0.png`).
