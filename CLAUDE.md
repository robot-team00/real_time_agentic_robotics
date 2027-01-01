# Guide for Claude Code sessions in this repository

Two authors share this repository and one GPU pod. Each has a branch and a checkout of their own:
`rah` in `/workspace/authors/rah`, `cho` in `/workspace/authors/cho`. You are working
for the author named in `$RTAR_AUTHOR`, in the checkout `$RTAR_AUTHOR_DIR`, on the branch of the
same name. `README.md` is the human version of this guide. The pod itself is described in
`/workspace/CLAUDE.md` (loaded automatically there) and `/workspace/setup/README.md`.

`POD_STATUS.md` is the newest hand-off, from the session that checked the replacement pod on
2026-12-22 and gave the agent its client for Claude: the current hardware, what was checked on
it, known problems, the agent's model with its settings, and what each author does next.
`START_HERE.md` is the hand-off written on the previous pod earlier that day: how the stock agent
works and the first steps of the experiment. Read both at the start of a session, `POD_STATUS.md`
first, until your author has a baseline run of the agent. Where they disagree, `POD_STATUS.md` is
right.

## Paper stage (from 2027-01-01)

The experiments are finished and the next step is writing the paper. Work continues on branch
`combined` and its successors; `rah` and `cho` are not updated any more. Read
`docs/paper-experiments/PAPER_HANDOFF.md` first: what was run, what the data supports and does
not support, related work to check, and a suggested outline. The result data of every episode,
videos included, is in `docs/paper-experiments/` by the authors' decision; the rule below about
not committing result files and videos does not apply to that folder.

## What this repository is

- `RoboDojo/`: a vendored copy of the RoboDojo benchmark, carrying an unofficial port to Isaac Sim 6.1
  (see "The simulator" below). `ROBODOJO_ROOT` points here.
- `RoboDojo/XPolicyLab/`: a vendored copy of XPolicyLab, the policy-server side.
- The project studies making LLM-driven ("agentic") robot control fast enough for real time. The
  agent's model is **Claude Sonnet 5.6** (`claude-sonnet-5-6`) for now, called through the Claude Messages API.
  The agent is `RoboDojo/XPolicyLab/policy/GPT_6_Astra_Direct_EEF/` (upstream's name: upstream ran
  it on GPT-6 Astra through OpenAI's API). Its client for Claude is this project's addition and the
  default planner (`sonnet`; `L4_INSPECT_PLANNER=fable` selects Claude Fable 5.2). Both authors use the same one. `POD_STATUS.md`, "The model", has its
  settings, what it records and what it costs. The agent's LLM call path is:
  - `inspect/deploy.py` (`eval_one_episode`): the episode loop. Observe, ask the model, play out the
    planned joint path in the simulator, repeat. It also writes the transcript.
  - `inspect/policy.py`: the conversation with the model (`JointAgentPolicy.act`) and the client that
    makes the call (`AzureAgentClient`; for Claude its `_claude_complete`). The call happens inside
    the simulator's process.
  - `inspect/claude_messages.py` (ours): the request for the Claude Messages API, the streamed call
    through the Anthropic SDK, and the conversion between the agent's chat format and Claude's.
    **Earlier turns of the conversation must reach the API unchanged**: Claude answers a changed
    history with HTTP 400. A method that shortens or rewrites the history has to deal with that
    rule first (`POD_STATUS.md`, "The model").
  - `policy.py`, `deploy.py`: the end-effector layer. The model calls the tool `move_eef`, and
    RoboDojo's Cartesian planner turns its targets into a joint path.
  - environment variables `L4_INSPECT_*` (effort, prompt cache, timeouts, call budget, model);
    the agent's `README.md` has the table
  The LLM runs in the eval client (the simulator-side process), not in the policy server.
  The simulator is not stepped while the agent waits for the model: simulated time stands still
  during a model call, so model latency costs wall-clock time only.
- `UPSTREAM.lock` records the exact upstream commits. Branch `upstream` holds them unmodified.

## Rules for this repository

- Commit on your author's branch only. Never commit to `upstream` by hand, and do not push to
  `main` or rewrite pushed history unless your user asks for exactly that.
- These are vendored copies, so editing `RoboDojo/` and `RoboDojo/XPolicyLab/` is expected. The
  upstream guides inside them (`RoboDojo/CLAUDE.md`, `RoboDojo/XPolicyLab/AGENTS.md`) were written
  for upstream contributors: follow their code conventions, and ignore what they say about
  submodule pins, upstream branch names and upstream pull requests.
- Keep changes reviewable against upstream (`git diff upstream -- RoboDojo`): do not reformat or
  move upstream files you are not changing.
- Do not commit API keys, `.env`, `envs/`, `RoboDojo/eval_result/`, assets, checkpoints or videos.
- The repository is public. Do not write personal details, hostnames or IP addresses into it.
- A Python package the simulator-side code needs goes into `tools/requirements-agent.txt` as well
  as into your environment, so the other author gets it too.

## Environments

Inside `claude-<author>` or `shell-<author>`, two names refer to that author's own environments:

| Name | Path | Used for |
|---|---|---|
| `RoboDojo` | `$RTAR_EVAL_ENV` = `<author>/envs/RoboDojo` | the simulator and eval client. An overlay on the shared Isaac Sim environment; `python` and `pip` on `PATH` are this one. |
| `policy` | `$RTAR_POLICY_ENV` = `<author>/envs/policy` | XPolicyLab policy servers. Kept apart from the simulator, as upstream does: a policy's own packages must not replace the versions Isaac Sim is pinned to. |

Harnesses that want a directory containing `.venv/bin/python` get `"$ROBODOJO_ROOT/XPolicyLab"`
for the policy side and `uv` (meaning `$ROBODOJO_ROOT/.venv`) for the simulator side.

## Commands

```bash
cd "$ROBODOJO_ROOT"
bash scripts/robodojo.sh doctor --policy-dir XPolicyLab/policy/demo_policy --policy-env policy

# wiring check without the simulator: seconds, and it works on any pod
(cd XPolicyLab/policy/demo_policy && EVAL_ENV_TYPE=debug bash eval.sh RoboDojo stack_bowls demo arx_x5 joint 0 0 0 policy RoboDojo)

# simulated episodes: need a pod that passes `rtar-simcheck`
bash scripts/robodojo.sh eval --policy-dir XPolicyLab/policy/demo_policy --task stack_bowls --ckpt demo --policy-env policy --eval-num 1 --action-type joint
(cd XPolicyLab && EVAL_NUM=1 with-keys bash policy/GPT_6_Astra_Direct_EEF/eval.sh RoboDojo general_pickup no-checkpoint arx_x5 joint 0 0 0 "$ROBODOJO_ROOT/XPolicyLab" RoboDojo)

# the LLM agent without a key or a model, against a local stand-in for the Claude API: free
python "$RTAR_AUTHOR_DIR/tools/test_claude_client.py"   # about 90 s, no simulator
"$RTAR_AUTHOR_DIR/tools/agent_offline_run.sh"           # about 4 minutes, one simulated episode
```

- API keys are not in your environment. `with-keys <command>` exports every assignment in the
  author's `.env` for that one command: keys and `L4_INSPECT_*` settings alike.
- The model is a Claude model, so `.env` has to hold `ANTHROPIC_API_KEY`. If it is missing, ask
  your user to put it there themselves. Never take a key through the chat, and never print it.
  Without a key an agent run stops before the simulator starts. `with-keys` reads `.env` after the
  command line: a setting written in `.env` wins over the same variable in front of the command,
  the call cap included.
- **`EVAL_NUM=1` limits a run to one episode.** Without it a policy's `eval.sh` runs the task's own
  count, 50 for most tasks, and one agent episode may make up to 100 model calls
  (`L4_INSPECT_MAX_LLM_CALLS`), each with camera images. `EVAL_NUM` limits the episodes that are
  counted, not the ones that are started: after exit code 99, 134 or 139 `scripts/eval_policy.sh`
  starts the client again, up to 10 times, and an agent episode that starts again pays for its
  model calls again. Put `ROBODOJO_MAX_BASH_RETRIES=1` in front of a paid run. Tell your user what
  a run can cost before you start one that calls a model (`POD_STATUS.md`, "The model").
- The agent's transcripts are the latency data: `$L4_INSPECT_TRACE_DIR`, which the author environment
  sets to `<author>/agent_traces`, then `<run>/layout-<n>/l4_inspect_transcript.json`. Each model call
  is recorded with `latency_s` (measured around the call, retries included), `usage` and
  `response.timing` (clock time at the start, time to the first event, request size, start and end
  of thinking and of the tool call). The harness's own default is under `/tmp`: do not unset the
  variable. Saving every camera frame as a JPEG is switched off (`XPL_LIVE_FRAMES=0`), because on
  the network volume it slowed every simulation step by about 70 % on the previous pod.
- One simulation at a time on the shared pod. The eval client stops with exit code 75 while the
  other author is simulating (`RoboDojo/src/eval_client/shared_pod_guard.py`, ours). See
  `/workspace/CLAUDE.md` for the rule and `rtar-sim-status` for who is running.
- The agent has no offline mode of its own, whatever its README says. With `EVAL_ENV_TYPE=debug`
  it stops at `Inspect EEF requires RoboDojo robot_manager and its Cartesian planner` (raised in
  `policy/GPT_6_Astra_Direct_EEF/deploy.py`). Reaching that line still shows that the policy server,
  the client, the pinned packages and the assets are wired up. In the simulator it runs without a
  model through `tools/agent_offline_run.sh`: a local stand-in for the Claude API
  (`tools/fake_claude_api.py`) answers with a script and rejects what the API would reject, a
  changed history above all. `tools/test_claude_client.py` tests the client and the agent's loop
  the same way without the simulator. Run both after a change to the agent and before a paid run.
  They cannot show what the model does or how long it takes.
- The demo policy needs `--action-type joint`. With the command's default (`ee`) its client-side
  action check rejects the first action, because the eval client is never told the action type.
- **Exit code 0 does not mean the episode ran.** An exception inside policy code is caught by the
  eval client, the episode is counted as failed, and the command still exits 0. Check the result
  file (`_result.json`: a crashed episode has an `"error"` entry) and the log
  (`unhandled exception`). The LLM agent is different (`POD_STATUS.md`, Known problems, 11). When
  the model fails (it gives up, runs out of calls or steps, refuses), the episode is an ordinary
  failed one, with exit code 0 and no `"error"` entry, and the transcript's `termination_reason`
  says why. When the API or the key fails, the run writes no `_result.json`, prints
  `InfrastructureFailure` and exits with code 1. After a failed run look at `rtar-sim-status`: a
  simulator of your own that is still listed has to be stopped. The port's `ROBODOJO_FAIL_FAST=1`
  used to leave the simulator running after its re-raise; `run_to_exit` in `isaacsim6_launch.py`
  should end it now, which has not been tried.
- Results land in `RoboDojo/eval_result/` (git-ignored, on the persistent volume).
- A simulated episode takes minutes and uses the shared GPU: check `nvidia-smi` first, and run long
  jobs in `tmux` so they survive a dropped connection. They do not survive a pod restart; the sweep
  commands (`robodojo.sh smoke`, `benchmark`) take `--resume`.
- If Isaac Sim crashes at start-up, run `rtar-simcheck` before debugging code: it separates a
  problem of the pod (GPU, NVIDIA driver, a missing environment) from a problem in the code.

## The simulator

RoboDojo officially supports Isaac Sim 5.1 only. This project runs it on **Isaac Sim 6.1** (Python
3.12, PyTorch 2.11 with CUDA 13), because Isaac Sim 5.1 cannot render on the NVIDIA driver branch
(595) of the hosts the pod can use. The port is RoboDojo pull request 74, which RoboDojo's
maintainers have not reviewed. `pod/setup/README.md`, section "Isaac Sim version", has the details;
`pod/setup/isaacsim61/` holds the port and says where each part comes from.

- Do not try to repair an error by installing another version of Isaac Sim, IsaacLab, PyTorch, numpy
  or warp, in any environment. The 269 pinned versions belong together.
- Numbers measured here are not comparable with RoboDojo's published results. When you report task
  success rates, say that they come from Isaac Sim 6.1 with this port.
- Cloth tasks (`fold_clothes`, `fold_clothes_random`) use a different cloth model than upstream
  (Isaac Sim 6.1 removed the old one) and run one environment per process. For the liquid tasks
  (`pour_by_language`, `pour_liquid_into_cup`, `pour_liquid_into_cup_random`) the port leaves out the
  fluid drag and lift settings, which Isaac Sim 6.1 removed; it does that only where they are zero and
  stops with an error otherwise. None of these five tasks has been run on the pod yet.
- `RoboDojo/src/eval_client/isaacsim6_launch.py` (ours) makes the eval client start Isaac Sim with
  the experience file `isaaclab.python.headless.rendering.kit`. A script of your own that creates an
  `AppLauncher` must pass that file as `experience` too (`pod/setup/simcheck/render.py` is a
  minimal example): the default one, `isaaclab.python.kit`, cannot be loaded by Isaac Sim 6.1 and
  the process exits with code 55. Only headless runs were validated.
- `git diff upstream -- RoboDojo` shows the port together with the project's own changes. The port
  alone is commit "RoboDojo: Isaac Sim 6.1 port (unofficial, from upstream pull request 74)". The
  setup's own additions are two files in `RoboDojo/src/eval_client/`, `isaacsim6_launch.py` and
  `shared_pod_guard.py`, and the three calls to them in `main.py`.
  Tag `setup-isaacsim-5.1` is the last state of `main` before the switch.

## Updating upstream

Done on `main`, in `/workspace/shared/repo-main`: `tools/vendor_upstream.sh` writes a new snapshot
to branch `upstream`, then `git merge upstream`. To keep another XPolicyLab policy, add its
directory name to `tools/xpolicylab_policies.txt` first.
