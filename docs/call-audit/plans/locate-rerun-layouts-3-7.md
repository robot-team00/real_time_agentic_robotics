# Rerun, after the fix that tells the starting pose (written before the run, 2026-12-28)

> English translation, made on 2026-12-29. The Korean original (in `runs/closedloc-plan-20261228/` on the pod) is the frozen text (its hash was taken before the runs) and has not been changed.

The first run (`closedloc-20261228T173109Z`) counts as invalid because of the defect that the planning model did not know the real starting pose. One thing was fixed: the text added to the first observation gives the pose the episode began in (position, angles and gripper of both arms). Locating, opening move, picture check and all other settings are unchanged.

**The run, the comparison, what is measured and how to read it are as in `../plans/locate-first-run.md`.** Layouts 3–7, once each, limit 40 calls. The result of the first run is not hidden but reported as well; the two runs are not pooled.

One more thing is measured: the number of calls spent after all bowls were stacked and both arms were back (whether the defect is really gone).
