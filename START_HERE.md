# Start here

Hand-off notes from the session that set up the shared pod, written on 2026-12-22 for both authors
(`rah` and `cho`) and for the Claude Code sessions that work with them. The setup is finished and
no experiment has been run yet. This file says where things stand and what to do first.
`README.md` describes the repository, `CLAUDE.md` is the standing guide for Claude Code, and
`pod/setup/README.md` describes the machine (on the pod: `/workspace/README.md`, or `rtar-help`).

**Newer: [`POD_STATUS.md`](POD_STATUS.md).** Later on the same day the pod was replaced and the
agent's model was decided: Claude Sonnet 5.6 for now. `POD_STATUS.md` has the state of the current pod, what
each author does next and the prompts for the first session. Where this file says something else
about hardware, timings, what has been run or the model, `POD_STATUS.md` is right.

## Where things stand

- **One shared GPU pod, simulation only.** Everything that has to survive a pod restart is on the
  network volume, `/workspace`. After every restart, and on every new pod, run
  `bash /workspace/setup/bootstrap.sh` (about 2 minutes) and open a new terminal.
- **Each author has their own** directory, git branch, copy of RoboDojo, Python environments,
  API-key file and Claude Code login. Isaac Sim, the 42 GB of assets, the GPU, the RAM and the CPU
  cores are shared.

  | | `rah` | `cho` |
  |---|---|---|
  | Directory and branch | `/workspace/authors/rah`, branch `rah` | `/workspace/authors/cho`, branch `cho` |
  | Claude Code | `claude-rah` | `claude-cho` |
  | Terminal with the environment and keys | `shell-rah` | `shell-cho` |

- **RoboDojo runs on Isaac Sim 6.1 through an unofficial port**, because the version RoboDojo
  officially supports, Isaac Sim 5.1, cannot render on the GPU hosts available to us. Success rates
  measured here are not comparable with RoboDojo's published numbers, and the paper has to say so
  (`README.md`, "Simulator version").
- **`rah` and `cho` are identical.** There is no research code yet.

What was checked on the previous pod (2026-12-22, RTX PRO 4500 Blackwell), and what was not. For
the current pod, see `POD_STATUS.md`.

| Checked | Result |
|---|---|
| Simulator: physics and renderer (`rtar-simcheck`) | pass |
| One episode of `stack_bowls` with the do-nothing demo policy, through RoboDojo's normal command | all 800 steps, result file, three videos, about 3 minutes |
| The stock LLM agent in the simulator on `general_pickup`, with a call budget of zero so that no model is called | 12 episodes in a row: the scene loads, the agent reads its first observation and stops at the call budget as intended; transcript, result file and videos are written each time, about 55 s per episode. Stopped by hand after 12 of the task's 50 episodes. |
| RoboDojo's motion planner, which the agent calls for every move, outside the simulator | plans a move in about 40 ms |
| A pod restart: saving the shared environment and restoring it | restored in about 2 minutes, simulator starts afterwards |
| The check for the other author's simulation | the second author's run is refused before Isaac Sim starts |

**Not checked:** the agent with a real model, because no API key was available. So nobody has yet
seen a model's reply being read or a planned move being played out in the simulator. Also not
checked: any other task, the cloth and liquid tasks in particular, and two simulations at once.

## Once, for each author

1. Tell git who you are. Both authors use the `root` account, so nothing is guessed:
   `git -C /workspace/authors/<you> config user.name "..."`, and the same for `user.email`. The
   repository is public: use your GitHub no-reply address if you do not want your e-mail in commits.
2. Put your Anthropic API key into `/workspace/authors/<you>/.env`: remove the `#` in front of
   `ANTHROPIC_API_KEY=` and add the key. The agent's model is Claude Sonnet 5.6. Do this yourself in
   a terminal, so that the key does not pass through Claude.
3. Start your Claude Code: `claude-rah --tmux` or `claude-cho --tmux`. With `--tmux` the session
   stays alive when your connection drops, and the same command brings you back to it. `cho` logs
   in once with `/login`.

## First steps of the experiment

Run everything inside `claude-<you>` or `shell-<you>`.

1. **Check your environment** (3 minutes; about 5 on the current pod).

   ```bash
   cd "$ROBODOJO_ROOT"
   bash scripts/robodojo.sh doctor --policy-dir XPolicyLab/policy/demo_policy --policy-env policy
   bash scripts/robodojo.sh eval --policy-dir XPolicyLab/policy/demo_policy --task stack_bowls \
       --ckpt demo --policy-env policy --eval-num 1 --action-type joint
   ```

   The episode ends with `Success nums: 0, Fail nums: 1`, which is correct for a policy that does
   nothing.

2. **Run the stock agent once.** This is the baseline that every new method is compared with.
   The agent's model is Claude Sonnet 5.6, which it calls through the client described in
   `POD_STATUS.md`, "The model". That section has the settings, the checks that cost nothing and
   what a run can cost: read it before this step.

   ```bash
   cd "$ROBODOJO_ROOT/XPolicyLab"
   EVAL_NUM=1 L4_INSPECT_MAX_LLM_CALLS=10 with-keys bash policy/GPT_6_Astra_Direct_EEF/eval.sh \
       RoboDojo general_pickup no-checkpoint arx_x5 joint 0 0 0 "$ROBODOJO_ROOT/XPolicyLab" RoboDojo
   ```

   `EVAL_NUM=1` limits the run to one episode; without it `general_pickup` runs 50. An episode may
   make up to 100 model calls, each with camera images. The command above caps the first run at 10
   calls, so that a mistake stays cheap; the agent then gives up when the cap is reached, which
   counts as a failed episode. Remove the cap for the real baseline.
   The agent has never talked to a real model on this pod: expect to debug the first run.

3. **Read the baseline off the transcript.** Each episode writes
   `/workspace/authors/<you>/agent_traces/<run>/layout-<n>/l4_inspect_transcript.json`: every model
   call with its latency (`latency_s`) and token counts (`usage`), and what the robot did in between.
   The result file (`_result.json`) and three videos are in `RoboDojo/eval_result/`.

4. **Then test your method.** The code to change is in
   `RoboDojo/XPolicyLab/policy/GPT_6_Astra_Direct_EEF/`. Commit on your own branch and push. Merge
   into `main` through a pull request, so that the other author sees what changes under them.

## The stock agent, in short

Read from the code on 2026-12-22, on the previous pod. `POD_STATUS.md` says what has been run since.

- One turn (`inspect/deploy.py`, `eval_one_episode`): the agent takes the camera images and the joint
  state and asks the model. The model answers by calling the tool `move_eef` with end-effector
  targets (`policy.py`). RoboDojo's planner turns the targets into a joint path, the path is played
  out in the simulator, and the next turn begins.
- **The simulator is not stepped while the agent waits for the model.** Simulated time stands still
  during a model call. A slow model costs wall-clock time and nothing else: as the harness stands,
  whether the task succeeds does not depend on how long the model takes.
- The model call is made in `inspect/policy.py` (class `AzureAgentClient`), inside the simulator's
  process. Upstream's planners use the OpenAI Python client's Responses API. Claude Sonnet 5.6,
  the default here, is called through `inspect/claude_messages.py` and the Anthropic SDK
  (`POD_STATUS.md`, "The model").
- `latency_s` in the transcript is measured around that call and includes retries. Planning and
  playing out a move are not timed, only counted in simulation steps.
- Settings are environment variables that start with `L4_INSPECT_`. `eval.sh` sets reasoning effort
  `medium` and keeps the camera images of the last 2 turns in the conversation. Defaults in the
  code: 100 model calls per episode, 60 s per request, 3 retries. A recipe for the task
  (`inspect/recipes/<task>.md`) goes into the prompt unless `L4_INSPECT_USE_RECIPE=0`.

## Sharing the pod

- **One simulation at a time.** A second simulation slows the first one down and spoils its timing.
  `rtar-sim-status` shows who is simulating. RoboDojo's evaluation client checks by itself before it
  starts Isaac Sim and stops with a message and exit code 75 while the other author's simulation is
  running. Put `RTAR_SIM_IF_BUSY=wait` in front of a command to start as soon as the pod is free, or
  `RTAR_SIM_IF_BUSY=share` to start anyway when you both agreed.
- Whenever you report a latency or another wall-clock time, note whether a second simulation was
  running and which GPU the pod had.
- Change only your own directory. `/opt/rtar`, `/workspace/shared` and `/workspace/setup` are shared.
- `pip install` inside your session goes into your own environment. Never change the versions of
  Isaac Sim, IsaacLab, PyTorch, numpy or warp, in any environment.

## Traps that cost time

- **Exit code 0 does not mean that an episode ran.** A crash inside policy or agent code is caught
  and counted as a failed episode. Look for an `"error"` entry in `_result.json`. The LLM agent's
  failures do not show up there: see `POD_STATUS.md`, Known problems, 11.
- The demo policy needs `--action-type joint`.
- Only `/workspace` survives a restart. Keep results, notes and checkpoints there.
- The first run of a scene that has not been rendered on this GPU takes minutes longer, because
  Isaac Sim compiles its shaders.

## Moving to another pod

Everything is on the network volume, so the pod can be replaced at any time. The new one needs
RunPod Secure Cloud in the data centre of the volume, the same template, a ray-tracing GPU with
16 GB or more, 32 GB of RAM or more, and **a container disk of 50 GB** (the shared environment takes
29 GB of it). One simulation of `general_pickup` used 8 GB of GPU memory and 16 GB of RAM at its peak.
`pod/setup/README.md`, "After a restart, or on a new pod", has the details.

On the new pod: `bash /workspace/setup/bootstrap.sh`, a new terminal, then your Claude with the
prompt below. This was done on 2026-12-22 for the current pod (RTX 4000 Ada), and `POD_STATUS.md`
has the result: do not repeat it there. Before the prompt is used on another pod, read
`POD_STATUS.md`, Known problems, 7: its last step, `rtar-env-save`, keeps only the newest two
snapshots.

```text
This is a new pod attached to our network volume: the GPU and the host have changed, the files
have not. Check that the shared setup still works here, and tell me plainly what does not.

Read /workspace/README.md first. Then, in this order:
1. Run rtar-simcheck and show me the hardware table and both verdicts. If the shared environment
   is still being restored, wait for /opt/rtar/.ready.
2. From my RoboDojo directory, run the doctor and then the one-episode demo run of stack_bowls from
   START_HERE.md. Confirm from _result.json and the log that all 800 steps ran, and tell me how
   long it took. The first start on a new GPU compiles shaders and can take several minutes.
3. Run rtar-sim-status while that episode runs and afterwards, and check that it lists the
   simulation as mine and then shows the pod as free.
4. If everything passed, run rtar-env-save so that the shaders compiled for this GPU survive the
   next restart, and tell me the size of the new snapshot.

Report the GPU model, NVIDIA driver, RAM and CPU limits, and the free space on the local disk,
next to the results. Do not change the shared environment or install anything to repair a
failure: describe the failure and stop, because the other author depends on the same environment.
```

## Prompts for the first session

They are in `POD_STATUS.md`, section "Prompts for the first session": one for `rah` and one for
`cho`, written for the current pod and for Claude Sonnet 5.6. Paste yours as the first message in
your Claude Code.
