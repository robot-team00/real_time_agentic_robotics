# Start here

Hand-off notes from the session that set up the shared pod, written on 2026-12-22 for both authors
(`rah` and `cho`) and for the Claude Code sessions that work with them. The setup is finished and
no experiment has been run yet. This file says where things stand and what to do first.
`README.md` describes the repository, `CLAUDE.md` is the standing guide for Claude Code, and
`pod/setup/README.md` describes the machine (on the pod: `/workspace/README.md`, or `rtar-help`).

## Where things stand

- **One shared GPU pod, simulation only.** Everything that has to survive a pod restart is on the
  network volume, `/workspace`. After every restart, and on every new pod, run
  `bash /workspace/setup/bootstrap.sh` (about 2 minutes) and open a new terminal.
- **Each author has their own** directory, git branch, copy of RoboDojo, Python environments,
  API-key file and Claude Code login. Isaac Sim, the 42 GB of assets, the GPU, the RAM and about
  ten CPU cores are shared.

  | | `rah` | `cho` |
  |---|---|---|
  | Directory and branch | `/workspace/authors/rah`, branch `rah` | `/workspace/authors/cho`, branch `cho` |
  | Claude Code | `claude-rah` | `claude-cho` |
  | Terminal with the environment and keys | `shell-rah` | `shell-cho` |

- **RoboDojo runs on Isaac Sim 6.1 through an unofficial port**, because the version RoboDojo
  officially supports, Isaac Sim 5.1, cannot render on the GPU hosts available to us. Success rates
  measured here are not comparable with RoboDojo's published numbers, and the paper has to say so
  (`README.md`, "Simulator version").
- **`main`, `rah` and `cho` are identical** at the commit that added this file. There is no research
  code yet.

What was checked on the pod (2026-12-22, RTX PRO 4500 Blackwell), and what was not:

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

1. Start your Claude Code: `claude-rah` or `claude-cho`. `cho` logs in once with `/login`. Put
   `--tmux` first to keep the session alive when your connection drops.
2. Tell git who you are. Both authors use the `root` account, so nothing is guessed:
   `git -C /workspace/authors/<you> config user.name "..."`, and the same for `user.email`. The
   repository is public: use your GitHub no-reply address if you do not want your e-mail in commits.
3. Put your model endpoint and your API key into `/workspace/authors/<you>/.env`. The file says what
   to fill in. The stock agent cannot reach a model without it: its built-in endpoint is an address
   inside its authors' company network.

## First steps of the experiment

Run everything inside `claude-<you>` or `shell-<you>`.

1. **Check your environment** (3 minutes).

   ```bash
   cd "$ROBODOJO_ROOT"
   bash scripts/robodojo.sh doctor --policy-dir XPolicyLab/policy/demo_policy --policy-env policy
   bash scripts/robodojo.sh eval --policy-dir XPolicyLab/policy/demo_policy --task stack_bowls \
       --ckpt demo --policy-env policy --eval-num 1 --action-type joint
   ```

   The episode ends with `Success nums: 0, Fail nums: 1`, which is correct for a policy that does
   nothing.

2. **Run the stock agent once.** This is the baseline that every new method is compared with.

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

Read from the code on 2026-12-22. Only the part up to the first model call has been run here.

- One turn (`inspect/deploy.py`, `eval_one_episode`): the agent takes the camera images and the joint
  state and asks the model. The model answers by calling the tool `move_eef` with end-effector
  targets (`policy.py`). RoboDojo's planner turns the targets into a joint path, the path is played
  out in the simulator, and the next turn begins.
- **The simulator is not stepped while the agent waits for the model.** Simulated time stands still
  during a model call. A slow model costs wall-clock time and nothing else: as the harness stands,
  whether the task succeeds does not depend on how long the model takes.
- The model call is made in `inspect/policy.py` (class `AzureAgentClient`) with the OpenAI Python
  client's Responses API, inside the simulator's process. If `L4_INSPECT_HARD_TIMEOUT_S` is above
  zero, each call is made in a new worker process instead (`inspect/planner_http_worker.py`).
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
  and counted as a failed episode. Look for an `"error"` entry in `_result.json`.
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
prompt below.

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

Paste the one for you as the first message in your Claude Code. It makes your Claude check the
setup, run the baseline and report where the time goes. Describe the method you want to test once
you have seen the baseline.

For `rah`, in `claude-rah`:

```text
I'm rah, one of the two authors of a paper on real-time agentic robotics. A robot agent driven by
an LLM waits a long time on every model call. We want to propose methods that make such agents
usable in real time, and test them in simulation with the RoboDojo benchmark on this shared pod.
My co-author cho works in /workspace/authors/cho on branch cho with their own Claude. You and I
work in /workspace/authors/rah on branch rah.

An earlier session set the pod up, and no experiment has been run yet. Start by reading
START_HERE.md and CLAUDE.md in this directory and /workspace/README.md. They say what has been
checked, what has not, and where the traps are.

Then do these in order:
1. Check that the setup works for me: run RoboDojo's doctor and the one-episode demo run from
   START_HERE.md, and confirm from the result file that the episode really ran.
2. Run the stock LLM agent (RoboDojo/XPolicyLab/policy/GPT_6_Astra_Direct_EEF) for one episode of
   general_pickup with the settings in my .env, first capped at 10 model calls, then without the
   cap. If the endpoint, key or model is not configured, tell me exactly what to put into .env
   and do not work around it. This agent has never talked to a real model on this pod, so expect
   to debug the first run.
3. Report the baseline from that run's transcript: how many model calls, the latency of each, the
   time spent waiting for the model against the wall-clock time of the episode, how many
   simulation steps were executed, and whether the task succeeded.

Stop there and show me the numbers. I will then describe the first method I want to test. Do not
design methods on your own, but do tell me what you notice about where the time goes.

With every number, say that it comes from Isaac Sim 6.1 with the unofficial port, which GPU the
pod has, and whether another simulation was running at the time.
```

For `cho`, in `claude-cho`:

```text
I'm cho, one of the two authors of a paper on real-time agentic robotics. A robot agent driven by
an LLM waits a long time on every model call. We want to propose methods that make such agents
usable in real time, and test them in simulation with the RoboDojo benchmark on this shared pod.
My co-author rah works in /workspace/authors/rah on branch rah with their own Claude. You and I
work in /workspace/authors/cho on branch cho.

An earlier session set the pod up, and no experiment has been run yet. Start by reading
START_HERE.md and CLAUDE.md in this directory and /workspace/README.md. They say what has been
checked, what has not, and where the traps are.

Then do these in order:
1. Check that the setup works for me: run RoboDojo's doctor and the one-episode demo run from
   START_HERE.md, and confirm from the result file that the episode really ran.
2. Run the stock LLM agent (RoboDojo/XPolicyLab/policy/GPT_6_Astra_Direct_EEF) for one episode of
   general_pickup with the settings in my .env, first capped at 10 model calls, then without the
   cap. If the endpoint, key or model is not configured, tell me exactly what to put into .env
   and do not work around it. This agent has never talked to a real model on this pod, so expect
   to debug the first run.
3. Report the baseline from that run's transcript: how many model calls, the latency of each, the
   time spent waiting for the model against the wall-clock time of the episode, how many
   simulation steps were executed, and whether the task succeeded.

Stop there and show me the numbers. I will then describe the first method I want to test. Do not
design methods on your own, but do tell me what you notice about where the time goes.

With every number, say that it comes from Isaac Sim 6.1 with the unofficial port, which GPU the
pod has, and whether another simulation was running at the time.
```
