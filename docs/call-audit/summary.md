# Model-call audit: summary of results (cho → rah)

**As of 2026-12-29, after a full review of the code and the documents.** What the review changed is listed at the end. The code is on branch `cho` (pushed). The records are on the pod in `/workspace/authors/cho/runs/` and `/workspace/authors/cho/agent_traces/`; both folders are git-ignored, so they are not on GitHub.

**Conditions of measurement.** Isaac Sim 6.1 with the unofficial RoboDojo port, so nothing here is comparable with RoboDojo's published results. GPU RTX 4000 Ada 20 GB, CPU AMD EPYC 7352, no other simulation running. Task `stack_bowls`, model Claude Opus 5.6 at effort `medium`, one episode per layout and condition. The simulator stands still while the model answers; rah's real-time clock was not used.

## 1. At a glance

1. **In 56 % of the looks the model would have done the same without the new pictures.** In 14 % the pictures clearly changed the decision. In the other 30 % the model does not even agree with itself when it is asked again with the same pictures.
2. **Which looks matter cannot be told in advance from the robot's state alone.**
3. **The long calls are mostly the early ones that work out where the bowls are.** With a fixed opening move and a small model that finds the bowls first, the time to the first grasp fell to 28 % of the stock agent's (lower in all 13 layouts).
4. **Without picture checks between the moves, cost and model time fall to 40 % and 44 % of the stock agent's** (layouts 0–12, 12 of 13 successes against 11, criteria fixed before the run). With the checks almost all of the saving was spent on them. One episode per layout, on layouts seen before: the joint experiment has to confirm it.

### What the idea gives, exactly

The idea has two parts, and only the second one saves anything.

- **The audit is a measurement.** It says which looks change the decision and why. By itself it makes no robot faster or cheaper.
- **The method that follows from it** ("state" in section 4): a small call finds the objects first, the planning model decides up to 5 moves per call, and between these moves no picture is looked at. Only the robot's own state is read, which is free.

What the method gives against the stock agent, per episode, on layouts 0–12:

| | Stock | Method | Change | How sure |
|---|---|---|---|---|
| Cost | $0.90 | **$0.36** | **−60 %** | shown: criterion fixed before the run, lower in 12 of 13 layouts, p < 0.001 |
| Model time (the robot waits) | 183 s | **81 s** | **−56 %** | shown in the same way; −50 % if the faster API of that day is taken out |
| Model time to the first grasp | 53 s | **14 s** | **−74 %** | lower in 13 of 13; confirmed for "locate" on 8 new layouts |
| Planning calls | 32 | **14** | −56 % | lower in 12 of 13 |
| Success | 11/13 (95 % interval 58 to 96 %) | 12/13 (67 to 99 %) | – | **no difference can be claimed, in either direction** |
| Robot motion | 15 s | 15 s | – | no difference |

**Where the saving comes from: fewer calls, not shorter ones.** A call takes 5.7 s in both conditions and costs $0.028 (stock) and $0.025 (method). Of the 1327 s saved in total, 505 s lie before the first grasp and 823 s after it.

**What it does not give, or what is not known:**

- **It is not real time yet.** The robot still waits 81 s per episode for 15 s of motion. The wait at each call is as long as before; rah's planning ahead and looking while moving work on that part.
- **Equal success is not shown.** To show that success is not more than 10 points worse would take about 110 episodes per condition (true rate 90 %, power 80 %).
- **Which part does how much is not separated.** Several moves per call alone did not save tokens (layouts 3–7: 97,000 against 87,000 with the stock agent), and locating with picture checks saved only 8 % of the cost. The saving appeared when all three came together: locating, several moves per call, no pictures in between.
- **It helps least when a bowl is dropped.** Layout 5 failed (stock failed there too), and layout 7 cost more than stock ($0.92 against $0.64), where stock gave up.
- One task, one model, one episode per layout, and layouts that were seen during development. The joint experiment has to confirm it on new layouts and a second task.

**In one sentence:** in more than half of its looks the model decides the same without the new pictures, and an agent that no longer looks between moves it has already planned did the task at 40 % of the cost and 44 % of the model time, with no sign so far of failing more often than the stock agent (one episode per layout).

(Calculations: `runs/closedstate-20261229/analysis.txt` and `effect.txt` on the pod. The split into calls, time per call, and before and after the first grasp was made after the results were known.)

## 2. The audit: which call is needed, and why

Every recorded call that brought new pictures (a "look") was asked again in two ways.

- **Repeated:** the same request twice more, to see how much the answer varies anyway.
- **Without the pictures:** the new pictures and the robot state are taken out, and the model is told to assume that its last move ended as intended and to choose the next action.

A look **confirms** if the answer without pictures goes the same way as the answers with them: same tool, same arms, same direction (within 45°), same jaws opened or closed. The 13 episodes have 420 calls, of which 392 brought new pictures; 377 were judged. (The first look of each episode has nothing before it, and two looks at the end of layout 2 were not asked because the spending limit was reached.)

| Class | Looks | Share of looks | Share of model time |
|---|---|---|---|
| Confirms: same decision without the pictures | 213 | 56 % | 43 % |
| Undetermined: the answers with the same pictures disagree among themselves | 113 | 30 % | 31 % |
| Informative: the answers with pictures agree, and the one without differs | 51 | 14 % | 13 % |

The rest of the time went into the first looks and into the calls after a refused move.

**How much of "informative" is chance?** Let one of the answers given *with* the pictures play the answer without them, and score both on equal terms (against two picture answers instead of three, so the shares differ slightly from the table). Then 9 % of the looks count as informative although nothing was withheld, against 17 % for the real answers without pictures. The net effect of the pictures is about 8 points (95 % interval 4 to 13, larger in 12 of 13 layouts). This was computed after the results were known.

| Question | Result | Verdict |
|---|---|---|
| Does the answer hold without the pictures? (10 layouts, threshold fixed beforehand) | 89 % of the agreement seen when only repeating (95 % interval 82 to 96 %), threshold 70 % | **supported** |
| Are 60 % or more of the calls confirming? (the first expectation) | 56 % | not reached |
| Is an unexpected state a more frequent reason than finding a position? | 25 to 20; reversed in the last five layouts (1 to 8) | **not claimed** |
| Is the arm on target even in unexpected states? (within 5 mm) | 20 of 25 (80 %, interval 61 to 91 %), threshold 80 % | on the line |
| Can the needed calls be picked out from the robot state and the last move? | AUC 0.61 to 0.62 | **no** |

**Why the answers differed** (the same 10 layouts, 283 looks, of which 117 did not confirm): 71 times the model chose another order or grouping of the same work, 25 times something unexpected had happened, 20 times a position was found or corrected, once the question itself made it cautious. So most differences are not about something seen in the pictures. Counted by cause, the pictures mattered in 45 of 283 looks (16 %).

## 3. The short check call

A small call gets the description and targets of the last move and the pictures from before and after it, and is asked only whether the move went as intended. It gives no coordinates. It was tested on the 38 unexpected states in the records.

| Check | Caught | False alarms | Time (median) | Cost each |
|---|---|---|---|---|
| Robot state only (more than 5 mm off target, or an empty jaw) | 42 % | 3 % | about 0 | none |
| Haiku 5.5, effort low | 68 % | 35 % | 0.9 s | $0.0004 |
| Opus 5.6, effort low | 71 % (interval 55 to 83 %) | 14 % | 1.6 s (the agent on the same looks: 4.4 s) | $0.014 |

The first two rows cover all 377 looks. Opus was asked about 114 of them: all 38 unexpected ones and a sample of the others.

**In use it gave little for the time it took.** Of 452 picture checks in the simulator, 21 (4.6 %) changed the next decision. The useful ones are not concentrated at any one kind of moment, so there is no good rule for checking less often. In the "locate" condition the checks took 24 % of the model time. Leaving them out made the agent much cheaper and faster (section 4, "State"). Whether it fails more often is not settled: 12 of 13 successes without and 13 of 13 with checks; earlier, without locating, 3 of 5 and 4 of 5.

**Is 4.6 % at odds with the 14 to 16 % above?** No, the two measure different moments. The checks sit between moves that the planning model had already decided to do in one go, which are the easier ones. The end of every sequence, where the planning model looks for itself, has no check. And a check does not react to a mere difference in order.

## 4. In the simulator

- **Stock:** the agent on `main`, one move per call.
- **Check:** up to 5 moves planned per call, and Opus checks the pictures between the moves.
- **Locate:** check + a fixed opening move + Haiku 5.5 marks the bowls in the first picture meanwhile, and code turns the marks into coordinates for the planning model (error 0 to 11 mm).
- **State:** locate without any picture between the moves. Only the robot's own state is read, which is free: an arm more than 25 mm off its target, or a hand that lost what it held, stops the sequence. The model is told so.

| | Stock | Check | Locate | State |
|---|---|---|---|---|
| **Layouts 0–7:** success | 6/8 | 7/8 | 8/8 | 7/8 |
| Planning calls | 299 | 152 | 137 | 132 |
| Model time (checks included) | 1761 s | 1533 s | 1247 s | 833 s |
| **Layouts 0–12:** success | 11/13 | – | 13/13 | 12/13 |
| Planning calls | 420 | – | 230 | 185 |
| Model time to the first grasp | 686 s | – | **190 s** | **181 s** |
| Model time (checks included) | 2385 s | – | 1992 s | **1058 s** |
| Cost | $11.71 | – | $10.72 (planning $6.48, checks $4.24) | **$4.71** |

- **Shown for "locate":** the time to the first grasp. The criterion fixed before the runs was met on 8 new layouts (lower in all 8).
- **Shown for "state":** cost and model time. Geometric mean of the ratios to stock 0.36 [0.28, 0.49] and 0.38 [0.28, 0.51], lower in 12 of 13 layouts, p < 0.001; where both succeeded 0.31 and 0.31, lower in 11 of 11. The API was faster that day (91 against 80 output tokens per second); by output tokens the ratio of the sums is 0.50, not 0.44. The state check's limits and the instructions also differ from "locate", so the gain over it is not due to the pictures alone. The one failure (layout 5) lost bowls several times; stock failed there too. Details: `results/no-picture-checks-layouts-0-12.md`.
- **Where the gain to the first grasp comes from:** the stock agent's first call, which always ends in the same opening move, takes 186 of its 686 s. Not asking for it saves that much. The rest, about 500 s down to 190 s, comes with being told where the bowls are and with planning several moves per call; "check" alone, without locating, did not shorten this part (layouts 0–7: stock 425 s, check 476 s, locate 104 s).
- **Not shown for "locate":** the total model time. The geometric mean of the ratios is 0.78 (95 % interval 0.58 to 1.03, p = 0.22). Nor can this many episodes say anything about a difference in success.
- **With picture checks, fewer calls hardly made it cheaper.** On layouts 0–12 the planning calls fell by 45 %, and so did their cost ($11.71 → $6.48). The picture checks then cost $4.24, so only 8 % was saved. Without the checks ("state") 60 % was saved: more than the 45 % expected, because the 41 sequences that were stopped in "locate" (4 in "state") had each cost another planning call.
- **Half the calls is not half the time.** "Check" halved the calls (299 → 152), but the output tokens only fell from 142,000 to 123,000: the thinking moved into fewer, longer calls. With sequences and no checks (layouts 3–7) there were even more tokens than with the stock agent (97,000 against 87,000). For Opus 5.6, playing several moves per call has therefore not been shown to save time by itself. In "state", together with locating, the tokens did fall (layouts 0–12: 191,000 → 96,000). rah's records with Fable 5.2 look better than that. This is an open question for the joint experiment.
- Stock and locate ran on different days, at 80 and 90 output tokens per second. Part of the difference in time may be the speed of the API.
- The call limit was 60 for the stock agent on layouts 3–12 and 40 everywhere else. Three episodes used all their calls: stock on layout 5 (60, failed), check on layout 7 (40, failed) and stock on layout 2 (40, succeeded with the last one).
- **"No extra wait" for the locating call holds only here.** The simulator runs slower than real time, so the small call (1.5 to 2.3 s) was always back before the opening move had been simulated. The move itself lasts 0.76 s. In real time the robot would wait about 1.1 s more per episode (at most 1.5 s).
- **The first run of locate (layouts 3–7) succeeded only 2 times out of 5.** The cause was a defect of mine: the model was not told the pose the episode began in. The table shows the rerun after the fix. The paper has to report both.

## 5. Dropped bowls

- In the records only bowls 160 mm wide were dropped: 20 of 67 grasps. Of the other bowls, 0 of 52. Picking them up again took 19 % of the model time in the locate condition.
- To find the cause I played 120 scripted grasps without a model. **Neither the angle of the hand, nor its depth, nor its distance from the middle of the bowl was confirmed as the cause.** We do not write that a tilted grasp drops less.
- **They showed a problem with the layouts instead.** The 55 layouts of `stack_bowls` contain only 8 bowl shapes, all turned the same way. Layouts 2, 4, 5 and 7 have the same shape, and the same grasp almost always ended the same way in all four (15 of 16 combinations). For grasping they are not independent cases.
- So a comparison of methods has to choose its layouts by shape, and needs another object or task as well. **rah's numbers come from layout 0 alone, whose bowl (shape 10) was grasped 8 times in my records and never dropped.** Harder bowls may give another picture.

## 6. How this relates to rah's methods

| | rah | cho |
|---|---|---|
| Question | **How** can the waiting be reduced? | **Why** is a call needed at all? |
| Method | real-time clock, sequences, planning ahead, looking while moving | call audit, locating first |

- **The audit can explain why rah's methods work.** Planning ahead asks for the next motion "assuming this one succeeds". That is nearly the audit's question without pictures. The audit measures how often such an answer is the one the model would have given after looking (89 % of the agreement on repeating). In rah's records 9 of 14 answers planned ahead were used and 5 were dropped by the checks after the motion. Nobody has compared the two directly yet.
- **We shorten different parts of the time.** All five of rah's fast runs spend 15.7 to 19.5 s on two calls before the robot first moves. That is the part that locating first shortens. The two have not been combined yet.
- **What overlaps is not claimed as new.** Sequences are rah's waypoints, and rah has an arrival check too. Locating uses the same geometry as rah's `locate`; the difference is that a small model does it before the planning model is asked, instead of the planning model calling a tool.
- **I propose to leave my picture check out of the combined method,** because of the 4.6 % and of the result of "state". The free check of the robot's state stays. rah's "looking while moving" does the same job without waiting.

Conditions, layouts, timing, costs and the points rah has to decide for the next experiment are in **`joint-design.md`**.

## 7. Limits

- One task, one model, one episode per layout and condition.
- Every look got a single answer without pictures, so the class of an individual look is uncertain. The totals are more reliable.
- The causes and the "unexpected" labels were given by Claude; **no person has checked them.** Fable 5.2 labelled 30 looks independently: it agreed on every one about unexpected or not (only 6 were), but on the four causes only in 73 %.
- Only the 164 looks whose answers differed were labelled. Nobody has looked for unexpected states among the 213 confirming looks, so there may be more than 38, and some "false alarms" of the checks may have been right.
- In 14 % of the scenes the check call passed as "as intended", the answers with and without pictures still clearly differed.
- Layouts 0–12 were seen while the methods were being developed.

## 8. A problem for both of us: three times an arm swung far off

For ordinary moves (about 8 cm and 20 cm) the planner returned very long paths. The left arm made a wide swing, pushed bowls away and stopped 589 mm and 360 mm from its targets. These are 2 of 406 moves of the stock agent. In the check condition the right arm did the same once and ended 520 mm off, and **the picture check did not notice.** rah's arrival check (25 mm) would have caught it, and I have added the same check.

- Where: `agent_traces/20261228T130237Z/layout-6/l4_inspect_transcript.json`, `policy_step` 5 and 22, both left arm.
- The third: `agent_traces/20261228T150810Z/layout-2/l4_inspect_transcript.json`, `policy_step` 7, first move, right arm.
- The paths have 641, 681 and 137 points (the median is 181). The third is short, so **length alone cannot filter them out.**
- The cause is unknown. It may lie in the shared code or in the port, so I have not changed anything.

---
**Added on 2026-12-29 after the review:** the condition "state" (section 4) and "What the idea gives, exactly" (section 1).

**Changed by the review of 2026-12-29**
- Section 2 now gives all three classes, the chance level and the causes. The earlier version gave only the 56 % and could be read as if the pictures had been needed in the other 44 %.
- Section 4 now says where the gain at the start comes from, that fewer calls did not mean fewer tokens, that the call limits differed, and that the locating call would cost about 1 s in real time.
- The review of the code found 11 defects in my tools and in the two small calls. I checked each against the records: none of them changed a number in this document. The fixes are in commit `e9ff404` on branch `cho` (pushed).

**Changed on 2026-12-29 against the version of 12-28**
- Added: locating first (section 4) and dropped bowls (section 5).
- Withdrawn: the calculation that short checks could save up to 39 % of the model time, and the proposal to reject odd plans by the length of their path.
- "What to decide together" moved to the design document.
