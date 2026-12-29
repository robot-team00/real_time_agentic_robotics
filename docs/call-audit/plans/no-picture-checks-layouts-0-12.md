# Locate first without picture checks: plan (written before the run, 2026-12-29)

**Question.** The audit found that most looks do not change the decision, and in the simulator only 4.6 % of the picture checks between moves did. Those checks took 40 % of the cost and 24 % of the model time of "locate". Does the saving stay if they are left out, and does the robot still succeed?

**Condition "state".** As "locate" (fixed opening move, Haiku 5.5 marks the bowls, up to 5 moves per planning call, Opus 5.6 at effort medium), but between the moves only the robot's own state is read: an arm more than 25 mm off its target, or jaws that held something and are now fully shut, hands back to the planning model. No picture is looked at in between, and the planning model is told so. It is no longer asked to write down what it expects to see, because nobody would read it.

**Differences from "locate" other than the pictures.** (1) The limits of the state check are those corrected on 2026-12-29 (25 mm instead of 5 mm, only jaws that were not told to close). (2) The wording of the instructions, as above. So the comparison with "locate" is one of two whole methods, not of the pictures alone.

**Run.** Layouts 0-12, once each, in this order, one at a time, limit 40 planning calls. Never while another simulation is running. Expected $6.50. No new episode starts once the total exceeds $8.50, so that it stays within the approved $10 (the dearest "locate" episode cost $1.71). It also stops when a run fails for a technical reason, or at the fourth failed episode, because the claim below cannot be made any more then.

**Compared with.** The recorded stock episodes of the same layouts (11/13, $11.71, 2385 s); second, the recorded "locate" (13/13, $10.72, 1992 s). They are not run again.

**Main measures.** Cost, and model time, per layout against stock. Exact two-sided sign-flip test on the 13 log ratios. We write "lower" for a measure only if all of these hold:
1. p < 0.025 (two measures) and the geometric mean of the ratios is below 1;
2. at least 10 of 13 episodes succeed (stock: 11);
3. the geometric mean is also below 1 on the layouts where both succeeded, so that giving up early does not count as a saving.

**Secondary, no claims.** The same with the layouts averaged by bowl shape (2, 4, 5 and 7 share one shape); the ratios against "locate"; time to the first grasp; output tokens (the speed of the API differs between days); moves per call; stops by the state; lost bowls.

**What it cannot show.** That success is equal: 13 episodes are too few. Layouts 0-12 were seen during development, so the confirmation belongs to the new layouts of the joint experiment. The result is reported whatever it is.

Isaac Sim 6.1 with the unofficial port, RTX 4000 Ada, EPYC 7352.
