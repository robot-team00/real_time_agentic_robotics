# real_time_agentic_robotics

Code for a simulation study of real-time agentic robotics, built on the
[RoboDojo](https://github.com/robodojo-benchmark/RoboDojo) benchmark (NVIDIA Isaac Sim 5.1).

Two authors work in this repository, each on their own branch and in their own directory on a
shared GPU pod. This file is the starting point for both authors. `CLAUDE.md` is the same
information written for the Claude Code sessions that work alongside them.

## What is in the repository

```
RoboDojo/                     our copy of the RoboDojo benchmark (upstream commit in UPSTREAM.lock)
RoboDojo/XPolicyLab/          our copy of XPolicyLab: policy servers and the LLM agent harnesses
  policy/GPT_6_Astra_Direct_EEF/   the stock LLM agent: the model picks end-effector targets through
                                   an API call. This is the code path the project modifies.
  policy/demo_policy/              do-nothing policy for checking that everything is wired up
tools/vendor_upstream.sh      refresh the upstream copies
tools/xpolicylab_policies.txt which XPolicyLab policies we keep (upstream ships about 80)
tools/requirements-agent.txt  Python packages the agent harness needs next to the simulator
pod/setup/                    copy of the scripts that set up the shared pod (see pod/setup/README.md)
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
3. Once only: set your git name and e-mail in your directory, and put your API keys in
   `/workspace/authors/<you>/.env`. That file is ignored by git.

## Everyday work

```bash
cd "$ROBODOJO_ROOT"                       # /workspace/authors/<you>/RoboDojo

# is everything in place?
bash scripts/robodojo.sh doctor --policy-dir XPolicyLab/policy/demo_policy --policy-env policy

# one simulated episode with the do-nothing policy
bash scripts/robodojo.sh eval --policy-dir XPolicyLab/policy/demo_policy \
    --task stack_bowls --ckpt demo --policy-env policy --eval-num 1

# the LLM agent on one task (needs your API key, hence with-keys)
cd "$ROBODOJO_ROOT/XPolicyLab"
with-keys bash policy/GPT_6_Astra_Direct_EEF/eval.sh \
    RoboDojo general_pickup no-checkpoint arx_x5 joint 0 0 0 "$ROBODOJO_ROOT/XPolicyLab" RoboDojo
```

`RoboDojo` and `policy` are the names of your two personal Python environments: the simulator side
and the policy-server side. `pip install` in your shell goes into your own simulator environment and
never affects the other author.

Sharing work between the two of you:

```bash
git push                                  # your branch -> GitHub
git fetch origin && git merge origin/main # bring in what has been merged to main
```

Merge into `main` through a pull request, so the other author sees what changes under them.

## Updating the upstream code

```bash
cd /workspace/shared/repo-main            # a clone that stays on main
tools/vendor_upstream.sh                  # writes the new snapshot to branch `upstream`
git merge upstream                        # bring it into main; resolve conflicts with our edits
```

## Licences

`RoboDojo/` is MIT-licensed and `RoboDojo/XPolicyLab/` is Apache-2.0-licensed by their original
authors. Their licence files are kept in those directories.
