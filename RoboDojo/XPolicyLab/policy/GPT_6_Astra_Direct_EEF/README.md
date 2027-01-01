# GPT_6_Astra_Direct_EEF

**Contributor:** RoboProbe / RoboDojo Team | **Paper:** An Unexpected Robot Policy: Early Evaluations of GPT-6 Astra on RoboDojo and Beyond | **arXiv:** https://arxiv.org/abs/2609.24170 | **Original code:** https://github.com/RoboProbe/RoboProbe

Evaluation-only, RGB-only GPT-6 Astra agent. The model (`L4_INSPECT_PLANNER=astra`, model id `gpt-6-astra`) calls one `move_eef` tool that names world-frame grasp-point dimensions. RoboDojo's local Cartesian planner turns those poses into time-aligned joint paths. There is no VLA checkpoint and no training entry. Shared Inspect runtime lives in `inspect/`.

Shared conventions — argument meanings, checkpoint naming, split-machine deployment, `EVAL_ENV_TYPE` — are documented in the [XPolicyLab README](../../README.md). Official results: [RoboDojo LeaderBoard](https://robodojo-benchmark.com/LeaderBoard).

## In this repository: Claude Sonnet 5.6 and Fable 5.2

This copy of the adapter belongs to a project that runs the agent on Claude models, and it differs
from upstream in one respect: the default planner is `sonnet` (model id `claude-sonnet-5-6`; `fable` is `claude-fable-5-2`), which
calls the Claude Messages API through the official Anthropic Python SDK (`anthropic==2.24.0`). The
key is read from `ANTHROPIC_API_KEY`. The upstream planners `astra` and `gpt55` are unchanged and
are selected with `L4_INSPECT_PLANNER`; the text below this section describes them.

The Claude side is `inspect/claude_messages.py` (rendering the conversation, the request, the
streamed call) and a few places in `inspect/policy.py` (the planner entry, `_claude_complete`,
`_claude_failure`, the refusal check in `act`).

What a call sends, and the variable that changes it:

| Variable | Default | Role |
| --- | --- | --- |
| `L4_INSPECT_REASONING_EFFORT` | `medium` (set in `eval.sh`) | `output_config.effort`: `low`, `medium`, `high`, `xhigh` or `max`. Sonnet 5.6's own default is `medium`, Fable 5.2's is `high`. Thinking is always on with this model |
| `L4_INSPECT_KEEP_ALL_IMAGES` | `1` for this planner | `0` is refused: see the rule below |
| `L4_INSPECT_PROMPT_CACHE` | `5m` | prompt caching and its lifetime: `5m`, `1h` or `off` |
| `L4_INSPECT_MAX_OUTPUT_TOKENS` | `32000` | `max_tokens`; thinking and the tool call share it |
| `L4_INSPECT_TIMEOUT_S` | `300` | the longest wait for the next byte of the streamed answer, not a limit on the whole call |
| `L4_INSPECT_THINKING_DISPLAY` | unset (`omitted`) | `summarized` puts a summary of the thinking into the transcript |
| `L4_INSPECT_SPEED` | unset (`standard`) | `fast` asks for fast mode, at a higher price; refused for Sonnet 5.6, which has none |
| `L4_INSPECT_HARD_TIMEOUT_S` | `0` | above zero is refused: the worker process it uses speaks only the OpenAI surfaces |
| `L4_INSPECT_BASE_URL`, `L4_INSPECT_API_KEY_ENV`, `L4_INSPECT_MODEL` | `https://api.anthropic.com`, `ANTHROPIC_API_KEY`, `claude-sonnet-5-6` (`claude-fable-5-2` with `L4_INSPECT_PLANNER=fable`) | endpoint, the variable (or comma-separated variables) holding the key, model id |

Fixed: one tool call per reply, no fallback model, no retries inside the SDK (the agent's own loop
retries, and `latency_s` in the transcript includes its retries). Every transcript records these
settings under `policy_config.policy_config.request`.

**The rule every change to the agent has to keep.** Claude ties each block of its thinking to
everything that was sent before it. A request in which an earlier turn differs from what was sent
before is rejected with HTTP 400, and sending it again does not help. The conversation may only
grow at its end. That is why every camera image stays in it, and why a method that shortens or
rewrites the history has to drop the thinking blocks as well (the Claude documentation,
"Preserved thinking").

Each model call in the transcript carries `latency_s`, the API's `usage` (`input_tokens` are the
tokens that were not read from the cache; `cache_read_input_tokens` and
`cache_creation_input_tokens` are the rest) and `response.timing`: the clock time at the start of
the call, the time to the first event of the stream, the size of the request in bytes, and the
start and end of each content block (thinking, then the tool call).

Checks that cost nothing, from the repository root, inside the eval-client environment:

```bash
python tools/test_claude_client.py     # the client and the agent's loop against a local stand-in
tools/agent_offline_run.sh             # one episode in the simulator against the same stand-in
```

The stand-in (`tools/fake_claude_api.py`) answers with a script and rejects what the API would
reject, the edited history above all. It cannot say what the model does or how long it takes.

## Installation

The policy server loads no weights. It borrows a Python that can import XPolicyLab (`uv` resolves `policy_uv_env_path` in `deploy.yml`, default `../Pi_05/openpi`). The eval client is where the LLM runs, and that interpreter needs `openai==3.8.0` and `pillow==12.3.0`:

```bash
bash policy/GPT_6_Astra_Direct_EEF/install.sh \
  /path/to/RoboDojo-eval/.venv/bin/python
```

Set `ANTHROPIC_API_KEY` before evaluating with the default planner. The upstream planners read
`ARK_API_KEY`; `ARK_API_KEY_BACKUP` is optional.

## Data Processing

Unsupported. This is an eval-only adapter: `process_data.sh` is omitted, and it does not convert datasets.

## Training

Unsupported. `train.sh` is omitted. There is no checkpoint directory and no training release to schedule. Actions are produced at eval time by the provider API.

## Evaluation

Layout-range entry, same arguments as the original EEF adapter. There is no separate policy GPU: the simulator uses `env_gpu`, and the only inference is the API call. Default task is `arrange_largest_number`. For the OpenAI planners the default hard timeout is 90 seconds; a Claude planner (the default) has none and reads `ANTHROPIC_API_KEY`.

```bash
export ARK_API_KEY=...
export ROBODOJO_ROOT=/path/to/RoboDojo-eval

bash policy/GPT_6_Astra_Direct_EEF/run_fixed_layout.sh \
  0 0 general_pickup uv
```

Positional arguments are `<layouts> <env_gpu> <task> <eval_env>`. `layouts` is one index (`16`), an inclusive range (`20-39`), or a mix (`1-3,5,12-14`).

Standard harness entry:

```bash
bash policy/GPT_6_Astra_Direct_EEF/eval.sh \
  RoboDojo general_pickup no-checkpoint arx_x5 joint 0 0 0 uv uv
```

`policy_env` (arg 9) is `uv` or a uv project directory that contains `.venv/bin/python`. `eval_env` (arg 10) is `uv` (the `ROBODOJO_ROOT/.venv`), a virtualenv directory, a Python binary, or a conda env that already has the pinned `openai` and `pillow` versions.

`action_type` must stay `joint`: EEF is the model-facing action, and RoboDojo receives the planner's joint path. `env_cfg_type` is `arx_x5`. `ckpt_name` is ignored; `no-checkpoint` is the conventional placeholder. Batch evaluation is not supported.

Offline wiring check (no simulator). The debug client has no Cartesian planner, so motions are not planned. The loop still builds the action spec from the RoboDojo URDF (`ROBODOJO_ROOT/Assets/Robots/x5/X5A.urdf`) and can stop without calling the provider when `L4_INSPECT_MAX_LLM_CALLS=0`:

```bash
export EVAL_ENV_TYPE=debug
export ROBODOJO_ROOT=/path/to/RoboDojo-eval
export ARK_API_KEY=...
bash policy/GPT_6_Astra_Direct_EEF/eval.sh \
  RoboDojo stack_bowls no-checkpoint arx_x5 joint 0 0 0 uv <eval_env>
```

Re-run with `DEBUG_OBS_ENCODED=1` to exercise encoded camera colors. The client decodes those with `decode_image_bit`.

## Configuration

Extra `deploy.yml` keys beyond the shared set:

| Key | Role |
| --- | --- |
| `policy_uv_env_path` | uv project used when `policy_env` is `uv` (default `../Pi_05/openpi`) |
| `result_dir` | default result directory name |
| `obs_transform_pipeline` | observation transform tag (`xspark-v1.0`) |

Planner overrides (environment):

| Variable | Default | Role |
| --- | --- | --- |
| `L4_INSPECT_PLANNER` | `sonnet` | `sonnet` → `claude-sonnet-5-6` (this repository's default); `fable` → `claude-fable-5-2`; `astra` → `gpt-6-astra`; `gpt55` → `gpt-5.5-2026-04-24` |
| `L4_INSPECT_MODEL` | planner default | override the model id |
| `L4_INSPECT_MAX_LLM_CALLS` | `100` | per-episode call budget |
| `L4_INSPECT_RT_WAYPOINTS` | `0` (off) | real-time variant (`realtime.py`): `move_eef` takes up to this many waypoints per call, played without a model call in between |
| `L4_INSPECT_RT_WAYPOINTS_FREE` | `0` | with waypoints on, `1` keeps sequences to free-space motion: a call with more than one waypoint may not move a gripper, and the prompt keeps contact-rich work to one motion per call |
| `L4_INSPECT_RT_NOTE` | `1` | `0` removes the `note` field from `move_eef` |
| `L4_INSPECT_RT_PREDICT` | `0` | `1` adds the prediction paragraph to the system message and an `expect` field |
| `L4_INSPECT_RT_SKILLS` | `0` | `1` adds the tools `grasp` and `place`, whose contact phase runs locally without a model call |
| `L4_INSPECT_RT_FREE` | `0` | `1` adds the tools `translate` and `rotate` (a relative offset of one arm, nothing else) for motion through free space; `move_eef` stays for contact |
| `L4_INSPECT_RT_OVERLAY` | `0` | `1` draws a cross at each arm's grasp point in every image (projected through the camera calibration, `geometry.py`) and lists its pixel |
| `L4_INSPECT_RT_LOCATE` | `0` | `1` adds the tool `locate`: pixels of the latest images to world positions, by two-view triangulation or on a horizontal plane; RGB and calibration only, no robot motion |
| `L4_INSPECT_RT_GRASP_CHECK` | `0` | `1` reports the measured finger gap in every observation and stops a waypoint sequence when closed jaws hold nothing |
| `L4_INSPECT_RT_PACE` | `0` | `1`: self-paced thinking. Each `move_eef` call says whether the next decision is `routine` or `careful`; the next call runs at low effort or at the configured one (Claude's per-message effort, a beta feature) |
| `L4_INSPECT_RT_AHEAD` | `0` | `1`: planning ahead. While an accepted motion plays, the model is already asked for the next one, assuming this one succeeds; the answer is played when the checks after the motion confirm it, and dropped otherwise. Under `L4_INSPECT_REALTIME=1` only the part of the reply's latency that the motion did not cover is charged |
| `L4_INSPECT_RT_LOOK` | `0` | `1`: look and commit marks. A sequence (or a replay) names the step after which the pictures for the next decision are taken (`look_after`) and the first step that may not start before the answer has arrived (`commit_from`). The robot plays the steps in between while the model decides; the answer is `proceed` or a motion that replaces the rest. Needs `L4_INSPECT_RT_WAYPOINTS`. |
| `L4_INSPECT_RT_REPEAT` | `0` | `1`: the tool `repeat`. It replays moves already executed in this episode at another place: each move is shifted by the anchor (old point, new point) it was nearest to, and mirrored for the other arm when asked. Needs `L4_INSPECT_RT_WAYPOINTS`. |
| `L4_INSPECT_RT_SLOW` | `0` | `1`: inference-paced motion. Steps played while a model call is open (after a look, or planned ahead) are slowed so that the robot arrives about when the answer is expected, by the latency of the last calls, at most `L4_INSPECT_RT_SLOW_MAX` (default 3) times slower. It does not shorten the task: it turns standing still into slow motion. Needs `L4_INSPECT_RT_LOOK` or `L4_INSPECT_RT_AHEAD`. |
| `L4_INSPECT_RT_GUARD_MM` | `25` | a local sequence stops when a step ends farther than this from its target |
| `L4_INSPECT_LOCATE_FIRST` | `0` | `1`: from branch `cho` (`locate_first.py`). A fixed opening move (both tools tilted down) is played without asking the planning model, and while it plays a small separate Claude call points at the objects in the first head picture; code turns the pixels into world places, which the model gets with its first observation. Head camera calibration, no depth. Under `L4_INSPECT_REALTIME=1` the part of the small call's latency that the opening move did not cover is charged to the clock. The result is in the transcript, under the first turn's `decision.locate`; the call does not count towards the call budget. The opening pose was set for `stack_bowls` |
| `L4_INSPECT_LOCATE_MODEL` | `claude-haiku-5-5` | the model of that small call, always at effort `low` |
| `L4_INSPECT_LOCATE_TOP_Z` | unset | unset: the small call points at where each object stands, and the places are on the table surface, good to about 2 cm. A height in metres: it points at the top edges, assumed to lie at that height (0.82 fits the rims of `stack_bowls`) |
| `L4_INSPECT_LOCATE_KEY_ENV` | `ANTHROPIC_API_KEY` | with a planner that is not Claude: the variable that holds the Claude key of the small call |
| `L4_INSPECT_REALTIME` | `0` | `1` runs the real-time clock: the time the agent takes to decide (model calls, planning) is charged to the episode by stepping the simulator with the robot holding its command, and the step limit becomes a time budget |
| `L4_INSPECT_REALTIME_FACTOR` | `1.0` | control steps charged per second of deciding, as a fraction of the control rate (1.0 is true real time) |
| `L4_INSPECT_REALTIME_BUDGET_S` | the task's step limit, read as seconds | time budget of a real-time episode |
| `L4_INSPECT_REALTIME_VIDEO` | `0` | `1` records a video frame on every step of a real-time wait, so the video plays the whole episode at true speed (slower to simulate: each wait step is rendered) |
| `L4_INSPECT_DEPTH` | `off` | must stay `off` or unset |

## Notes

- The model estimates Cartesian targets from RGB and proprioception. It does not receive metric depth.
- Data processing and training are unsupported.
- A real episode needs `ROBODOJO_ROOT`, a RoboDojo client with CuRobo, and `ARK_API_KEY`.
