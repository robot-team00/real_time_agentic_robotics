# Why the large bowls are dropped: angle and depth (written before the run, 2026-12-29)

> English translation, made on 2026-12-29. The Korean original (in `runs/grasp-20261229T041539Z/` on the pod) is the frozen text (its hash was taken before the runs) and has not been changed.

**Question.** In the records, bowls 160 mm wide were dropped 18/33 times when grasped with a straight hand and 2/34 times when the hand was tilted by 20 degrees or more. But all tilted grasps were second or later attempts. Is the angle itself the cause? And the depth?

**Method.** Only scripted moves, without a model ($0 of API, `tools/grasp_trials.py`). The hand grasps the outer rim of an untouched bowl, lifts it 11 cm and carries it 18 cm. Layouts 1, 2, 4, 5, 7, one bowl per arm, 10 bowls in all. Every bowl gets the four combinations (angle 0/35 degrees x hand height z 0.803/0.812) once, in 4 rounds, 40 grasps. The distance from the bowl's centre to the hand is a balanced mix of 74, 78 and 82 mm. The bowl positions are the true ones from the layout files (the trial leaves out the model's aiming error). If a pose is out of reach, a forward pitch of 20 and then 35 degrees is tried; if that fails too, the grasp is left out.

**Outcome.** Dropped = the jaw reading falls to 0.012 or less between closing and the end of the carry. In the records large bowls read 0.015 or more while held and 0.001 or less when lost.

**Verdicts.**
- Angle (main test): 20 pairs with the same bowl and depth. Sign test (two-sided) on the pairs dropped only when straight against those dropped only when tilted. If p < 0.05 and straight drops more, we write "the angle is a cause". Otherwise we do not.
- Depth: the same test on 20 pairs with the same bowl and angle. The 10 pairs of straight grasps are reported too.
- Secondary: if a straight grasp holds to the end, is the bowl lost when the hand rolls by up to 35 degrees to level it in the air?

**Procedure.** Round 0 is run first to see whether the moves work as meant. If they have to be changed, round 0 is thrown away and everything starts again, and we say so. The criteria are not changed after seeing results.

**To be stated as limits.** The conclusions are about the simulator's contact model (Isaac Sim 6.1 with the unofficial port). Every pair is played once. Two bowls are grasped one after the other in an episode, so pictures are used to check whether the first disturbed the second.
