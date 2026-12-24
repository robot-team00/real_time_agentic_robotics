# Real-time methods for the LLM agent (branch `rah`)

State on 2026-12-24. This file is the hand-off for combining with the other author's work: what
was built on this branch, how to switch each part on, what was measured, and what is still open.

All numbers below come from Isaac Sim 6.1 with the unofficial RoboDojo port, on a pod with an
NVIDIA RTX 4000 Ada (20 GB) and an AMD EPYC 7352, with no other simulation running, with Claude
Fable 5.2 at effort `medium`. They are single episodes unless a count is given, and they are not
comparable with RoboDojo's published results.

## The setting

- Agent: `RoboDojo/XPolicyLab/policy/GPT_6_Astra_Direct_EEF/`. The model calls `move_eef` with
  absolute world-frame grasp-point targets; RoboDojo's Cartesian planner makes the joint path.
  No VLA and no orchestrating agent: a direct policy with a few very simple tools.
- **Real-time clock** (`L4_INSPECT_REALTIME=1`). Stock RoboDojo pauses physics while the model is
  called. With the clock on, the simulator is stepped 25 times for every second the agent spends
  deciding, with the robot holding its last command, and the task's step limit becomes a time
  budget (`L4_INSPECT_REALTIME_BUDGET_S`). Task time = control steps used / 25.
  `L4_INSPECT_REALTIME_VIDEO=1` records a video frame on every waiting step.
- **Task**: `stack_bowls` ("Stack the three bowls together"), budget 800 s. It is the first task
  on which the baseline succeeded in real time. On `plug_in_charger` the baseline failed three
  times in real time (budgets 400 s, 400 s, 1,200 s) while the combined method succeeded once.

## Methods and their switches

Every switch is an environment variable, off by default, fixed for a whole episode (the tools and
the system message may not change between calls). The table in the agent's `README.md` has the
exact wording; the code is `realtime.py` (tools, prompt text) and `policy.py` (control logic).

| Method | Switch | What it does |
|---|---|---|
| Waypoint sequences | `L4_INSPECT_RT_WAYPOINTS=N` | One `move_eef` call carries up to N waypoints, played without a call in between. |
| Grasp-point overlay | `L4_INSPECT_RT_OVERLAY=1` | A cross at each arm's grasp point in every image, with its pixel in the text. |
| `locate` tool | `L4_INSPECT_RT_LOCATE=1` | Pixels in, world positions out, by two-view triangulation or one view and a height. RGB and calibration only, no depth sensor. |
| Grasp check | `L4_INSPECT_RT_GRASP_CHECK=1` | A sequence stops by itself when closed jaws hold nothing. |
| Arrival guard | `L4_INSPECT_RT_GUARD_MM` | A sequence stops when a step ends more than 25 mm from its target. |
| Planning ahead | `L4_INSPECT_RT_AHEAD=1` | Once a motion is accepted, the next call is made at once on the assumption that it succeeds; the reply is used if the checks pass, dropped otherwise. |
| Look and commit marks | `L4_INSPECT_RT_LOOK=1` | A sequence names the step after which the next pictures are taken (`look_after`) and the first step that may not start before the answer is there (`commit_from`). The robot plays the steps in between during the call. The answer is `proceed` or a motion that replaces the rest. |
| Inference-paced motion | `L4_INSPECT_RT_SLOW=1` | Steps played while a model call is open are slowed (at most `L4_INSPECT_RT_SLOW_MAX`, default 3 times) so that the robot arrives about when the answer is expected. |
| `repeat` tool | `L4_INSPECT_RT_REPEAT=1` | Replays moves already executed in the episode at another place: each move is shifted by the anchor (old point, new point) it was nearest to, and mirrored for the other arm when asked. |
| Self-paced effort | `L4_INSPECT_RT_PACE=1` | The model marks its next decision `routine` or `careful`; the next call runs at low or base effort. Dropped: the model marked every step `careful`. |

"Combined" below means waypoints + overlay + `locate` + grasp check + guard.

## Results on `stack_bowls`, real time

| Condition | Episodes | Success | Task time | Waiting | Moving | Calls | Cost per episode |
|---|---|---|---|---|---|---|---|
| Baseline | 2 | 2/2 | 136 s, 151 s | – | – | 27, 23 | $1.07, $1.02 |
| Combined (6 waypoints) | 2 | 2/2 | 110 s, 73 s | – | – | 10, 8 | $0.56, $0.39 |
| Combined + planning ahead (+ self-paced effort, no effect) | 1 | 1/1 | 64 s | 48 s | 16 s | 14 | $0.56 |
| Combined (10 waypoints) + ahead + look marks + `repeat` | 1 | 1/1 | 58.2 s | 44.5 s | 13.7 s | 13 | $0.60 |
| The same + inference-paced motion | 1 | 1/1 | 39.6 s | 22.6 s | 17.0 s | 8 | $0.37 |

How to read it:

- With one or two episodes per condition, differences of a few seconds are not established. The
  drop from 58.2 s to 39.6 s comes mostly from the model needing 8 calls instead of 13 in that
  episode (one call instead of three to recover from an unreachable carry, and the whole second
  bowl planned in one call while the first was being placed), not from the slower motion.
- Inference-paced motion does not shorten the task by design. Its purpose is that the robot moves
  gently during inference instead of hurrying and then standing still: safer motion, and a robot
  that visibly is not stuck. Report idle time (robot standing still) next to task time.
- `repeat` was offered in the last two runs and the model never called it: it wrote the mirrored
  sequence for the second bowl itself. The tool is tested offline only.

## Where the time goes

- Under the real-time clock 75–96 % of the task time of the baseline is waiting for the model.
- Per call: a start delay before the reply begins (about 1.1–3.3 s, present at any effort),
  thinking (0–6 s on this task) and writing the tool call (up to about 2.8 s).
- The start delay grows with the request: 1.68 s + 0.13 s per MB over 398 calls (r = 0.72),
  because every image is sent again with each call.
- Hiding calls behind motion is capped by the motion time (14–17 s here), which is far less than
  the model time of the earlier runs (56–66 s). Fewer blocking calls is the larger lever.
- In the 39.6 s run, 15.7 s of the 22.6 s of waiting are the first two calls (`locate`, then the
  first sequence), before the robot has moved at all.

## How the overlap is simulated

Model calls are made synchronously inside the simulator's process. A call that would run while the
robot moves (planning ahead, a look) is made at the moment its request would leave; the clock then
charges only the part of its latency that the motion played since did not cover
(`chunk.meta["realtime_charge_s"]` in `policy.py`, read in `inspect/deploy.py`). The transcript
records for such a call `look` or `ahead` (`pending`, `used`, `dropped`), the overlap in seconds
and the step at which it was used. For inference-paced motion the robot paces itself by the mean
latency of the last three calls, and the latency of the open call caps the slowdown, standing in
for "speed up again once the answer is there".

## Reproduce

```bash
# free: unit tests, then one simulated episode against the local stand-in for the Claude API
python tools/test_claude_client.py
python tools/test_realtime_variants.py
L4_INSPECT_REALTIME=1 L4_INSPECT_REALTIME_BUDGET_S=300 L4_INSPECT_RT_WAYPOINTS=10 \
  L4_INSPECT_RT_OVERLAY=1 L4_INSPECT_RT_LOCATE=1 L4_INSPECT_RT_GRASP_CHECK=1 L4_INSPECT_RT_AHEAD=1 \
  L4_INSPECT_RT_LOOK=1 L4_INSPECT_RT_REPEAT=1 L4_INSPECT_RT_SLOW=1 \
  tools/agent_offline_run.sh stack_bowls --script look --moves 6 --think-s 2

# paid (about $0.40-0.60): the 39.6 s condition, one episode, with video
tools/run_rt_episode.sh realtime-look-slow stack_bowls L4_INSPECT_MAX_LLM_CALLS=40 \
  L4_INSPECT_REALTIME=1 L4_INSPECT_REALTIME_BUDGET_S=800 L4_INSPECT_REALTIME_VIDEO=1 \
  L4_INSPECT_RT_WAYPOINTS=10 L4_INSPECT_RT_OVERLAY=1 L4_INSPECT_RT_LOCATE=1 \
  L4_INSPECT_RT_GRASP_CHECK=1 L4_INSPECT_RT_AHEAD=1 L4_INSPECT_RT_LOOK=1 L4_INSPECT_RT_REPEAT=1 \
  L4_INSPECT_RT_SLOW=1

# labels (waiting / moving / moving with inference running, clock, totals, note) on the recording
python tools/label_rt_video.py <transcript.json> <recorded cam_head mp4> <out.mp4> "title"
```

`tools/run_rt_episode.sh` writes `runs/rt-<task>-<name>-<time>/` (git-ignored) with the log, the
summary and the path of the transcript; `tools/analyze_transcript.py` prints the per-call timing.

## Related work found (abstract-level searches, not verified against the full papers)

- Planning ahead is covered by SpecRUA (arXiv 2612.14929); it is kept as a component, not claimed.
- Executing while the tool call is still being written: StreamRUA (2612.26902), GhostShell
  (2508.05298). Not implemented here.
- Nearest to look and commit marks (the model itself schedules when it looks and where the robot
  must wait): RA-RT (2611.40946), ARP-Agent (2611.05155), Reflex First, Reflect Later (2506.07223).
  No paper with the same mechanism was found.
- Nearest to `repeat` (replaying the agent's own moves re-anchored within an episode): ViReSkill
  (2509.24219), RTGR (2612.20904), DiMuRe (2611.04226). No paper with the same mechanism was found.
- No search was made yet for inference-paced motion.

## Open

- Repeat each condition (about $0.40–1.00 per episode) before any claim about differences.
- The first two calls (about 16 s) are the largest remaining wait.
- The model sends an unreachable carry for the left arm in most episodes; telling it each arm's
  reach would likely save the recovery calls.
- `repeat` needs a task with more repetitions, or a stronger prompt, to be exercised by the model.
- `tools/analyze_transcript.py` does not yet report waiting steps, overlap or idle time.
- Tasks other than `stack_bowls` and `plug_in_charger` have not been run in real time. Conveyor
  tasks are excluded. RUABench was tried and given up: this pod simulates it at 0.54–0.67 times
  real time, so its 1x tier cannot be met here.
