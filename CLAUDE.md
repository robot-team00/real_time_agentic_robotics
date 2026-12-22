# Guide for Claude Code sessions in this repository

Two authors share this repository and one GPU pod. Each has a branch and a checkout of their own:
`rah` in `/workspace/authors/rah`, `cho` in `/workspace/authors/cho`. You are working
for the author named in `$RTAR_AUTHOR`, in the checkout `$RTAR_AUTHOR_DIR`, on the branch of the
same name. `README.md` is the human version of this guide. The pod itself is described in
`/workspace/CLAUDE.md` (loaded automatically there) and `/workspace/setup/README.md`.

`START_HERE.md` is the hand-off from the session that set the pod up (2026-12-22): what was checked,
what was not, and the first steps of the experiment. Read it at the start of a session until your
author has a baseline run of the stock agent.

## What this repository is

- `RoboDojo/`: a vendored copy of the RoboDojo benchmark, carrying an unofficial port to Isaac Sim 6.1
  (see "The simulator" below). `ROBODOJO_ROOT` points here.
- `RoboDojo/XPolicyLab/`: a vendored copy of XPolicyLab, the policy-server side.
- The project studies making LLM-driven ("agentic") robot control fast enough for real time. The
  stock agent is `RoboDojo/XPolicyLab/policy/GPT_6_Astra_Direct_EEF/`. Its LLM call path is:
  - `inspect/deploy.py` (`eval_one_episode`): the episode loop. Observe, ask the model, play out the
    planned joint path in the simulator, repeat. It also writes the transcript.
  - `inspect/policy.py`: the conversation with the model (`JointAgentPolicy.act`) and the client that
    makes the call (`AzureAgentClient`, OpenAI Responses API). The call happens inside the
    simulator's process; with `L4_INSPECT_HARD_TIMEOUT_S` above zero each call runs in a new worker
    process instead (`inspect/planner_http_worker.py`).
  - `policy.py`, `deploy.py`: the end-effector layer. The model calls the tool `move_eef`, and
    RoboDojo's Cartesian planner turns its targets into a joint path.
  - environment variables `L4_INSPECT_*` (model, base URL, key variable, timeouts, call budget)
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
```

- API keys are not in your environment. `with-keys <command>` exports every assignment in the
  author's `.env` for that one command: keys and `L4_INSPECT_*` settings alike.
- The stock agent cannot reach a model with its own defaults: its endpoint is an address inside its
  authors' company network. `.env` has to set `L4_INSPECT_BASE_URL` (an endpoint that speaks the
  OpenAI Responses API), `L4_INSPECT_API_KEY_ENV` (the name of the variable holding the key; default
  `ARK_API_KEY`) and, if it is not `gpt-6-astra`, `L4_INSPECT_MODEL`. If they are missing, ask your
  user for them. Never print the key.
- **`EVAL_NUM=1` limits a run to one episode.** Without it a policy's `eval.sh` runs the task's own
  count, 50 for most tasks, and one agent episode may make up to 100 model calls
  (`L4_INSPECT_MAX_LLM_CALLS`), each with camera images. Tell your user what a run can cost before
  you start one that calls a model.
- The agent's transcripts are the latency data: `$L4_INSPECT_TRACE_DIR`, which the author environment
  sets to `<author>/agent_traces`, then `<run>/layout-<n>/l4_inspect_transcript.json`. Each model call
  is recorded with `latency_s` (measured around the call, retries included) and `usage`. The
  harness's own default is under `/tmp`: do not unset the variable. Saving every camera frame as a
  JPEG is switched off (`XPL_LIVE_FRAMES=0`), because on the network volume it slows every
  simulation step by about 70 %.
- One simulation at a time on the shared pod. The eval client stops with exit code 75 while the
  other author is simulating (`RoboDojo/src/eval_client/shared_pod_guard.py`, ours). See
  `/workspace/CLAUDE.md` for the rule and `rtar-sim-status` for who is running.
- The stock EEF agent has no offline mode, whatever its README says. With `EVAL_ENV_TYPE=debug`
  it stops at `Inspect EEF requires RoboDojo robot_manager and its Cartesian planner` (raised in
  `policy/GPT_6_Astra_Direct_EEF/deploy.py`). Reaching that line still shows that the policy server,
  the client, the pinned packages and the assets are wired up. In the simulator it can be run
  without calling a model: `L4_INSPECT_MAX_LLM_CALLS=0` with any placeholder in the key variable
  makes it give up at the first turn. That is as far as it has been run on the pod.
- The demo policy needs `--action-type joint`. With the command's default (`ee`) its client-side
  action check rejects the first action, because the eval client is never told the action type.
- **Exit code 0 does not mean the episode ran.** An exception inside policy or agent code is caught
  by the eval client, the episode is counted as failed, and the command still exits 0. Check the
  result file (`_result.json`: a crashed episode has an `"error"` entry) and the log
  (`unhandled exception`). Do not use the port's `ROBODOJO_FAIL_FAST=1` to get a failing exit code:
  the client re-raises, but the simulator then keeps running and never exits (seen on the pod).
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
  `shared_pod_guard.py`, and the two calls to them in `main.py`.
  Tag `setup-isaacsim-5.1` is the last state of `main` before the switch.

## Updating upstream

Done on `main`, in `/workspace/shared/repo-main`: `tools/vendor_upstream.sh` writes a new snapshot
to branch `upstream`, then `git merge upstream`. To keep another XPolicyLab policy, add its
directory name to `tools/xpolicylab_policies.txt` first.
