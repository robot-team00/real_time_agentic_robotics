# Guide for Claude Code sessions in this repository

Two authors share this repository and one GPU pod. Each has a branch and a checkout of their own:
`rah` in `/workspace/authors/rah`, `cho` in `/workspace/authors/cho`. You are working
for the author named in `$RTAR_AUTHOR`, in the checkout `$RTAR_AUTHOR_DIR`, on the branch of the
same name. `README.md` is the human version of this guide. The pod itself is described in
`/workspace/CLAUDE.md` (loaded automatically there) and `/workspace/setup/README.md`.

## What this repository is

- `RoboDojo/`: a vendored copy of the RoboDojo benchmark (Isaac Sim 5.1). `ROBODOJO_ROOT` points here.
- `RoboDojo/XPolicyLab/`: a vendored copy of XPolicyLab, the policy-server side.
- The project studies making LLM-driven ("agentic") robot control fast enough for real time. The
  stock agent is `RoboDojo/XPolicyLab/policy/GPT_6_Astra_Direct_EEF/`. Its LLM call path is:
  - `inspect/policy.py`: the agent loop, one episode at a time
  - `inspect/planner_http_worker.py`: the HTTP worker that makes the provider API call
  - `inspect/deploy.py`, `deploy.py`: how the harness plugs into the eval client
  - environment variables `L4_INSPECT_*` (model, base URL, key variable, timeouts, call budget)
  The LLM runs in the eval client (the simulator-side process), not in the policy server.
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
| `policy` | `$RTAR_POLICY_ENV` = `<author>/envs/policy` | XPolicyLab policy servers. Separate because the server needs `websockets>=14` and Isaac Sim pins `websockets==12`. |

Harnesses that want a directory containing `.venv/bin/python` get `"$ROBODOJO_ROOT/XPolicyLab"`
for the policy side and `uv` (meaning `$ROBODOJO_ROOT/.venv`) for the simulator side.

## Commands

```bash
cd "$ROBODOJO_ROOT"
bash scripts/robodojo.sh doctor --policy-dir XPolicyLab/policy/demo_policy --policy-env policy

# wiring check without the simulator: seconds, and it works on any pod
(cd XPolicyLab/policy/demo_policy && EVAL_ENV_TYPE=debug bash eval.sh RoboDojo stack_bowls demo arx_x5 joint 0 0 0 policy RoboDojo)

# simulated episodes: need a pod that passes `rtar-simcheck`
bash scripts/robodojo.sh eval --policy-dir XPolicyLab/policy/demo_policy --task stack_bowls --ckpt demo --policy-env policy --eval-num 1
(cd XPolicyLab && with-keys bash policy/GPT_6_Astra_Direct_EEF/eval.sh RoboDojo general_pickup no-checkpoint arx_x5 joint 0 0 0 "$ROBODOJO_ROOT/XPolicyLab" RoboDojo)
```

- API keys are not in your environment. `with-keys <command>` loads them from the author's `.env`
  for that one command. The agent reads `ARK_API_KEY` unless `L4_INSPECT_API_KEY_ENV` names another.
- The stock EEF agent has no offline mode, whatever its README says. With `EVAL_ENV_TYPE=debug`
  it stops at `Inspect EEF requires RoboDojo robot_manager and its Cartesian planner` (raised in
  `policy/GPT_6_Astra_Direct_EEF/deploy.py`). Reaching that line still shows that the policy server,
  the client, the pinned packages and the assets are wired up.
- Results land in `RoboDojo/eval_result/` (git-ignored, on the persistent volume).
- A simulated episode takes minutes and uses the shared GPU: check `nvidia-smi` first, and run long
  jobs in `tmux` so they survive a dropped connection. They do not survive a pod restart; the sweep
  commands (`robodojo.sh smoke`, `benchmark`) take `--resume`.
- If Isaac Sim crashes at start-up, run `rtar-simcheck` before debugging code: Isaac Sim 5.1 cannot
  render on hosts with NVIDIA driver branch 59x, and that is a property of the pod.

## Updating upstream

Done on `main`, in `/workspace/shared/repo-main`: `tools/vendor_upstream.sh` writes a new snapshot
to branch `upstream`, then `git merge upstream`. To keep another XPolicyLab policy, add its
directory name to `tools/xpolicylab_policies.txt` first.
