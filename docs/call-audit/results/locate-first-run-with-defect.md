# Result (2026-12-28, layouts 3–7, once each, Isaac Sim 6.1 with the unofficial port, RTX 4000 Ada, EPYC 7352, no other simulation)

**A defect in the implementation affected this run. Its total time and success rate are not used as the performance of the method.**

- The defect: the planning model first saw the state after the opening move, so it did not know the real pose the episode began in (hands level, pitch 90 degrees). It took the pose after the opening (45 degrees) for the starting pose and returned there. The task only ends when the arms are back within 20 degrees of the real one.
- As a result layouts 4–7 did not end although all bowls were stacked and both arms had been "returned". On layouts 4 and 7 the model worked out the real starting pose by itself, went there, and the episode ended at once as a success. On 5 and 6 it spent the whole budget repairing a stack that looked fine; on 6 it knocked the stack over.
- The failure on layout 3 has nothing to do with the defect. The arm carried a tilted bowl too low (z 0.93), hit the two stacked bowls and turned one over.
- Measured: success 2/5, 171 calls, model time 1556 s, $8.53 (condition "check": 4/5, 99 calls, 949 s, $4.53).
- The part the defect does not touch: time to the first grasp 288 s -> 74 s (0.26 times, lower in all 5). The criterion fixed beforehand (lower in at least 4, at most 60 %) is met. Position error 1–9 mm, Haiku 1.6–1.9 s, no extra waiting.
- For reference (computed afterwards): the model time until all bowls were stacked and both arms returned was 148, 156, 67 and 136 s on layouts 4, 5, 6 and 7, together 507 s. "Check" took 855 s for these layouts in full. Whether the stacks on 5 and 6 met the success condition cannot be told from the records.
- The idea that opening the jaws less when releasing caused the failures was looked at too, but it did not show clearly in other episodes (fully open 5/5 successes, less open 12/16).
