# Does the distance between hand and bowl centre cause the drops? — result (2026-12-29)

80 scripted grasps without a model (8 rounds, $0 of API). Isaac Sim 6.1 with the unofficial port, RTX 4000 Ada, EPYC 7352. In all eight rounds no other simulation before or after, rc 0, 0 exceptions. The criteria are in `../plans/grasp-distance.md` (written before the run, sha256 checked) and were not changed. The pictures were checked before the table of results was seen (`r0.png` to `r7.png`, `affected.txt`).

## The test fixed beforehand: the distance is not confirmed as a cause

| Dropped | 74 mm | 82 mm |
|---|---|---|
| Straight grasp | 4/20 | 5/20 |
| Grasp tilted by 35 degrees | 1/20 | 0/20 |
| Total | 5/40 | 5/40 |

- Of 40 pairs, 4 dropped only at 82 mm and 4 only at 74 mm. Main test p = 1.00. The hint of the earlier trial (further out drops more) was not repeated.
- One grasp (layout 2, round 3, right hand, 74 mm, tilted) was not dropped but blocked. The bowl dropped before it rolled in front of the right hand, which stopped 739 mm from its target. The scoring counted this as a drop. Without it: 4/39 against 5/40, p = 1.00, the same verdict. In the other 79 grasps and the 40 of the earlier trial the hand always arrived within 2 mm (`arrival.txt`).

## Secondary: the angle

9 pairs dropped only when straight, 1 only when tilted (9 to 0 without the blocked grasp). Test by bowl p = 0.016 (0.008 without it). **We still do not claim it.** It is a secondary result that was not to be used for a verdict; the earlier trial, whose main test was the angle, gave 4 to 2 (p = 0.69); and for the reason below this p value is too small.

## Found after seeing the result (exploratory): the ten bowls were not ten

- The bowls of layouts 2, 4, 5 and 7 all have the same shape (number 7) and are turned the same way. Only layout 1 has number 8. In 15 of the 16 contact cells of shape 7 (hand x angle x place x distance) all four layouts gave the same result (7 of 8 cells of straight grasps; by chance p < 0.001).
- The 9 drops came from only three cells. All are straight grasps at -8 degrees (about 10 mm towards the robot): left hand 82 mm 4/4, right hand 74 mm 4/4, right hand 82 mm 1/4. At the same distance the left and the right hand behave in opposite ways.
- Shape 8 was never dropped in the 24 grasps of both trials. In the real runs with the model it was dropped in 2 of 4 straight grasps, so we do not write that shape 8 is safe.
- The collision shape of both bowls is `convexDecomposition` (the wall is split into convex pieces). It is not a smooth surface, which fits the explanation that a few millimetres turn the result around. The shape of the pieces was not checked directly.
- Counted by cell, the angle makes a difference in only 3 of 8 cells, p = 0.25. Repeating the same layouts does not reduce this uncertainty. Bowls of other shapes or other places on the rim would.
- The model's recorded straight grasps of shape 7 point the same way: dropped 6/7 on the robot's side (-12 to -4 mm), 1/4 on the far side (5 to 16 mm). The numbers are small, and this is one of more than ten things looked at.

## My mistake

The test and the calculation of its power treated the ten bowls as independent. In fact there are two shapes, and four bowls are repetitions of the same condition. The main verdict ("not confirmed as a cause") does not change, but the power of 0.93 was exaggerated, and the interval of the earlier trial for the angle, [-0.14, 0.34], is also narrower than it should be.

## What this means for the paper and the next trial

- In this simulator, whether a large bowl is dropped is almost decided by a few millimetres in the place of the grasp. The times and successes of the compared conditions (stock, check, locate) contain this kind of luck. To speak about the effect of a method we need other objects or another task.
- Layouts 2, 4, 5 and 7 are not four independent cases of how hard a grasp is.
- We do not write "further out drops more", "tilting drops less" or "another place on the rim drops less". Telling the model to grasp at a certain place would only fit the method to the collision shape of this bowl.

**Added by the review of 2026-12-29.** The hash of `tools/grasp_trials.py` in the hash file beside the frozen plan belongs to commit `4690b60`. The tool was corrected afterwards (see the note at the end of `../results/grasp-angle-and-depth.md`); no result changes.
