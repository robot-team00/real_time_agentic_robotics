# Hand-off for writing the paper

Written on 2027-01-01 at the end of the experiment stage, for the session that writes the paper.
Read this page first, then `README.md` (result tables) next to it. Work continues on branch
`combined` and its successors; branches `rah` and `cho` are not updated any more.

## What the paper is about

Making an LLM-driven robot agent fast enough under a real-time clock. The agent
(`RoboDojo/XPolicyLab/policy/GPT_6_Astra_Direct_EEF/`) looks at camera pictures and calls the tool
`move_eef`; RoboDojo's Cartesian planner turns targets into joint paths. Under
`L4_INSPECT_REALTIME=1` the simulator keeps running while the model decides, so deciding time is
task time. The baseline spends most of its task time standing still: on `stack_blocks`, 131.8 s
of 141.8 s is waiting for the model (21 calls at about 6.3 s).

The **combined method** puts both authors' techniques together:

| Technique | Setting | What it does |
|---|---|---|
| Waypoint sequences | `L4_INSPECT_RT_WAYPOINTS=10` | one model call sends up to 10 moves, with a guard that stops a sequence that ends off target |
| Grasp overlay | `L4_INSPECT_RT_OVERLAY=1` | marks the grasp point in the pictures |
| `locate` tool | `L4_INSPECT_RT_LOCATE=1` | the model names a pixel, code returns the world position (ray from the calibrated camera cut with a plane; no depth sensor) |
| Grasp check | `L4_INSPECT_RT_GRASP_CHECK=1` | stops a sequence when closed jaws hold nothing |
| Planning ahead | `L4_INSPECT_RT_AHEAD=1` | the next call is made while the current moves still play |
| Look and commit marks | `L4_INSPECT_RT_LOOK=1` | the model marks where in a sequence it wants a fresh look |
| Inference-paced motion | `L4_INSPECT_RT_SLOW=1` | moves played while a call is open are slowed (at most 3 times) so the robot arrives about when the answer does |
| Locate-first (cho) | `L4_INSPECT_LOCATE_FIRST=1` | a fixed opening move plays without the planner while a small Haiku 5.5 call points at the objects in the first picture |

Descriptions by the authors: `REALTIME_METHODS.md` (rah's variants), the agent's `README.md`
(settings table), and on branch `cho` the folder `docs/call-audit/` (locate-first and the audit of
informative calls; not copied to this branch).

## What was run

159 episodes, 2026-12-29 to 2027-01-01, with `tools/paper_sweep.py`. One episode per layout,
effort `medium`, at most 40 model calls, real-time clock on. Planner models: Claude Opus 5.6
(main), Claude Fable 5.2 and `gpt-6-astra` through the OpenAI Responses API (comparison).
Estimated spend $118.92 of a $200 limit.

| Stage | What | Episodes |
|---|---|---|
| `trial`, `trial_models` | first try of the combined method per task and per model | 12 |
| `tasks` | combined against baseline, Opus, 8 tasks, 4 layouts | 64 |
| `models` | combined against baseline, Fable and Astra, `stack_bowls`, 4 layouts | 16 |
| `ablation` | `stack_bowls`, Opus, 8 layouts: remove one part | 32 |
| `ablation2`, `addone` | `stack_blocks`, Opus, 4 layouts: remove one part, and baseline plus one part | 24 |
| `redo` | `no_locate_first` on other tasks; stopped after 11 of 36 | 11 |

Every episode's transcript, log, settings, result file and videos are in `episodes/`;
`EPISODES.md` is the index and `ledger.jsonl` the machine-readable list.

## Findings the data supports

All numbers: Isaac Sim 6.1 through the unofficial RoboDojo port, not comparable with RoboDojo's
published results. No two simulations of ours overlapped.

1. **The combined method is faster than the baseline on every task.** Opus, 8 tasks: combined
   succeeded in 31 of 32 episodes, the baseline in 29 of 32. Paired mean task time (layouts where
   both succeeded), combined as a share of baseline: `stack_blocks` 30 %, `general_pickup` 34 %,
   `align_blocks` 43 %, `swap_blocks` 45 % (2 layouts), `sort_nesting_dolls_by_size` 51 %,
   `stack_bowls` 57 %, `plug_in_charger` 63 % (3 layouts), `put_bottles_into_dustbin` 71 %
   (3 layouts). Recompute paired means from `ledger.jsonl`; the tables in `README.md` are means
   over each row's own successes.
2. **It also costs less per episode**, because it makes fewer calls (for example `stack_blocks`
   $0.17 against $0.53).
3. **Two techniques each cut task time clearly by themselves** (`stack_blocks`, 4 layouts, all
   episodes succeeded, both faster than the baseline on every layout):
   the `locate` tool alone 76.7 s (46 % less than the baseline's 141.8 s) and waypoint sequences
   alone 87.8 s (38 % less). They work on different things: waypoint sequences cut the number of
   calls (21.0 to 6.8) while each call gets longer (11.1 s waiting per call); `locate` leaves the
   number of calls (17.8) but shortens each (3.8 s against 6.3 s). Grasp check alone: 100.1 s.
   Overlay alone: 115.8 s, slower than the baseline on one layout.
4. **Removing any one of locate-first, the overlap group or inference-paced motion changes
   little.** `stack_blocks`: 48.2, 51.3 and 50.4 s against 42.4 s for the full method, within
   noise for four layouts. `stack_bowls` (8 layouts): no consistent order; the full method's mean
   (117.3 s) is pulled up by three long episodes.
5. **With other models the combined method helps success, not only time.** `stack_bowls`,
   4 layouts: Fable combined 4/4 (74.5 s) against baseline 1/4; Astra combined 2/4 against
   baseline 1/4. Most baseline failures there are the 40-call cap, so they depend on that cap.
6. **By the labelling rules, the share of task time spent recovering from mistakes is about the
   same** for combined and baseline (13 % and 14 %, Opus, `tasks` stage): the saving comes from
   fewer and shorter ordinary calls, not from fewer mistakes.

## What the data does not support

- **Inference-paced motion is the one technique the literature search found new, and its own
  effect is not shown.** Without it the time was 8 s longer on `stack_blocks` and longer on 5 of
  8 `stack_bowls` layouts with one failure. That is a hint, not a result. By design it does not
  shorten the task; it turns standing still into slow motion. A claim for it needs either more
  runs or a different measure (for example time the robot stands still).
- One run per layout and 4 to 8 layouts per cell: no confidence intervals. Differences under
  about 20 % between variants should not be claimed.
- The add-one ablation is one task only. That `locate` beats waypoint sequences (77 s against
  88 s) is not settled.
- Locate-first: mixed. It helped on `stack_blocks` and `sort_nesting_dolls_by_size` and did not
  help on `stack_bowls`.
- The Astra and Fable comparison is one task, and Astra's failure causes were not read.

## Known failure mode

The Cartesian planner sometimes reaches a pose with an arm in a flipped or folded joint
posture, after which many poses are unreachable and the agent spends its calls unfolding. Seen
with the combined method and with the baseline (`swap_blocks` layout 1, the Fable trial, the
dropped `fill_pen_holder` trial). It belongs in the limitations section. There is no guard
against it in the code.

## Related work

From a literature search done through model-written summaries. **Every identifier and number
below must be checked against the paper itself before it is cited.**

| Technique | New? | Closest work found |
|---|---|---|
| Waypoint sequences with arrival guard | no | FlashRUA 2612.13580, JustRUA 2611.16009, Native-RUA 2612.28879, ChunkAct 2610.18874 |
| Planning ahead | no | AsyncRUA 2612.35234, PACE 2608.03034, Speculative Actions 2510.04371, VLASH 2512.01031 |
| `locate` tool | no | MXI-RoboICL 2612.31854, Native-RUA, Agent as Policy 2609.12541, JustRUA |
| Grasp overlay, finger-gap check | no | MXI-RoboICL, JustRUA, FlashRUA |
| Look and commit marks | partly | FlashRUA keyframe gates, RA-RT 2611.40946, AsyncRUA, DoReMi 2307.00329 |
| Locate-first | partly | Agent as Policy, ForceDuplex 2612.36391, Fast-RUA 2612.06021, Robo-Harness K1 2609.29389 |
| Audit of informative calls (cho) | partly | SpecRUA 2612.14929, ChunkAct, CARE-PO 2611.12125, One More Look 2612.18240 |
| Inference-paced motion | none found | nearest: Path-preserving Time Scaling 2611.01390 (only speeds up), StreamingRUA 2612.37232, PACE |

Time reductions reported by others, same agent with the clock running (task time as a share of
their baseline): RA-RT about 38 %, StreamRUA 2612.26902 about 60 %, AsyncRUA 69 to 78 %, SpecRUA
81 to 82 %. Not comparable because of a paused clock or a different measure: FlashRUA, ChunkAct,
PACE, RTC, VLASH. Ours, for orientation: 30 to 71 % across eight tasks.

Public figures found in one web search (aggregator and news pages, vendor-reported): RoboDojo Sim
Opus 5.6 82.2 %, "GPT-6.3 Astra" 75.5 %, Fable 5.2 64.9 %. It is not confirmed that our
`gpt-6-astra` is that model.

## To do before or while writing

- Check every cited paper (identifier, claim, number) against the paper.
- Verify the prices of Fable, Haiku and Astra; only Opus 5.6 ($4 / $20 per million tokens in and
  out, $0.20 cache read, $5 cache write) was checked. Prices are in `tools/paper_sweep.py`
  (`PRICES`) and `tools/analyze_transcript.py`.
- Recovery labels (`recovery.csv`) are from fixed rules only. On the one episode read by hand
  the rules undercounted (17 against 23 calls). Hand corrections go into `OVERRIDES` in
  `tools/label_recovery.py`.
- Read the failed episodes not yet read: Astra's, and `swap_blocks` layout 2 baseline.
- Decide how to present inference-paced motion given the evidence above.
- cho has not seen the plan or these results.
- Possible extra runs if the budget is used (about $81 left of $200): repeat the add-one ablation
  on a second task; second runs per layout for the remove-one ablation.

## How to rerun or extend

```bash
cd "$RTAR_AUTHOR_DIR"
python tools/test_realtime_variants.py                 # free, about 1 minute
python tools/paper_sweep.py <stage> --dry-run          # lists what would run
python tools/paper_sweep.py <stage>                    # paid; appends to runs/paper/ledger.jsonl
python tools/label_recovery.py --ledger --csv out.csv  # recovery labels
```

Stages and methods are defined at the top of `tools/paper_sweep.py` (`CONDITIONS`, `episodes`).
The sweep skips episodes already in its ledger, takes turns with the other author's simulation,
and stops at a spending limit. Keys are read by `with-keys` from the author's `.env`
(`ANTHROPIC_API_KEY_RAH`, `ANTHROPIC_API_KEY_CHO`, `OPENAI_API_KEY_RAH`); the file
`runs/paper/USE_SECOND_KEY` makes the sweep use the second Claude key. The working ledger
`runs/paper/ledger.jsonl` is on the pod only; the copy here has the same rows with relative
paths.

## Suggested outline

1. Introduction: agentic robot control stands still while it thinks; the real-time clock makes
   that visible.
2. Related work (table above, after checking).
3. Method: the agent, the clock, the eight techniques grouped as fewer calls (waypoint
   sequences, grasp check), shorter calls (`locate`, overlay, locate-first) and using the
   waiting time (planning ahead, look and commit marks, inference-paced motion).
4. Experiments: set-up and its limits; main table (8 tasks); where the time goes (waiting
   against moving, calls against time per call); add-one and remove-one ablations; three models.
5. Limitations: one run per layout, unofficial simulator port, the flipped-arm failure, the
   40-call cap, estimated costs.
