# Paper experiments: results

Results of the experiment sweep run from 2026-12-29 to 2027-01-01 with `tools/paper_sweep.py`
on branch `combined`.

- Simulator: Isaac Sim 6.1 through the unofficial RoboDojo port. These numbers are **not
  comparable** with RoboDojo's published results.
- Every episode ran under the real-time clock (`L4_INSPECT_REALTIME=1`), effort `medium`, at
  most 40 model calls, one episode per layout. Task time is simulated time including the time
  the agent spends deciding.
- No two simulations of ours overlapped.
- Costs are estimates from the token counts in the transcripts. Only the Opus 5.6 price was
  checked against the provider's price list; the other prices are unverified.
- One run per layout: differences of a few seconds between methods are within noise.

Methods: `stock` is the baseline (real-time clock only). `combined` is waypoint sequences, grasp
overlay, the `locate` tool, grasp check, planning ahead, look and commit marks, inference-paced
motion and locate-first. `no_*` is `combined` without one part (`no_overlap`: without planning
ahead, look and commit marks and inference-paced motion). `only_*` is the baseline plus one part.

Mean task time is over the successful episodes of that row, so rows with different successes
are not paired comparisons; `ledger.jsonl` has every episode.

## Files

```
docs/paper-experiments/
  README.md       this page: method names, caveats and the result tables
  EPISODES.md     index of all 159 episodes, with a link to each folder
  ledger.jsonl    one line per episode (success, task time, calls, cost by key variable, folder)
  recovery.csv    model calls labelled progress, check or recovery, per episode
  episodes/<stage>/<task>/<model>-<method>-layout<NN>/
      transcript.json   every model call: request, answer, timing, token use
      eval.log.gz       the simulator and agent log of the run
      variant.env       the settings of the run (key entries are variable names, not keys)
      commit.txt        the commit the run started from
      result.json       RoboDojo's result file
      videos/           head.mp4, left_wrist.mp4, right_wrist.mp4
```

Stages: `trial` and `trial_models` (one first try per task and model), `tasks` (combined
against baseline on eight tasks), `models` (Fable and Astra on `stack_bowls`), `ablation`
(`stack_bowls`, removing one part), `ablation2` and `addone` (`stack_blocks`, removing one part
and adding one part), `redo` (`no_locate_first` on other tasks, stopped early).

`recovery.csv` comes from the fixed rules of `tools/label_recovery.py`. No hand corrections were
made; on the one episode read by hand the rules undercounted recovery calls (17 against 23).

Not run or not finished: `build_tower` and `fill_pen_holder` (dropped as too long), the
disturbance cases (dropped), and stage `redo` (`no_locate_first` on the other tasks), which was
stopped after 11 of 36 episodes.

## Tasks: combined against baseline (Opus 5.6, 4 layouts)

| task | method | succeeded | mean task time of successes (s) | mean calls | mean cost ($) |
|---|---|---|---|---|---|
| `stack_bowls` | combined | 4/4 | 104.0 | 16.5 | 0.47 |
| `stack_bowls` | baseline | 4/4 | 183.9 | 26.8 | 0.67 |
| `stack_blocks` | combined | 4/4 | 42.4 | 6.5 | 0.17 |
| `stack_blocks` | baseline | 4/4 | 141.8 | 21.0 | 0.53 |
| `sort_nesting_dolls_by_size` | combined | 4/4 | 145.1 | 15.0 | 0.55 |
| `sort_nesting_dolls_by_size` | baseline | 4/4 | 287.2 | 36.8 | 1.06 |
| `put_bottles_into_dustbin` | combined | 4/4 | 134.0 | 13.2 | 0.52 |
| `put_bottles_into_dustbin` | baseline | 3/4 | 185.7 | 31.0 | 0.81 |
| `general_pickup` | combined | 4/4 | 18.7 | 3.8 | 0.09 |
| `general_pickup` | baseline | 4/4 | 54.8 | 8.5 | 0.19 |
| `align_blocks` | combined | 4/4 | 40.3 | 6.2 | 0.18 |
| `align_blocks` | baseline | 4/4 | 92.8 | 13.0 | 0.35 |
| `swap_blocks` | combined | 3/4 | 82.0 | 18.8 | 0.59 |
| `swap_blocks` | baseline | 3/4 | 208.8 | 39.5 | 1.02 |
| `plug_in_charger` | combined | 4/4 | 170.4 | 24.0 | 0.75 |
| `plug_in_charger` | baseline | 3/4 | 280.8 | 36.2 | 1.21 |

## Models on `stack_bowls` (layouts 22, 19, 18, 13)

| model | method | succeeded | mean task time of successes (s) | mean calls | mean cost ($) |
|---|---|---|---|---|---|
| opus | combined | 4/4 | 104.0 | 16.5 | 0.47 |
| opus | baseline | 4/4 | 183.9 | 26.8 | 0.67 |
| fable | combined | 4/4 | 74.5 | 10.8 | 0.62 |
| fable | baseline | 1/4 | 207.7 | 35.0 | 2.11 |
| astra | combined | 2/4 | 156.3 | 30.8 | 3.03 |
| astra | baseline | 1/4 | 193.1 | 37.5 | 5.08 |

## Ablation by removing one part: `stack_bowls` (Opus 5.6, 8 layouts)

| method | succeeded | mean task time of successes (s) | mean calls | mean cost ($) |
|---|---|---|---|---|
| stock | 7/8 | 194.0 | 28.5 | 0.77 |
| combined | 8/8 | 117.3 | 17.4 | 0.50 |
| no_locate_first | 7/8 | 66.1 | 13.9 | 0.41 |
| no_overlap | 8/8 | 90.5 | 10.0 | 0.29 |
| no_slow | 7/8 | 105.3 | 18.1 | 0.54 |

## Ablation on `stack_blocks` (Opus 5.6, 4 layouts)

| method | succeeded | mean task time of successes (s) | mean calls | mean cost ($) |
|---|---|---|---|---|
| stock | 4/4 | 141.8 | 21.0 | 0.53 |
| only_overlay | 4/4 | 115.8 | 16.2 | 0.43 |
| only_grasp_check | 4/4 | 100.1 | 15.0 | 0.38 |
| only_waypoints | 4/4 | 87.8 | 6.8 | 0.25 |
| only_locate | 4/4 | 76.7 | 17.8 | 0.30 |
| no_locate_first | 4/4 | 48.2 | 10.0 | 0.21 |
| no_overlap | 4/4 | 51.3 | 5.2 | 0.15 |
| no_slow | 4/4 | 50.4 | 7.8 | 0.20 |
| combined | 4/4 | 42.4 | 6.5 | 0.17 |

## Spend by stage (estimate from token counts)

| stage | episodes | $ |
|---|---|---|
| trial | 10 | 5.57 |
| trial_models | 2 | 6.02 |
| tasks | 64 | 36.72 |
| models | 16 | 43.41 |
| ablation | 32 | 15.61 |
| redo | 11 | 4.74 |
| ablation2 | 8 | 1.42 |
| addone | 16 | 5.41 |
| total | 159 | 118.92 |
