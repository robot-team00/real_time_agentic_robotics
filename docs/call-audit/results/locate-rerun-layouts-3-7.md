# Result: rerun with the starting pose told to the model (2026-12-29, layouts 3–7, once each)

Isaac Sim 6.1 with the unofficial port, RTX 4000 Ada, EPYC 7352, no other simulation (checked before the start and after the end). Commit 3cab5ba. The conditions compared with (check, stock) are records of 12-28. Table in `table.txt`, records by step in `steps.txt`, breakdown of the time in `where.txt`.

| Layouts 3–7, sums | Stock | Check | Locate |
|---|---|---|---|
| Success | 3/5 | 4/5 | 5/5 |
| Model time (s) | 1104 | 949 | 724 |
| - to the first grasp | 284 | 288 | 78 |
| - after it | 821 | 661 | 647 |
| Planning calls | 192 | 99 | 82 |
| Cost | $5.54 | $4.53 | $3.97 |

- The criterion fixed beforehand (time to the first grasp lower in at least 4 and at most 60 % in sum) is met: lower in all 5, 27 % in sum. In the first run with the defect it was also lower in all 5, 26 %.
- Total model time: 0.76 times "check", by layout 0.64, 1.29, 0.70, 0.68, 0.56. 0.66 times stock, by layout 0.37, 1.19, 0.38, 0.42, 1.32. With only 5 layouts no difference in total time or success is claimed.
- Of the 225 s saved against "check", 210 s are before the first grasp. After it there is hardly any difference (661 -> 647 s).
- The speed of the API is not the reason: 91 against 93 output tokens per second.
- Calls spent after all bowls were stacked and both arms were back: 0 in all 5. The defect did not appear again.
- Position error 1–11 mm (15 bowls), Haiku 1.5–2.3 s, no extra waiting.
- What is left: on layouts 4 and 7 a carried bowl slipped and fell, and picking it up and placing it again took about 90 s each (11 and 10 calls). The same happened in "check" on layout 4.

Limits: one episode per layout. The conditions compared with were recorded a day earlier. These layouts were seen while the method was made, and this is their second run in this condition. The first run (2/5) counts as invalid because of the defect and is not pooled, but the paper reports it.
