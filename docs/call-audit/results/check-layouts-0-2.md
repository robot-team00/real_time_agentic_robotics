# Result of stage 1 (layouts 0–2, condition "check", 2026-12-28)

Isaac Sim 6.1 with the unofficial port, RTX 4000 Ada, EPYC 7352, no other simulation before or after. Numbers from `look.txt` and `compare.txt`.

- Success 3/3. Model time 584 s (planning model 489 + checks 96), stock 657 s. The criterion fixed beforehand is met.
- Planning calls 107 -> 53. Cost $3.18 -> $2.77. By layout: 0 went from 181 to 133 s, 1 from 197 to 253 s, 2 from 278 to 199 s.
- The planning calls longer than 12 s add up to 238 -> 237 s, unchanged. What shrank were the short calls.
- 5 of 63 checks stopped the sequence (all `minor_deviation`). The next plan was clearly different once (layout 1, call 13), slightly different once (layout 2, call 8) and nearly the same three times.
- Missed: layout 2, call 7. The path of the right arm had 137 points and ended 520 mm and 109.5 degrees off target. The check let it pass ("moved back out of the workspace"). A test of the arrival error would have caught it.
- Layout 2, call 2: the grasp slipped, but the check right after the jaws closed let it pass. The planning model noticed after the lift.
