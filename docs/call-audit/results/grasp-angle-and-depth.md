# Why the large bowls are dropped: angle and depth — result (2026-12-29)

40 scripted grasps without a model (4 rounds, $0 of API). Isaac Sim 6.1 with the unofficial port, RTX 4000 Ada, EPYC 7352. In all four rounds no other simulation before or after, rc 0, 0 exceptions. No grasp was left out for being out of reach. The criteria are in `../plans/grasp-angle-and-depth.md` (before the run) and `../plans/grasp-angle-and-depth-addition.md` (after round 0, correction of the order).

## The tests fixed beforehand

| Dropped | z 0.812 (shallow) | z 0.803 (deep) | Total |
|---|---|---|---|
| Straight grasp | 4/10 | 2/10 | 6/20 |
| Grasp tilted by 35 degrees | 2/10 | 2/10 | 4/20 |

- **Angle (main test): not confirmed as a cause.** Of 20 pairs, 4 dropped only when straight and 2 only when tilted, p = 0.69. Difference 0.10 [-0.14, 0.34]. An effect as large as the one in the records (0.49; 0.55 for untouched bowls only) is outside this interval.
- **Depth: not confirmed.** 5 to 3, p = 0.73. Straight grasps only: 3 to 1, p = 0.63.
- Secondary: of the 14 straight grasps that held to the end, 11 could be rolled level in the air, and 3 of those were dropped then (the other 3 were out of reach).
- Order: first 6/20, second 4/20.
- In round 3 on layout 5 the bowl dropped first pushed the left bowl (picture `r3.png`). Without that grasp the angle gives 19 pairs, 4 to 2 (p = 0.69), and the depth 19 pairs, 4 to 3 (p = 1.00): the same verdicts.

## Looked at after seeing the result (exploratory, not used for claims)

- **Distance from the middle of the bowl to the hand**: dropped 1/14 at 74 mm, 3/13 at 78 mm, 6/13 at 82 mm. A permutation test within bowls gives p = 0.046, but this is one of about ten things looked at. The straight grasps in the records do not show the same trend (below 76 mm 4/6, 76–80 mm 8/14, 80 mm and more 6/9).
- In the records the model placed the hand about 4 mm further in when it tilted it (74.0 against 78.3 mm). And no tilted grasp was a first attempt. The difference in the records mixes these things with the angle.
- Counting up to the levelling, straight 9/20 and tilted 4/20 were dropped (6 to 1, p = 0.13). Only the straight grasps have this extra move, so the comparison is not fair.
- The straight grasps in the records were dropped more often (18/29) than those of the trial (6/20). The reason was not found.

## Limits

These are results about the simulator's contact model. 20 pairs cannot show a small difference. The positions of the bowls were the true ones, so the aiming error of the model is not included. A drop was judged by the reading of the jaws; of the pictures only those of the head camera were looked at.

## What must not be said

We do not write "a tilted grasp drops less" or "telling the model to tilt its hand makes it faster".

## Problems found later (2026-12-29, after the distance trial)

The bowls of layouts 2, 4, 5 and 7 are the same shape (number 7), turned the same way, so they are not independent bowls. The interval for the angle above, [-0.14, 0.34], is narrower than it should be. The hint about the distance was not repeated in 80 new grasps (5/40 against 5/40): `../results/grasp-distance.md`.

**Added by the review of 2026-12-29.** The hash in the hash file beside the frozen plan belongs to `tools/grasp_trials.py` as of commit `ef652a7`; the file was extended later. The review found that the tool compared a jaw reading rounded to two decimals with a limit of 0.012 when deciding whether to go on carrying. All readings near that limit in the 120 grasps came after the part that is scored, so no result changes. It is fixed now.
