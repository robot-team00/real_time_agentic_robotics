# real_time_agentic_robotics

Code for a simulation study of real-time agentic robotics, built on the
[RoboDojo](https://github.com/robodojo-benchmark/RoboDojo) benchmark. We run RoboDojo on NVIDIA
Isaac Sim 6.1 through an unofficial port, not on the Isaac Sim 5.1 it officially supports: see
[Simulator version](#simulator-version) before reporting any number.

Two authors work in this repository, each on their own branch and in their own directory on a
shared GPU pod. This file describes the repository for both authors. `CLAUDE.md` is the same
information written for the Claude Code sessions that work alongside them.

**New here, or starting the experiments? Read [`POD_STATUS.md`](POD_STATUS.md) first:** where
things stand on the current pod, what each author does next, and a prompt for your Claude Code
session. [`START_HERE.md`](START_HERE.md) is the older hand-off from the pod setup: how the stock
agent works and how to run it. The agent's model is Claude Sonnet 5.6 for now.

## What is in the repository

```
POD_STATUS.md                 newest hand-off: the current pod, the agent's model, next steps, prompts for Claude Code
START_HERE.md                 hand-off from the pod setup: the stock agent, first steps, traps
RoboDojo/                     our copy of the RoboDojo benchmark (upstream commit in UPSTREAM.lock)
RoboDojo/XPolicyLab/          our copy of XPolicyLab: policy servers and the LLM agent harnesses
  policy/GPT_6_Astra_Direct_EEF/   the stock LLM agent: the model picks end-effector targets through
                                   an API call. This is the code path the project modifies.
  policy/demo_policy/              do-nothing policy for checking that everything is wired up
tools/vendor_upstream.sh      refresh the upstream copies
tools/xpolicylab_policies.txt which XPolicyLab policies we keep (upstream ships about 80)
tools/requirements-agent.txt  Python packages the agent harness needs next to the simulator
pod/setup/                    copy of the scripts that set up the shared pod (see pod/setup/README.md)
pod/setup/isaacsim61/         the Isaac Sim 6.1 port: patches, package pins, and where they come from
pod/workspace-CLAUDE.md       copy of the pod-wide notes for Claude Code (on the pod: /workspace/CLAUDE.md)
```

RoboDojo and XPolicyLab are vendored as ordinary files, not as git submodules, because we edit
them. Isaac Sim, IsaacLab, cuRobo and the 42 GB of assets are installed on the pod, not stored here.

## Branches

| Branch | Purpose |
|---|---|
| `main` | The common base both authors start from and merge back into. |
| `rah`, `cho` | One working branch per author. Commit and push here freely. |
| `upstream` | Untouched snapshots of upstream RoboDojo and XPolicyLab. Written only by `tools/vendor_upstream.sh`. |

To see everything we changed relative to upstream: `git diff upstream -- RoboDojo`.

## Getting started on the shared pod

Everything about the machine is in [`pod/setup/README.md`](pod/setup/README.md) (on the pod:
`/workspace/README.md`). The short version:

1. Connect to the pod. If it was restarted since you last used it, run
   `bash /workspace/setup/bootstrap.sh` and open a new terminal.
2. Start your own Claude Code: `claude-rah` or `claude-cho`. Each has its own login,
   history and settings, and starts in your directory, `/workspace/authors/<you>`, on your branch.
   For a plain terminal with the same environment, use `shell-rah` or `shell-cho`.
3. Once only: set your git name and e-mail in your directory, and put your Anthropic API key in
   `/workspace/authors/<you>/.env` (the line `ANTHROPIC_API_KEY=`). That file is ignored by git.

## Everyday work

```bash
cd "$ROBODOJO_ROOT"                       # /workspace/authors/<you>/RoboDojo

# is everything in place?
bash scripts/robodojo.sh doctor --policy-dir XPolicyLab/policy/demo_policy --policy-env policy

# one simulated episode with the do-nothing policy (about 5 minutes on the current pod)
bash scripts/robodojo.sh eval --policy-dir XPolicyLab/policy/demo_policy \
    --task stack_bowls --ckpt demo --policy-env policy --eval-num 1 --action-type joint

# the LLM agent without a key or a model, against a local stand-in for the Claude API (free)
python "$RTAR_AUTHOR_DIR/tools/test_claude_client.py"
"$RTAR_AUTHOR_DIR/tools/agent_offline_run.sh"

# the LLM agent on Claude Sonnet 5.6, one episode of one task (needs your API key, hence
# with-keys, and costs money: POD_STATUS.md, "The model")
cd "$ROBODOJO_ROOT/XPolicyLab"
EVAL_NUM=1 with-keys bash policy/GPT_6_Astra_Direct_EEF/eval.sh \
    RoboDojo general_pickup no-checkpoint arx_x5 joint 0 0 0 "$ROBODOJO_ROOT/XPolicyLab" RoboDojo

# who is running a simulation on the pod right now?
rtar-sim-status
```

Without `EVAL_NUM=1` the agent runs the task's own number of episodes, 50 for most tasks, and one
episode may make up to 100 model calls. Its transcripts, with the latency of every model call, are
written to `/workspace/authors/<you>/agent_traces/`.

Only one author simulates at a time: RoboDojo stops with exit code 75 while the other author's
simulation is running. `RTAR_SIM_IF_BUSY=wait` in front of a command waits for the pod instead.

`RoboDojo` and `policy` are the names of your two personal Python environments: the simulator side
and the policy-server side. `pip install` in your shell goes into your own simulator environment and
never affects the other author.

A command that exits with code 0 has not necessarily run its episodes: an error inside policy or
agent code is caught, and the episode is counted as failed. Look at the result file,
`eval_result/.../_result.json`: an episode that crashed has an `"error"` entry. The LLM agent
reports its failures differently: see `POD_STATUS.md`, Known problems, 11.

Sharing work between the two of you:

```bash
git push                                  # your branch -> GitHub
git fetch origin && git merge origin/main # bring in what has been merged to main
```

Merge into `main` through a pull request, so the other author sees what changes under them.

## Simulator version

RoboDojo officially supports Isaac Sim 5.1 only. Isaac Sim 5.1 cannot render on NVIDIA driver
branch 595, which is what the GPU hosts available to us run, so since 2026-12-22 this project runs
RoboDojo on **Isaac Sim 6.1** (Python 3.12, PyTorch 2.11 with CUDA 13).

The port is not ours: it is
[RoboDojo pull request 74](https://github.com/robodojo-benchmark/RoboDojo/pull/74), written by an
outside contributor. RoboDojo's maintainers have not reviewed or merged it. Its author states that
it claims no physics or score equivalence with Isaac Sim 5.1 and no leaderboard approval.

What follows for the paper:

- Task success rates measured here are **not comparable with RoboDojo's published results**. Say
  in the paper that the experiments ran on Isaac Sim 6.1 with this port, and give the commit.
- The two cloth tasks (`fold_clothes`, `fold_clothes_random`) use a different cloth model, because
  Isaac Sim 6.1 removed the old one. The port's author calls it "not numerically equivalent".
- So far two tasks have been run on our pod: `stack_bowls` with the demo policy, and
  `general_pickup` with the LLM agent against a local stand-in for the model. The port's author reports a complete
  sweep of all 54 tasks with a do-nothing policy on other hardware.

Details, what was checked on the pod, and how to return to Isaac Sim 5.1 are in
[`pod/setup/README.md`](pod/setup/README.md), section "Isaac Sim version". The port's files and
their origin are in [`pod/setup/isaacsim61/`](pod/setup/isaacsim61/README.md). The tag
`setup-isaacsim-5.1` marks the last state of `main` before the switch.

## Updating the upstream code

```bash
cd /workspace/shared/repo-main            # a clone that stays on main
tools/vendor_upstream.sh                  # writes the new snapshot to branch `upstream`
git merge upstream                        # bring it into main; resolve conflicts with our edits
```

## Licences

`RoboDojo/` is MIT-licensed and `RoboDojo/XPolicyLab/` is Apache-2.0-licensed by their original
authors. Their licence files are kept in those directories.

`REALTIME_METHODS.md` describes the real-time methods built on branch `rah`, their switches and the results so far.
