# First half of stage 2: layouts 3–7, "check" and "pass" (written before the run, 2026-12-28)

> English translation, made on 2026-12-29. The Korean original (in `runs/closedloop-plan-20261228/` on the pod) is the frozen text (its hash was taken before the runs) and has not been changed.

Stage 1 (layouts 0–2) met the criterion. Two things differ from the original plan, both approved by cho.
1. "Check" gets a test of the robot state in front. If the arm that just moved is more than 5 mm off its target, or a jaw reading has newly become 0.00, the planning model takes over at once without a picture check. The reason: in stage 1 the picture check missed an arm that was 520 mm off.
2. Only layouts 3–7 first, instead of 3–12. This is because of the cost, and because these layouts had many unexpected states, so that a use of the check would show easily. **They were picked for having many problems, which favours the check.**

**Run.** Both conditions once per layout, 10 episodes in all. Opus 5.6 medium, check Opus 5.6 low. Up to 40 planning calls and 60 checks. To spread differences in API speed over the conditions, the order is check (3, 4), pass (3, 4), pass (5, 6, 7), check (5, 6, 7).

**Measured.** Success, model time (planning model + checks), number of calls, cost. In "check": number of stops and their reasons, and whether the plan changed after a stop. In "pass" the places where the state test would have stopped are only recorded.

**How to read the result.**
- If pass succeeds as often as check with a shorter model time: these data cannot justify the picture check.
- If check succeeds at least 2 times more: taken as a sign that the check is useful, and extended to layouts 8–12.
- In between: no conclusion; we speak only about the content of the stops.
- With one episode per layout, no statistical claim about a difference in success is made in any case.
- Stock (existing records) had 3/5 successes and a model time of 1104 s. Its limit was 60 calls.
