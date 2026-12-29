# Draft design of the joint experiment (cho → rah)

2026-12-29. Nothing has been run yet. The design is fixed once both of us agree. Background: `summary.md`.

**Conditions of measurement.** All numbers come from Isaac Sim 6.1 with the unofficial RoboDojo port (RTX 4000 Ada 20 GB, EPYC 7352), with no other simulation running. They are not comparable with RoboDojo's published results.

## 1. Overview

- **Frame of the paper:** the audit (cho) shows which calls are needed and why; the real-time methods (rah) remove the waiting that is not needed.
- **Comparison:** the stock agent, rah's method, and the combined method (rah's + cho's locating first), under rah's real-time clock, with Opus 5.6.
- **Size:** 8 new layouts to begin with, 16 only if the result is not clear. Proposed second task: `stack_blocks`.
- **Cost:** about $51 as recommended, about $66 with 16 layouts. The minimum with one task is about $25 ($40 with 16 layouts).

**For rah to decide** (details in the section named)

| | Question | cho's proposal |
|---|---|---|
| 1 | Main model | Opus 5.6, effort `medium` (section 2) |
| 2 | The exact switches of rah's method | those of the 39.6 s run, without `repeat` (section 3) |
| 3 | Common time base | rah's real-time clock, budget 800 s (section 5) |
| 4 | Second task | `stack_blocks` (section 8) |
| 5 | Who makes the merged branch | cho branches `joint` off `rah` and merges, rah reviews (section 9) |
| 6 | How to share the cost | one comparison runs on one person's key from start to end; split by stage (section 7) |

**Settled on cho's side (2026-12-29):** a second task (`stack_blocks`), no picture check in the combined method, and the recommended budget of about $51. The $15 of stage 2-2 is decided only when it is needed.

## 2. Claims and what supports them today

| | Claim | Support today | Missing |
|---|---|---|---|
| A | Many calls lead to the same decision without the pictures (cho) | `stack_bowls`, 10 layouts: 89 % [82, 96] of the agreement on repeating, threshold 70 % met | another task |
| B | rah's method shortens the task in real time (rah) | layout 0: stock 136 and 151 s, rah's method 40 to 110 s | one layout, 1 or 2 runs per condition, model Fable 5.2 |
| C | Locating first shortens the time to the first grasp further (combined) | cho's records: 28 % of stock, lower in all 13 layouts | whether it still helps on top of rah's method |
| D | Among the calls left in rah's method, fewer are confirming (the link) | none; a prediction from the audit | everything |

**rah's records speak for C too.** The five runs of rah's four fast conditions all spend 15.7 to 19.5 s on their first two calls before the robot moves (`rah_first.txt`). In the 39.6 s run that is 40 % of the whole. On the same layout 0, cho's agent with locating first needed 9 s of model time to the first grasp. The models differ, so the two cannot be compared directly.

**A risk for B.** With Opus 5.6, playing several moves per call halved the number of calls in cho's records, but saved few output tokens (layouts 0–7: 142,000 → 123,000) and no time that could be shown. rah's gain was measured with Fable 5.2. Stage 1 will give the first hint whether it carries over.

**Model.** All of cho's numbers are from Opus 5.6 and all of rah's from Fable 5.2, so they cannot share a table. With Opus 5.6 for everything, a token also costs half as much as with Fable. rah's existing numbers go into the paper separately, as preliminary results.

## 3. Conditions

| Name | Contents |
|---|---|
| **Stock** | the agent on `main`, one move per call |
| **rah's method** | sequences of up to 10, overlay, `locate`, grasp check, arrival guard 25 mm, planning ahead, looking while moving, inference-paced motion |
| **Combined** | rah's method + fixed opening move + Haiku 5.5 finds the bowls meanwhile and the model is told |

- `repeat` is left out because the model never called it in rah's records.
- **cho's picture check is not part of the combined method.** It took 24 % of the model time and changed the next decision in 4.6 % of 452 checks. rah's "looking while moving" does the same job without waiting. In the paper the picture check only serves as evidence for the audit. Tested on 2026-12-29 on layouts 0–12: without it, but with the free check of the robot's state, the agent cost 40 % of stock and took 44 % of its model time, with 12 of 13 successes against 11 (`results/no-picture-checks-layouts-0-12.md`). These layouts had been seen before, so the joint experiment has to confirm it.
- Both of us have an arrival check and a grasp check. Only rah's are switched on.
- This design cannot tell which part of rah's method did the work, nor separate the fixed opening from the locating. In cho's records the skipped first call alone accounts for 186 of the 496 s saved before the first grasp. A comparison part by part was left out because of its cost.

## 4. Layouts

**Why not simply more layouts.** The 55 layouts of `stack_bowls` contain only 8 bowl shapes. The three bowls of a layout share one shape, and all bowls are turned the same way. In scripted grasps without a model, the four layouts with the same shape (2, 4, 5, 7) gave identical results in 15 of 16 contact conditions. Several layouts of one shape add almost nothing about grasping.

So we take **two layouts per shape**, the lowest unused numbers from 13 up. They are not chosen by any result.

| Bowl shape | 1 | 2 | 3 | 5 | 7 | 8 | 9 | 10 |
|---|---|---|---|---|---|---|---|---|
| First 8 | 22 | 19 | 18 | 13 | 20 | 15 | 44 | 21 |
| Second 8 | 24 | 50 | 45 | 14 | 25 | 16 | 53 | 23 |

Layouts 0–12 were used in development and stay out of the final comparison.

## 5. Measuring time

- **Task time** = control steps on the real-time clock ÷ 25. It contains both waiting for the model and moving.
- **Time to the first grasp** = from the start of the clock until the first plan that closes a gripper begins to move. The opening move of the combined method counts. A failed episode keeps the time it measured; an episode that never closes a gripper counts as 800 s.
- **The locating call must be charged to the clock by its own latency.** It runs beside the opening move, which lasts 0.76 s, while the call takes 1.5 to 2.3 s. The simulator is slower than real time, so by the wall clock the call always seems to be back in time. The merged code has to charge the part the move does not cover, about 1.1 s, as rah's code already does for planning ahead. Otherwise the combined method looks faster than it is.
- **A failed episode counts as 800 s, the whole budget,** so that giving up early does not look fast. The times of the successful episodes are reported as well.
- The three conditions of a layout run **back to back**, in an order that rotates from layout to layout, because the speed of the API changes. In cho's records it was 80 output tokens per second for stock and 90 for locate, on different days.
- The call limit is 60 in every condition.
- Only episodes ended by an error of the API or the simulator are run again, and we say so. Failures of the agent are not repeated.

## 6. Criteria (fixed before the runs)

All tests are exact two-sided sign-flip tests on log ratios within a layout. The unit is the bowl shape, of which there are 8.

| Claim | Comparison | Main measure | The claim is made if |
|---|---|---|---|
| A | audit of the second task | share of the agreement on repeating | the lower end of the 95 % interval of the mean is above 70 % |
| B | rah's method against stock | task time | the two-look rule below |
| C | combined against rah's method | time to the first grasp | the two-look rule below |
| D | audit of the calls left in rah's method | share of confirming calls | no test, numbers only (the known 56 % is from other layouts) |

**Two-look rule.** If all 8 shapes point the same way after the first 8 layouts (p = 0.008), the claim is settled there. If not, we fill up to 16 layouts and make the claim only if p ≤ 10/256 (about 0.039). Over both looks the chance of a false claim is at most 5 % (`two_looks.txt`). This holds for each of B and C separately; we do not correct for having two claims, and the paper will say so.

**Chance of confirming the claim in the end**

| True ratio of the times | 0.8 | 0.7 | 0.6 | 0.5 | 0.4 |
|---|---|---|---|---|---|
| Task time, no failures | 0.27 | 0.58 | 0.87 | 0.99 | 1.00 |
| Task time, 5 % failures in both conditions | 0.18 | 0.35 | 0.57 | 0.74 | 0.87 |
| Task time, 15 % failures in both conditions | 0.10 | 0.18 | 0.29 | 0.41 | 0.55 |
| Time to the first grasp | 0.49–0.67 | 0.88–0.97 | 0.99–1.00 | 1.00 | 1.00 |

- **Failures weigh heavily.** One failure turns about 150 s into 800 s. The first draft showed only the row without failures and was too optimistic. In cho's records the stock agent failed in 2 of 13 episodes. rah's runs lie between 0.3 and 0.8 of the stock time, so B is only safe if failures are rare. The claim also covers success and speed together: if the method merely fails less often, that alone can produce it. We therefore always report the success counts and the times of the pairs in which both succeeded.
- The spread comes from cho's records, taken as normally distributed. There the simulator stood still during calls; in real time it may differ. The lower values in the last row assume that half of the spread belongs to the bowl shape. With that assumption the first row falls to 0.19, 0.41, 0.71, 0.93 and 0.99.
- **Success:** this many episodes cannot show that success is equal. We report the counts, and make no claim about time if the method succeeds at least 2 times less often than the condition it is compared with after 8 layouts, or 3 times less often after 16.
- **The task time of the combined method is secondary.** On layout 0 about 7 of 40 s can be saved (a ratio of about 0.8), which even 16 layouts would hardly confirm.

## 7. Stages and cost

We stop after every stage and go on when both of us have looked at it.

| Stage | Contents | Episodes | Expected cost |
|---|---|---|---|
| 0 | merge the code, offline tests, simulation without a model | – | $0 |
| 1 | layout 0, each condition once; to find defects, not part of the result | 3 | $2 |
| 2 | `stack_bowls`, first 8 layouts x 3 conditions | 24 | $15 |
| 2-2 | only if needed: second 8 layouts x 3 conditions | 24 | $15 |
| 3 | audit of the calls left in rah's method (8 layouts) | 0 | $8 ($4–13) |
| 4 | second task: 3 trial episodes, then 6 layouts x 3 conditions, and the audit | 21 | $26 |

- **Minimum** (stages 1, 2, 3): about $25, or $40 with stage 2-2. The claims of the paper are then limited to `stack_bowls`.
- **Recommended** (stages 1 to 4): about $51, or $66 with stage 2-2.
- **Basis:** stock costs $0.90 per episode on average (13 episodes of cho, at most $1.99). rah's method and the combined one are put at $0.50 (rah's records: $0.37–0.60, with Fable). The audit costs $0.02 per question, $1.92 per layout on average. rah's method has never been run on Opus, so **we calculate again after stage 1.** Each stage is capped at 1.5 times its expected cost and stops there.
- **An audit needs the key of the account that made the recording.** The API accepts the model's earlier thinking only from the same account. Whoever pays for the episodes of stage 2 also has to run stage 3, and those episodes have to be recorded with `L4_INSPECT_AUDIT_LOG=1`.
- **Simulation time:** about 5 hours for stage 2, estimated from rah's real-time records (0.13–0.25 s per step). We share the pod, so we have to agree on the hours.

## 8. Second task

Whether a bowl is dropped depended on its shape and on a few millimetres in the place of the grasp. With one task we cannot separate the effect of a method from the properties of these bowls.

| Candidate | In favour | Concerns |
|---|---|---|
| **`stack_blocks`** (proposed) | Cubes: their collision shape is simple and exact (the bowls are approximated by convex pieces). Three sizes (30, 35, 40 mm). The height of the top is known, so locating probably needs only another wording and another height (not tested) | Stacking again. Tighter tolerance, 1.5–2 cm (bowls: 4 cm). Nobody has run it yet |
| `put_bottles_into_dustbin` | Varied objects (41 combinations in 55 layouts), no stacking | 4 objects, so more calls and cost. Some bottles lie down, so locating has to be changed. Never run |
| `plug_in_charger` | rah has used it | The stock agent failed all 3 times in real time, so there is little to compare. Only one object |
| `build_tower` | In rah's records stock succeeded once in 2 runs | Long and expensive (1,047 s of model time in one failure). Only one combination of objects |

**Rule for choosing:** the stock agent plays each block size once. If it succeeds in at least 2 of the 3 episodes, the task is `stack_blocks`. If not, we try `put_bottles_into_dustbin` in the same way (about $3 more). The choice does not look at how well any method does. The 3 trial episodes stay out of the final comparison.

**The layouts are fixed as well.** Trial: 2, 0, 8 (30, 35, 40 mm). Comparison: 13 and 16, 14 and 19, 15 and 17, the first two of each size from 13 up.

With 6 layouts (2 per size), p < 0.05 is only possible if all six point the same way. The times on the second task are a secondary result that shows direction and size. Its main purpose is claim A.

## 9. Merging the code

- cho branches `joint` off `rah` and adds `locate.py`, `small_call.py`, `inspect/audit_log.py` and the audit tools. Nothing goes into `main`.
- A trial merge in memory showed conflicts in six files: `policy.py`, `deploy.py`, `eval.sh`, `inspect/policy.py` and `inspect/deploy.py` of the agent, and `tools/fake_claude_api.py`.
- **To be written:**
  1. The opening move and the told positions inside rah's sequences, including the charge to the clock (section 5). The opening pose and the limits of the table in `locate.py` were set for `stack_bowls` and have to be checked for a second task.
  2. A rule by which the audit compares whole sequences. Today it compares where a sequence ends and what the jaws did last. That is right for one move per call, but too coarse for ten steps. Proposal: compare the steps up to the next look.
  3. A rule for the answer `proceed` ("go on as planned" counts as confirming), and one for calls planned ahead, which are made before the new pictures exist.
- **A free extra:** rah's log already says for each answer planned ahead whether it was used or dropped. Set beside the audit, this tests directly whether the audit predicts how often planning ahead pays.
- cho's commits are pushed to `origin/cho` (2026-12-29, up to `e9ff404`, which holds the fixes from the review).
- Stage 1 starts when the offline tests of both of us pass and the merged agent with every switch off sends the same requests as `main`.

## 10. To be stated in the paper

- The limits: two tasks with few combinations of objects, one model, one episode per layout and condition.
- cho's first run of locating first succeeded only 2 times out of 5 because of a defect in cho's code, and was repeated.
- The labels of the audit were given by Claude. **Before the paper a person has to check 30 scenes with yes or no.** rah, who has not seen the labels, would be the best person to do it. The sheet is ready: `docs/call-audit/check_30_scenes.html` (download it and open it in a browser). The labels stay out of git until the answers are in.
- About half of the looks in which the pictures seem to have changed the decision can be explained by chance (9 % against 17 %; section 2 of the summary).
- The planner rarely returns a long path that swings an arm far out; it happened three times. I propose not to repair it now, to let rah's arrival guard stop it, and to report how often it happens.
- Overlapping calls are simulated on the real-time clock as rah's document describes. It is not concurrent execution on a real robot.
- Related work close to the audit: see `related-work.md`. Replaying an agent without an observation, and repeating as a control, both exist for text agents and have to be cited. The measurement for a robot agent was not found elsewhere.

---
Calculations, in `runs/joint-design-20261229/` on the pod (not in git): `design_stats.py/.txt` (cost, spread, list of layouts), `two_looks.py/.txt` (two-look rule), `failures.py/.txt` (the effect of failures), `rah_first.py/.txt` (time to the first grasp in rah's records, read only).

**Changed by the review of 2026-12-29:** the chance of confirming B with failures (section 6), the charge for the locating call (section 5), the key for the audit (section 7), the comparison of sequences and the use of rah's log (section 9), and the risk for B (section 2). The claims are now called A to D.
