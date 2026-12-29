# Test in the simulator: fixed opening + locating first (written before the run, 2026-12-28)

> English translation, made on 2026-12-29. The Korean original (in `runs/closedloc-plan-20261228/` on the pod) is the frozen text (its hash was taken before the runs) and has not been changed.

**Condition "locate".** Only `L4_INSPECT_LOCATE_FIRST=1` is added to the earlier condition "check" (up to 5 keyposes, state test + picture check by Opus 5.6 low). The first move (both hands to z 0.97, pitch 45 degrees) is played without asking, and meanwhile Haiku 5.5 low points at the bowls in the first head picture. Code turns this into coordinates (assuming a rim height of 0.82 m) and adds them as text to the planning model's first observation.

**Run.** Layouts 3–7, once each, 5 episodes. Planning model Opus 5.6 medium, limit 40 calls, 60 checks. Only while no other simulation is running.

**Comparison.** Existing records of the same layouts: check (4/5, 949 s, 99 calls, $4.53), stock (3/5, 1104 s, 192 calls, $5.54; limit 60).

**Measured**
1. Model time = planning calls + picture checks + the time spent waiting for the positions after the opening move has ended. Ratios paired by layout.
2. Model time to the first grasp (until the plan that first closes a gripper is given, including that call). This is what the method aims at directly.
3. Success, number of calls, number of stops, cost.
4. Position error: computed coordinates against the true ones in the layout files (used for scoring only).

**How to read the result**
- If the time to the first grasp falls on at least 4 of the 5 and its sum is at most 60 % of "check": the shortening of the long calls is taken to show in the simulator too.
- The total model time is reported as the ratio of the sums together with the value of each layout. With only 5, no statistical claim about total time or success is made.
- If success is 3/5 or less: check in the records for every failure whether the position information caused it, and stop before extending.
- "Check" was run earlier the same day, so the speed of the API may differ. The output tokens are compared as well.
