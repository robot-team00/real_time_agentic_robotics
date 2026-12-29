# Free analysis: when was a check useful, and why were bowls dropped? (2026-12-29)

No API was used, only the existing records were read again (Isaac Sim 6.1 with the unofficial port, RTX 4000 Ada, EPYC 7352, no other simulation when they were made). 44 episodes: stock 13, check 8, locate 13, pass (sequences without checks) 5, and the 5 of the first locate run with the defect. The labels were given by Claude from the records, knowing the condition. **Everything here was found by looking at the data; it is no confirming experiment.**

## 1. The checks (`checks.py`, `value.py`, `value.txt`)
The 21 valid episodes (check 8, locate 13) have 452 picture checks, 709 s. 42 of them stopped the plan, and after 21 of those the next decision was really different (4.6 %; counting only the clear cases, 14). A mechanical rule (does the next plan differ from the rest of the old one?) gives 22; the two judgements agree in 35 of the 42 cases.

| Moment | Picture checks | Seconds | Changed the decision | The 5 defective episodes |
|---|---|---|---|---|
| After going down to a bowl | 53 | 86 | 3 | 0/21 |
| Right after closing the jaws | 52 | 86 | 0 | 0/19 |
| While lifting or carrying | 90 | 138 | 6 | 3/15 |
| After lowering a held bowl | 48 | 73 | 1 | 0/20 |
| After releasing | 54 | 81 | 3 | 3/23 |
| Moving with empty hands | 148 | 232 | 5 | 1/71 |
| Pushing, jaws closed on nothing | 7 | 12 | 3 | 3/25 |

- **They are not concentrated at one moment.** Checking only while something is held and after releasing would cut the picture checks by 58 %, but keep only 10 of the 21 useful ones. There is not enough support for a rule that goes by the moment alone.
- Only the check right after closing the jaws can be dropped with some reason (0/52, 0/19). It took 86 s, 12 % of the checking time and about 2 % of all model time.
- **The picture check had no chance to deal with the dropped bowls.** Of 14 losses in the conditions with checks, 5 were noticed by the jaw reading (free, read before the pictures), and 9 happened in the last move of a plan, where the planning model noticed them in its very next call (there is no check after the last move). So we must not write "the picture check does not see losses". In 4 cases the picture check announced a tilt beforehand but did not prevent the loss, and the pictures right after closing were always judged "as intended", also when the bowl was lost later.
- **A defect of the state check (my implementation).** Of 22 alarms, 7 were right (5 losses, 2 arms far off) and 15 wrong or needless. Reasons: thin rims (shapes 1, 2, 10) read 0.005 or less even while held, 6 times (1 of them hard to judge); a hand closed on purpose for pushing was taken for an empty one, 5 times; small arrival errors of 6 to 19 mm, 4 times. Every false alarm costs one more call of the planning model.

## 2. The dropped bowls (`grips.py`, `drops.py`, `drops.txt`, `shape.py`)
119 grasps meant to lift a bowl from the table (without 34 pushes, shoves and grasps of bowls inside the stack; the list is in `drops.py`).

- **Bowls 160 mm wide (shapes 7, 8; layouts 1, 2, 4, 5, 7): 20 of 67 dropped. The others (110 to 140 mm wide): 0 of 52.**
- Large bowls grasped with a straight hand were dropped 18 of 33 times, with a hand tilted by 20 degrees or more 2 of 34 times (permutation test within layouts p < 0.001). The direction is the same in all five conditions.
- **But this cannot be put down to the angle.** All 27 first grasps of an episode were straight (17 dropped), and all 34 tilted ones came later. From the second grasp on: straight 1/6, tilted 2/34 (p = 0.39).
- Depth is a candidate too: of the straight grasps 1/7 were dropped with the hand at z 0.805 or lower, 17/26 above that.
- Shape: the walls of shapes 7 and 8 lean by 20 to 23 degrees, those of 1, 2 and 3 by 5 to 9. But shape 10 (120 mm wide) leans by 19 degrees and was never dropped (layout 0, only 8 grasps). The large bowls weigh 0.35 kg, the others 0.22 to 0.32 kg. Size, slope and weight cannot be separated.
- The jaw reading right after closing does not tell whether the bowl will be dropped (straight grasps: 0.12 to 0.21 either way).
- Model time from a drop to the next grasp: locate 384 s (5 episodes, 19 % of its 1992 s), check 123 s (4), stock 125 s (3).

## 3. Corrections to earlier reports
- "About one in three episodes drops a bowl in every condition" is right, but the reason is the bowl, not the condition. 17 of the 21 episodes with large bowls had a drop, none of the other 23. Counting also the bowls that slipped while the jaws were closing, check has 4/8.
- The expectation that the support for fewer checks would be concentrated at one moment was wrong.

## 4. What these records cannot answer
- Which of angle, depth and order of the attempts is the cause. rah's 7 records of layout 0 have only small bowls and cannot test it. A simulation without the model (the same bowl and place, only angle and depth changed) could.
- Whether the result gets worse without the checks. The records do not show what would have happened without a stop.

**Added 2026-12-29.** In 40 free simulated grasps that differed only in angle and depth, neither was confirmed as a cause: `../results/grasp-angle-and-depth.md`.
