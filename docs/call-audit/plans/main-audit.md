# Draft plan of the main experiment (2026-12-28)

> English translation, made on 2026-12-29. The Korean original (in `runs/analysis-20261228/` on the pod) is the frozen text (its hash was taken before the runs) and has not been changed.

A draft written after the pilot (stack_bowls, layouts 0, 1, 2). It is fixed before new data are collected.

## Settings
- stack_bowls, layouts 3–12 (10 new ones), P0 (the stock policy), Claude Opus 5.6, effort medium, at most 60 calls per episode
- 4 answers per scene: 1 from the real run, 2 repetitions of the same question, 1 answer without looking (`expected`)
- Main criterion: same action + same direction. The other criteria (action, place) are reported as well.

## Hypotheses
- M1: the share of answers without looking that equal the answers with looking is at least 70 % of the share of answers with looking that equal each other. (Pilot: 82, 73, 81 %)
- M2: where the images were needed, unexpected states are more frequent than finding or correcting a position. (Pilot 13 : 6)
- M3: in at least 80 % of the unexpected states the arrival error is 5 mm or less. That means a check of the arrival alone does not catch them. (Pilot 13/13, all 2 mm or less)
- The original H1 (at least 60 % confirming calls) was 50 % in the pilot. It is reported as it is.

## Labels of the causes
Unexpected state / finding or correcting a position / choice of order or grouping / caution because of the question. Claude makes a draft; cho labels 30 random ones without seeing the draft, and the agreement is reported.

## Cost and rules for stopping
- About $3.5 per episode (measured in 2b). Two batches of five, about $17.5 per batch, limit $22.
- Stop and report after the first 5. If 3 or more of the 5 fail, do not go on.
