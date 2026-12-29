# Result of stage 2a: layouts 3–7, "check" and "pass" (2026-12-28)

"Pass" is the control: the planning model gets the same instructions as in "check", but nothing is checked and every sequence plays to its end.

Isaac Sim 6.1 with the unofficial port, RTX 4000 Ada, EPYC 7352. No other simulation before or after any of the four batches. The table is in `table.txt`.

- Success: stock 3/5 (existing records), check 4/5, pass 3/5. Model time 1104 / 949 / 1042 s. Planning calls 192 / 99 / 109. Cost $5.54 / $4.53 / $4.06.
- By the criterion fixed beforehand this is "in between": check succeeded only one time more, so no conclusion is drawn.
- Causes of failure: pass on layouts 4 and 5 used up nearly all 800 environment steps (788, 797) and gave up. Check on layout 7 reached the limit of 40 calls (at step 522, while putting down the third bowl). The limit of the stock agent was 60.
- 89 picture checks, 7 stops (6 by the pictures, 1 by the state). The plan after it was clearly different 3 times (layout 4 call 11, layout 5 call 9, layout 6 call 0) and nearly the same 4 times.
- In "pass" the state check would have stopped at 6 places. At 5 of them the jaws had been closed on purpose to push a bowl; at 1 (layout 5, call 13) the bowl had slipped out.
- One path was longer than 137 points: pass, layout 5, call 14 (142 points). It reached its target (0.1 mm).

## Together with stage 1: 8 layouts (in stage 1 the check had no state check)
- Success: stock 6/8, check 7/8.
- Planning calls 299 -> 152, ratio 0.51 (95 % interval 0.35–0.77, bootstrap over layouts).
- Model time 1761 -> 1533 s, ratio 0.87 (0.64–1.25): it cannot be said to have fallen.
- Calls of up to 12 s add up to 1258 -> 750 s, the checks add 221 s, calls longer than 12 s add up to 503 -> 562 s.
- In "check", 26 long calls took 562 s, 350 s of it in the first four steps (working out where the bowls are). The rest are mostly second attempts at a grasp.
