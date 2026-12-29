# Two ways to shorten the search for positions, compared (written before asking, 2026-12-28)

> English translation, made on 2026-12-29. The Korean original (in `runs/locate-20261228T170926Z/` on the pod) is the frozen text (its hash was taken before the runs) and has not been changed.

Without the simulator, using only recorded early questions of the stock agent (Opus 5.6 medium). Limit $4.

**Pointing (no. 3).** Opus 5.6 low and Haiku 5.5 low each get the first head-camera picture of the 13 layouts, twice. The answer gives for every bowl the pixels of the centre, the left end and the right end of the rim. Code computes the coordinates from the camera position and lens values (simulator settings), assuming a rim height of 0.82 m for all bowls (really 0.820–0.825). The true positions are used for scoring only.

**Low.** 22 questions that took more than 12 s on average and lie in the first four steps are asked twice again with only the effort changed to low.

**Telling the positions.** Those of the same questions that lie in steps 1–3 are asked twice at medium, with the bowl positions computed from pointing (Opus, first answer) added as text. This shows whether no. 3 really reduces the planning model's thinking. The added text states the real median error of pointing, rounded up to whole cm.

**Compared with.** The 3 medium answers to the same question (1 recorded + 2 repetitions). The speed of the API may vary with the time of day, so the output tokens are looked at together with the time.

**Measured**
- Pointing: error of the centre (mm), number of bowls found, time, cost.
- Answers: output tokens, time, share going the same way as the medium answers, aiming error. The aiming error is computed for answers that aim at the left or right rim of a bowl: the distance between the point aimed at and the true rim point (one radius from the centre along x).

**Verdict**
- Pointing: usable if all bowls are found and the median error is 15 mm or less.
- Low and telling the positions: paired by question; worth a test in the simulator if the tokens are at most half of medium and the mean aiming error grows by no more than 5 mm.
- There are only about 20 questions, so nothing is said about small differences in accuracy.
