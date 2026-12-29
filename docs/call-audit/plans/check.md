# Trying the check call in the simulator: plan (written before the run, 2026-12-28)

> English translation, made on 2026-12-29. The Korean original (in `runs/closedloop-plan-20261228/` on the pod) was written before the run and has not been changed (no hash was taken of this one).

**Question.** If the planning model is not called while the picture check says "as intended", does the model time fall while the success is kept?

**Conditions** (all Opus 5.6 medium, `stack_bowls`, the simulator stands still during model calls)
- Stock: one call of the planning model per move. Records of layouts 0–12 exist already.
- Check: up to 5 moves are planned at once, and an "expected scene" is written for each. After every move but the last, Opus 5.6 low judges the pictures before and after; if the answer is not "as intended", the rest is dropped and the planning model takes over.
- Pass (for comparison): the planning model gets the same instructions as in "check", but everything is played to the end without checks. The difference to this condition shows what the check itself is worth.

**Stage 1 (feasibility):** only "check" on layouts 0, 1, 2, once each, 3 episodes in all. Per episode up to 40 calls of the planning model and up to 60 checks.
**Stage 2 (main experiment):** "check" and "pass" on layouts 3–12, once each, 20 episodes in all.

**Criterion for going on to stage 2:** at least 2 of the 3 episodes of stage 1 succeed, and the model time summed over the three layouts (checks included) is shorter than the 657 s of stock.

**Measured:** success, number of planning calls, number and verdicts of the checks, model time (planning model + checks), moves planned at once, the planning model's next action after a stop, cost.

**Weaknesses known beforehand**
- Once per layout, so a difference in success does not show unless it is large. We can say no more than "no evidence that it fell".
- The stock records were made earlier, so this is no paired comparison at the same time of day. The speed of the API may have differed.
- The "expected scene" was added to the wording of the check, so the 71 % / 14 % measured offline need not hold.
- If the planning model plans only one move at a time, there are no checks and nothing is gained.
