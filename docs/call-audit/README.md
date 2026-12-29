# Model-call audit: documents (cho)

Start with these two:

- [summary.md](summary.md): what was done and found so far.
- [joint-design.md](joint-design.md): draft design of the joint experiment. Section 1 lists what rah has to decide. Nothing in it has been run yet.
- [related-work.md](related-work.md): the closest papers and what can still be claimed as new.
- [check_30_scenes.html](check_30_scenes.html): sheet for a person to check 30 recorded scenes, one question each. GitHub does not display it: download it and open it in a browser, then send the copied answers to cho. Claude's labels for these scenes are left out on purpose until the answers are in.

All numbers come from Isaac Sim 6.1 with the unofficial RoboDojo port and are not comparable with RoboDojo's published results. The labels of causes were given by Claude and have not been checked by a person.

| Step | Plan, written before the run | Result |
|---|---|---|
| Audit of the stock agent's calls, layouts 3-12 | [plan](plans/main-audit.md), [change](plans/main-audit-deviation.md) | [summary, section 2](summary.md) |
| Picture check between moves, layouts 0-2 | [plan](plans/check.md) | [result](results/check-layouts-0-2.md) |
| Picture check and no check, layouts 3-7 | [plan](plans/check-and-pass-layouts-3-7.md) | [result](results/check-and-pass-layouts-3-7.md) |
| Finding the bowls first, on recorded pictures | [plan](plans/pointing-offline.md) | [result](results/pointing-offline.md) |
| Finding the bowls first, first run (invalid, defect) | [plan](plans/locate-first-run.md) | [result](results/locate-first-run-with-defect.md) |
| The same, rerun on layouts 3-7 | [plan](plans/locate-rerun-layouts-3-7.md) | [result](results/locate-rerun-layouts-3-7.md) |
| The same, layouts 0-2 and 8-12 | [plan](plans/locate-layouts-0-2-and-8-12.md) | [result](results/locate-layouts-0-2-and-8-12.md) |
| The same without picture checks, layouts 0-12 | [plan](plans/no-picture-checks-layouts-0-12.md) | [result](results/no-picture-checks-layouts-0-12.md) |
| When checks helped, and why bowls were dropped | none, exploratory | [result](results/checks-and-drops.md) |
| Dropped bowls: angle and depth of the grasp | [plan](plans/grasp-angle-and-depth.md), [addition](plans/grasp-angle-and-depth-addition.md) | [result](results/grasp-angle-and-depth.md) |
| Dropped bowls: distance of the hand from the centre | [plan](plans/grasp-distance.md) | [result](results/grasp-distance.md) |

The plans are translations. The Korean originals, the raw records and the analysis scripts are in `/workspace/authors/cho/runs/` and `/workspace/authors/cho/agent_traces/` on the pod, which git ignores. The tools are in `tools/` (`audit_replay.py`, `audit_analyze.py`, `grasp_trials.py`).
