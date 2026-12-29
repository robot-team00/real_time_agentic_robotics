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
| `L4_INSPECT_DEPTH` | `off` | must stay `off` or unset |
| `L4_INSPECT_AUDIT_LOG` | `0` | `1`: keep every model request, camera images and thinking blocks included, in `audit_requests.jsonl` next to the transcript (`inspect/audit_log.py`). `tools/audit_replay.py` asks them again, `tools/audit_analyze.py` compares the answers. Claude only. |
| `L4_INSPECT_EEF_KEYPOSES` | `0` | `1` to `10`: `move_eef` takes up to this many keyposes per call, played without a look in between (`keyposes.py`); `0` keeps the stock single move |
| `L4_INSPECT_KEYPOSE_CHECK` | `0` | `1`: with keyposes on, a short separate call at effort `low` looks at the pictures after every keypose but the last and lets the sequence go on or hands back to the model (`checked.py`). It gives no coordinates. An arm more than 25 mm off its target, or jaws that held something and went fully shut without being told to, hand back without a call. Its answers are in the transcript, under the turn's `decision.checks`, and do not count towards the call budget; an episode makes at most 60. Claude only. `state`: only the robot's state is read, no picture is looked at in between and the model is told so. `pass`: the control, the same prompt but no check, every sequence plays to its end |
| `L4_INSPECT_KEYPOSE_CHECK_MODEL` | `claude-opus-5-6` | the model of that check |
| `L4_INSPECT_LOCATE_FIRST` | `0` | `1`: a fixed opening move (both tools tilted down) is played without asking the model, and while it plays a small separate call points at the objects in the first head picture; code turns the pixels into world places, which the model gets with its first observation (`locate.py`). Uses the head camera's calibration, no depth. The result is in the transcript, under the first turn's `decision.locate`; the call does not count towards the call budget. Claude only |
| `L4_INSPECT_LOCATE_MODEL` | `claude-haiku-5-5` | the model of that small call, always at effort `low` |
| `ROBODOJO_LAYOUTS` | unset | `1,2`: evaluate these layouts of the task, in this order, instead of the first `EVAL_NUM` (`RoboDojo/env/seed_manager/seed_manager.py`) |
| `L4_INSPECT_LOCATE_TOP_Z` | `0.82` | the world height, in metres, at which the top edges of the objects are assumed to lie (one picture has no depth; 0.82 fits the bowls of `stack_bowls`) |

## Notes

- The model estimates Cartesian targets from RGB and proprioception. It does not receive metric depth.
- Data processing and training are unsupported.
- A real episode needs `ROBODOJO_ROOT`, a RoboDojo client with CuRobo, and `ARK_API_KEY`.
