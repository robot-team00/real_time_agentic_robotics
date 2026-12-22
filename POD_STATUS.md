# Pod status and hand-off, 2026-12-22

Written at the end of the session that checked the new pod and then gave the agent its client for
Claude, for both authors (`rah` and `cho`) and for the Claude Code sessions that work with them.
It says where things stand and what to do first.
The same file is in both authors' branches. The evidence it cites is on the pod, in rah's directory.

This file is newer than `START_HERE.md`, `CLAUDE.md` and the pod's README (`/workspace/README.md`),
which were written on the previous pod. What they say about how the pod is organised and how to run
things still holds. Where they give hardware, timings, "what has been run on this pod" or the
agent's model, this file is right. The prompts for the first session are here. The new-pod steps in
`START_HERE.md` ("Moving to another pod") have been carried out for this pod: do not repeat them.

## In short

- **The setup works on the new pod.** The simulator starts, RoboDojo's doctor passes, and the
  `stack_bowls` demo episode ran all 800 steps twice from rah's directory. The shared environment
  was saved afterwards with the code compiled for this GPU. Restoring that snapshot has not been
  tried yet (Known problems, 7).
- **This pod is about half as fast per simulation step as the previous one**: 3.9 steps per second
  for the demo episode, against about 8. A baseline and the runs compared with it have to come
  from the same pod.
- **The agent's model is Claude Sonnet 5.6 for now, and the agent has a client for it** (decided
  by rah on 2026-12-22; Claude Fable 5.2 is one setting away). The stock agent could only talk to OpenAI's API. It now has a client for
  the Claude Messages API, which is the default and the same code in both branches. The client
  was tested without a key, against a local stand-in for the API, by itself and in the simulator.
  See "The model".
- **One episode has run on the real model**, from rah's directory: `general_pickup` on Sonnet 5.6,
  capped at 10 calls, succeeded after 7 calls for about $0.16. No experiment has been run, and
  cho's `.env` holds no key yet.
- **In cho's environment the Anthropic SDK was installed. Nothing has been run there.**
- **`main`, `rah` and `cho` are identical.** Individual research has not started.
- Some things are wrong or different here. None blocks work. They are under "Known problems".

## The pod

| | Now | Previous pod |
|---|---|---|
| GPU | NVIDIA RTX 4000 Ada Generation, 20 GB | RTX PRO 4500 Blackwell, 32 GB |
| NVIDIA driver | 595.112.07 | the same |
| CPU | AMD EPYC 7352; we may use 7.65 cores (RunPod lists 9 vCPU), 48 are visible | AMD EPYC 7443; 10.2 cores |
| RAM limit | 50 GB | 62 GB |
| Local disk | 50 GB, 21 GB free; the shared environment takes 29 GB | 50 GB |
| Simulator | Isaac Sim 6.1.0 through the unofficial RoboDojo port | the same |
| Current environment snapshot | `rtar-env-20261222-063447.tar.zst`, 12.5 GB | `rtar-env-20261222-030249.tar.zst` (still kept) |

`rtar-simcheck` prints "RAM limit 264 GB" and "CPU limit 48 cores" on this pod. Those are the
host's totals, not our limits (Known problems, 2).

## The model: Claude Sonnet 5.6

The agent runs on Claude Sonnet 5.6, model ID `claude-sonnet-5-6`, through the Claude Messages API
with each author's own key. **The client for it exists and is the default** (`L4_INSPECT_PLANNER`
unset means `sonnet`). `L4_INSPECT_PLANNER=fable` selects Claude Fable 5.2 (`claude-fable-5-2`)
with the same client. It is the same code in all branches.

**What has been run, and what has not.** The client was tested without a key, against a local
stand-in for the API (`tools/fake_claude_api.py`): 31 offline tests of the client and of the
agent's loop, and episodes of `general_pickup` in the simulator, all from rah's directory
("What was checked on this pod"). **One episode has run on the real API** (2026-12-22, rah's key, Sonnet 5.6, effort `medium`,
capped at 10 calls): every request was accepted, the task succeeded after 7 calls, and the cache
was read on every call after the first. Latency per call was 2.6 to 4.1 s for five calls and 21 s
and 41 s for the two in which the model thought for long; about 1.8 s of every call passed before
the first event. It cost about $0.16. One episode is not a baseline.

**Where the code is.**

- `RoboDojo/XPolicyLab/policy/GPT_6_Astra_Direct_EEF/inspect/claude_messages.py`: turns the
  agent's conversation into a Messages request, makes the streamed call with the Anthropic Python
  SDK and turns the answer back into the form the agent's loop reads.
- `inspect/policy.py`, same directory: the planners `sonnet` and `fable`, `_claude_complete` in
  `AzureAgentClient`, `_claude_failure` (which failures are retried), and the refusal check in
  `JointAgentPolicy.act`. The OpenAI paths (`astra`, `gpt55`) are unchanged.
- `eval.sh`, `setup_eval_env_client.sh`, `install.sh` there, and `tools/requirements-agent.txt`:
  the SDK is pinned (`anthropic==2.24.0`) and is installed in both authors' `envs/RoboDojo`.
- `RoboDojo/src/eval_client/isaacsim6_launch.py`, `run_to_exit`: ends the simulator process when
  a failure leaves the eval client's `main()` (Known problems, 11).
- The agent's `README.md` has the table of settings. Keep that table and this section in step.

**What a call sends.** These settings define the baseline. They are recorded in every transcript
under `policy_config.policy_config.request`.

| Setting | Baseline | Variable |
|---|---|---|
| Thinking depth (`output_config.effort`) | `medium`, set in `eval.sh`. Also Sonnet 5.6's own default (Fable's is `high`) | `L4_INSPECT_REASONING_EFFORT` |
| Camera images of earlier turns | all kept (`0` is refused, see below) | `L4_INSPECT_KEEP_ALL_IMAGES` |
| Prompt caching | on, 5-minute lifetime | `L4_INSPECT_PROMPT_CACHE` (`5m`, `1h`, `off`) |
| Output limit (`max_tokens`) | 32,000, shared by thinking and the tool call | `L4_INSPECT_MAX_OUTPUT_TOKENS` |
| Timeout | 300 s without a byte from the stream; not a limit on the whole call | `L4_INSPECT_TIMEOUT_S` |
| Thinking text in the transcript | none (`omitted`) | `L4_INSPECT_THINKING_DISPLAY=summarized` |
| Fast mode | off (it costs more, and not every model offers it) | `L4_INSPECT_SPEED=fast` |
| Model calls per episode | at most 100 | `L4_INSPECT_MAX_LLM_CALLS` |

Fixed in the code: one tool call per reply, no fallback model (a refusal is recorded and ends the
episode), and no retries inside the SDK. The agent's own loop retries a failed call up to three
times, and `latency_s` includes those retries.

`with-keys` reads `.env` after the command line. A setting written in `.env` therefore wins over
the same variable in front of the command, the call cap included. Keep `.env` to the key, and put
settings in front of the command.

**The rule every method has to keep: earlier turns must not change.** Claude ties each block of
its thinking to everything that was sent before it. A request in which an earlier turn differs
from what was sent before is rejected with HTTP 400 for every account, and sending it again fails
the same way. The conversation may only grow at its end. That is why all camera images stay in
it, and why `L4_INSPECT_KEEP_ALL_IMAGES=0` is refused at the start of a run. A method that
shortens or rewrites the history has to remove the thinking blocks too (the Claude documentation,
"Preserved thinking", lists what is allowed). The stand-in applies this check, so
`tools/agent_offline_run.sh` shows a violation for free.

**What the transcript records for each model call** (`transcript[i]` in
`l4_inspect_transcript.json`):

- `latency_s`: the time around the whole call, the agent's retries included.
- `usage`: `input_tokens` are the tokens that were not read from the cache;
  `cache_read_input_tokens` and `cache_creation_input_tokens` are the rest of the input;
  `output_tokens` include thinking.
- `response.timing`: `started_unix_s` (clock time at the start of the call, so the time between
  calls can be computed), `first_event_s` (connecting, uploading the request and waiting for the
  model to start), `request_bytes`, `request_s`, and for each content block its type with start
  and end: thinking first, then the tool call.
- `finish_reason`, `response.request_id`, and `response.refusal` if the model declined.

The transcript does not record the episode's own start and end, the time the planner takes or the
time of the robot's motion. Take those from the differences between calls and from the log.

**Costs of the client that are already known** (measured against the stand-in, so without the
network and the model):

- Every request carries all images again. It grows by about 0.43 MB per observation: 0.43 MB at
  the first call, 1.7 MB at the fourth, about 43 MB at the hundredth (the API's limit is 128 MB
  and 600 images). Uploading it is part of every call's latency.
- Importing the SDK takes 60 to 90 s in every new process on this pod, because the package is
  about 4,000 small files on the network volume. The client does it when the agent is built,
  before the first timed call, so it lengthens the start of every run and is not in any
  `latency_s`. Installing the SDK on the local disk would remove it; that means changing the
  shared environment, so agree on it first.
- The SDK drops a connection that has been idle for 5 s. Most calls follow a robot move, so most
  open a new connection, and that time is inside the call's latency.
- A cached prefix lives 5 minutes from its last use. If a model call and the move after it take
  longer together, the next call pays the full input price and time again; in the transcript
  that call shows `cache_read_input_tokens: 0`.

**The task's own limit.** `general_pickup` ends after 200 simulation steps (8 s of robot time),
and the agent refuses a move longer than 250 steps. The step limit usually ends an episode long
before 100 model calls. A run capped at 10 calls is not the first ten calls of an uncapped run:
the system message tells the model its call budget.

**Key.** Put `ANTHROPIC_API_KEY=<your key>` into your `.env` yourself (the line is there,
commented out; the comment lines around it still describe an OpenAI endpoint and can be ignored).
Use a key and not the `ant auth login` browser sign-in: that is stored in the home directory,
which both authors share and which a restart wipes. Without a key a run stops before the
simulator starts, with `[CLIENT][ERROR] No model key`. Fable 5.2 also needs an organization with
30-day data retention; with zero data retention the API answers HTTP 400.

**Cost, estimated and not measured.** Sonnet 5.6 costs $2 per million input tokens and $10 per
million output tokens; cached input costs $0.10 per million to read and about $2.50 to write.
Fable 5.2 costs four times as much ($8 and $40). A 640 x 480
camera image is 414 tokens. Assuming three cameras, all images kept and 500 to 2,000 thinking
tokens per call, an episode of 100 calls comes to roughly $2 to $4 with prompt caching and $20
to $40 without it; 20 to 30 calls, which is more likely for this task, to $0.3 to $1; a run capped
at 10 calls to $0.2 to $0.8. The cost grows faster than the number of calls, because every call
reads the whole conversation again. The capped run gives the real figure. With caching the
requests stay far below the rate limits of a new organization.

**Checks that cost nothing.** Run them after every change to the agent and before a paid run:

```bash
cd "$RTAR_AUTHOR_DIR"
python tools/test_claude_client.py     # about 90 s: the client and the agent's loop, no simulator
tools/agent_offline_run.sh             # about 4 minutes: one episode in the simulator
```

Both use the stand-in, which answers with a script (a few small moves, then `give_up`) and
rejects what the documentation says the API rejects. They show that the agent, the planner, the
simulator and the transcript work together and that the conversation is one the API should
accept. They cannot show what the model does.

## What was checked on this pod

All of it as author rah on 2026-12-22, with no other simulation running. The raw output is in
`/workspace/authors/rah/runs/pod-check-20261222-rtx4000ada/`.

| Check | Result |
|---|---|
| `rtar-simcheck` | physics passes (11 s); renderer passes (188 s the first time, 14 s afterwards) |
| RoboDojo's doctor | 19 pass, 0 fail, 1 warning (the checkpoint check is skipped without `--ckpt`) |
| `stack_bowls` with the demo policy, first episode on this GPU (after `rtar-simcheck` had compiled the renderer's shaders) | all 800 steps, `_result.json` without an `error` entry, three videos of 801 frames; 387 s, of which 179 s until the first step |
| The same, second episode | all 800 steps; 289 s, of which 82 s until the first step |
| Step rate | 3.9 steps per second in both episodes, about 255 ms per step |
| Rendering | the videos show the same scene as the previous pod's, with no black or frozen frames |
| Peak use of a demo episode | 6.9 GiB of GPU memory and 10.3 GiB of RAM for the simulator process (the two figures come from different episodes) |
| `rtar-sim-status` | listed the episode as rah's in all 34 samples while it ran, and no simulation afterwards. Asked as cho while rah's simulator was loaded, `rtar-sim-status --check` exited with 75 and named rah |
| Restoring the environment (in `bootstrap.sh`) | 134 s; the whole bootstrap took 148 s |
| `rtar-env-save` | 12,476,781,755 bytes in about 2 minutes. The archive was read to its end without an error, and the 35 files in it that were compared, all compiled for this GPU, are identical to those on the disk. Restoring it has not been tried |
| The agent's Claude client, without the simulator (`python tools/test_claude_client.py`) | 31 of 31 tests pass in about 80 s: the conversion of the conversation, the request settings, and the agent's loop with the real SDK against the stand-in (a whole episode, a second episode, a reply without a tool call, a cut-off reply, a move the agent refuses, a refusal, an overloaded API, an error inside a stream, a stream that ends early, a rejected key, a missing key, settings that are refused, an edited history) |
| `general_pickup` with the LLM agent against the stand-in (`tools/agent_offline_run.sh`), twice | the episode ran both times: 4 model calls, three end-effector moves planned and executed (each asked for the right hand 2 cm higher; it rose by 1.9 cm each time), then the scripted `give_up`. Every request was accepted, no earlier turn changed from one request to the next, and each call read from the cache what the call before had written. The requests grew from 0.43 to 1.7 MB. `_result.json` shows one failed episode and no `error` entry, with three videos. 3 min 50 s and 3 min 1 s in all, the first with scenes this GPU had not rendered yet |
| The same with the stand-in rejecting the key | the agent stops with `HTTP 401 ... invalid x-api-key`, the simulator process ends by itself and the run exits with code 1 after 2 min 57 s (Known problems, 11) |
| `stack_bowls` with the demo policy after the change to the eval client's `main.py` | all 800 steps, `_result.json` without an `error` entry; 4 min 30 s |
| An agent run without a key | stops after 12 s, before the simulator starts, with `[CLIENT][ERROR] No model key` and exit code 1 |
| `general_pickup` on the real Claude Sonnet 5.6, capped at 10 calls | success after 7 model calls and 5 min 20 s in all; 79 s of that were model calls. 87,017 input tokens read from the cache, 21,624 written, 10,026 output tokens, about $0.16. Transcript in `agent_traces/20261222T141449Z/` |
| Network from the pod | the Claude API answers (HTTP 401 without a key), PyPI answers, and GitHub can be read with rah's key (each checkout has its own) |

## Not checked on this pod

- Anything in cho's environment. Only the Anthropic SDK was installed there.
- The agent on Claude Fable 5.2, and more than one episode on the real model.
- A successful episode of the agent, and a long one. The stand-in makes three small moves and
  gives up: the longest conversation tested in the simulator had 16 calls (6.8 MB in the last request,
  0.54 s for a call that waits for no model), and the offline
  tests go no further than five.
- The cloth and liquid tasks, more than one environment in a process, two simulations at once.
- A RoboDojo run of one author being refused while the other simulates. Only the status check
  was asked as cho.
- A restore of the new snapshot. The first start after the next restart is that test, and Known
  problems, 7, says what to do if it fails.

## Known problems on this pod

1. **Simulation steps take twice as long as on the previous pod.** The demo episode steps at 3.9
   per second here, against 8.0 there (6.3 in the previous pod's one slow run), and reaches its
   first step after 82 s, against about 60 s. Measured and ruled out: the CPU limit (the simulator
   used 3 of the 7.65 cores and was never held back while stepping), a full GPU (30 % busy on
   average, 7 of 20 GB), another simulation, and a difference in code or packages (both are the
   same). Not determined: how the slowdown divides between the older CPU model, the smaller GPU,
   and this host's habit of lowering the CPU clock for work that comes in short bursts. That last
   effect was measured by itself: a core that is busy only half of the time runs at 1.5 GHz
   instead of 3.2 GHz, and its code then runs at a little under half of full speed.
   One short test would show whether there is a remedy: the same episode confined to four CPU
   cores, `bash /workspace/authors/rah/runs/pod-check-20261222-rtx4000ada/run_timed.sh cpus4 taskset -c 0-3`
   (about 5 minutes, with the pod free; the script runs as rah and writes into rah's directory,
   so it is a job for rah's session). Clearly more than 3.9 steps per second would mean that
   confining the simulator to a few cores helps. It would not say why: on four cores the launcher
   also starts 4 threads instead of 16 (problem 3), so the clock scaling and the thread count
   change together. Decide this before the baseline, because it changes every wall-clock number.
   What it means for the experiments:
   - Do not compare wall-clock numbers across pods. Give the GPU and CPU model with each one.
   - The simulation stands still during a model call, so the same model latency is a smaller
     share of a longer episode here. Report model latency and simulation steps separately from
     the episode's wall-clock time, and take baseline and method runs on the same pod.
   - Code that runs on the pod in short bursts (planning, image encoding) can take up to twice
     as long as the same code in a tight loop. Measure such latencies inside a real run.
2. **`rtar-simcheck` shows the wrong RAM and CPU limits.** It reads them from files this host does
   not have (it uses the older cgroup v1 layout) and falls back to the host's totals, with a stray
   error line. The real limits are in the table above. Its warning for less than 32 GB of RAM
   cannot fire here.
3. **One of Isaac Sim's thread pools has 16 threads here; on the previous pod it had 10.**
   `RoboDojo/src/eval_client/isaacsim6_launch.py` reads the CPU limit from the same missing file.
   It did not hold the demo episode back: the CPU limit was never reached while stepping, and on
   the previous pod 16 and 10 threads gave about the same step rate. A run with fewer threads has
   not been made on this pod, so the setting is not ruled out as a part of problem 1, and it may
   matter more with heavier scenes or more environments. The file is project code and identical in
   both checkouts: change it through `main`, not in one branch, and agree on it before either
   author takes a baseline.
4. **Where each Claude keeps its login and history.** `claude-rah` uses
   `/workspace/claude/config-rah`; rah logged in there on 2026-12-22. The pod's README
   (`/workspace/README.md`) still says "`config/` = rah": `/workspace/claude/config` holds the
   sessions that set the pod up, and `claude-rah` does not read it. `claude-cho` uses
   `/workspace/claude/config-cho`, which is empty: cho logs in once with `/login`. The session
   that wrote this file was started as plain `claude`, without an author environment: the
   simulation check, `with-keys` and the transcript directory do not work in it, and its
   conversation is on the pod's local disk and is lost at the next restart. Do not continue the
   experiments there: work in `claude-rah`. `claude-rah --continue` cannot resume it or the
   set-up sessions. Of that session, this file, the code it committed and the evidence
   directories are what remains. A `claude-rah` session opened at 06:17 UTC on 2026-12-22,
   outside tmux, was still open when this file was written: continue in it or close it, so that
   one Claude works in rah's checkout.
5. **In the first terminal after a restart or on a new pod, `claude` and `claude-<name>` are not
   found.** The short commands exist only in terminals opened after
   `bash /workspace/setup/bootstrap.sh` has run: open a new terminal, or run `source ~/.bashrc`
   in the old one. Before that, `/workspace/setup/bin/claude-<name>` works. Reinstalling Claude
   Code is never needed.
6. **The one-simulation rule has holes.** RoboDojo's automatic check stops you only while the
   other author simulates, not for a second simulation of your own (two sessions of the same
   author). `rtar-simcheck` prints a warning and starts anyway, `rtar-env-save` does not look at
   all, and `rtar-simcheck` is invisible to the other author for a few seconds at the start of
   each of its two tests. A RoboDojo command started outside `claude-<you>` or `shell-<you>`
   (`RTAR_AUTHOR` empty) skips the check silently. So: one Claude session per author, and before
   a simulation, a simcheck or a save run `rtar-sim-status` and start only if it lists no
   simulation at all. Do not go by its last line or its exit code: while a simulation of your own
   runs it still ends with "the pod is free for your simulation", and the exit code is 0 unless
   you add `--check` and the other author is simulating.
7. **The next `rtar-env-save` deletes the previous pod's snapshot.** The script keeps the newest
   two. `rtar-env-20261222-030249.tar.zst` is the only snapshot of this environment whose restore
   has been tested; today's has not been restored yet. Until a restart has shown that today's
   snapshot works, every save has to keep the old one: `RTAR_SNAPSHOTS_KEEP=3 rtar-env-save` for
   the next save, 4 for the one after it, and so on. Every save needs about 12 GiB of free space
   on the volume while it runs, and every snapshot that is kept goes on using that much: the three
   snapshots there now take 34 GB together. How full the volume is cannot be seen from inside the
   pod (`df` shows the whole storage cluster): look it up in the RunPod console before a save. A
   save takes about 2 minutes and several CPU cores, so do not start one during a simulation.
   If today's snapshot does not restore after a restart, or restores and the simulator then does
   not start, go back to the old one:
   `echo rtar-env-20261222-030249.tar.zst > /workspace/shared/env-snapshots/CURRENT`, then
   `bash /workspace/setup/env_snapshot.sh restore --force`, then `bash /workspace/setup/bootstrap.sh`.
   The forced restore is needed in the second case: without it nothing is restored while an
   environment is present.
8. **Some compiled code is not in the snapshot.** The first episode on a new GPU compiles shaders
   and the GPU code of the motion planner; on this pod the planner's code took most of the extra
   time (about 65 of the 98 s). What `rtar-simcheck` and the `stack_bowls` episode needed is saved.
   Not saved: scenes that had not been rendered on this GPU before the save (`general_pickup` was
   rendered later, so it compiles again after a restart, and every other task compiles at first
   use), the planner's GPU code for a Python process outside the simulator
   (first use compiles for about a minute), and the driver's own caches in `/root/.nv` and
   `/var/tmp` (rebuilt after every restart; the renderer starts just as fast without them, and the
   cost for a first episode was not measured). Keep the first episode of a task after a restart
   out of wall-clock figures: the first agent episode on this pod took 3 min 50 s against the
   stand-in, a later one 3 min 1 s.
9. **Numbers in the older documents describe the previous pod.** "About ten CPU cores" is 7.65.
   "About 3 minutes" and "8 steps per second" for the demo episode are 4.8 minutes and 3.9. The
   table "What has been run on this pod" in the pod's README (`/workspace/README.md`), and the
   memory figures for `general_pickup` (8 GB of GPU memory, 16 GB of RAM), are from the RTX PRO
   4500 Blackwell and were not measured again. The restore takes 134 s, not 104 s.
10. **Smaller traps.**
    - Inside `shell-<you>`, a nested shell (`bash`, a new tmux window) falls back to the pod's
      system Python, although `RTAR_AUTHOR` is still set. The sign is that the `(<you>)` in front
      of the prompt is gone. Start `shell-<you>` again there.
    - A `python -c` or a test script started from inside `policy/GPT_6_Astra_Direct_EEF/` fails
      with errors such as `module 'inspect' has no attribute 'signature'`: the agent's `inspect/`
      directory hides Python's own `inspect` module there. Run such checks from another directory.
    - OpenCV in the simulator environment cannot open the episode videos: `cv2.VideoCapture`
      returns no frames and no error. Read them with `imageio`.
    - Git has no identity in either checkout, so the first commit fails until it is set.
    - `rtar-sim-status | head -1` ends in a Python traceback (a closed pipe), and for a second
      while a simulator shuts down the status shows it as "not a RoboDojo task ... starting".
      Both are harmless.
    - One `pip` call from the pod failed with "Network is unreachable" and the next two worked.
      Try again before suspecting the pod.
    - RunPod puts its own key, `RUNPOD_API_KEY`, into the environment of the terminals, of Jupyter
      and of Claude Code. Do not print the environment into logs or transcripts.
11. **A run that fails outside the model's doing writes no result, and used to leave its simulator
    running.** A rejected key, missing credits, an API error after the retries or a request the
    API rejects raise `InfrastructureFailure` in the agent, which no handler of the eval client
    catches. On 2026-12-22, with a rejected key, Isaac Sim 6.1 then did not finish its own
    shutdown: the process kept 6 GB of GPU memory and stayed listed as rah's running simulation,
    which locks the other author out, until it was stopped by hand after four minutes.
    `run_to_exit` in `RoboDojo/src/eval_client/isaacsim6_launch.py` now prints the error and ends
    the process, and the run exits with code 1 (checked with the same rejected key: the pod was
    free three minutes after the start). What remains:
    - Such a run writes no `_result.json`. The reason is in the log (`InfrastructureFailure: ...`).
      Its transcript has `failure_kind: "infrastructure"` and the HTTP status counts in
      `policy_config.provider_status`; `error_message` names the status and the error type,
      and `official_success` is not a result there (it showed `true` for the rejected key).
    - A failure of the model (it gives up, runs out of calls or steps, answers three times without
      a tool call, or refuses) is different: the episode counts as failed, `_result.json` has no
      `error` entry and the exit code is 0. The transcript's `termination_reason` says which.
    - After any run that failed, run `rtar-sim-status`. A simulator of your own that is still
      listed has to be stopped: `kill <pid>` was enough.

## New to RunPod or the Claude API

**RunPod.** The pod is a rented GPU machine in RunPod's cloud. It is billed for every hour it
runs, whether or not anyone uses it, and both authors work on the same one.

- Reaching it: in the RunPod console open the pod and choose "Connect". The web terminal works in
  the browser. For SSH, add your public key to the RunPod account first, then use the `ssh` line
  the console shows. Whoever owns the RunPod account has to give you access to it.
- Everything you do there starts with `claude-<you> --tmux` (Claude Code as you) or `shell-<you>`
  (a plain terminal as you). Both put you in `/workspace/authors/<you>` with your environment.
- Only `/workspace` survives when the pod is stopped or replaced. After a restart, run
  `bash /workspace/setup/bootstrap.sh` once (about 2.5 minutes), then open a new terminal.
- One simulation at a time: `rtar-sim-status` shows whether the other author is simulating.
- `/workspace/README.md` describes the machine in full.

**The Claude API.** The robot agent calls Claude through Anthropic's API, which is paid per token
and is separate from a claude.ai subscription and from the login of Claude Code.

- Create an account in the Claude Console (platform.claude.com), add credits under Billing, and
  create an API key under "API keys". The key starts with `sk-ant-`.
- On the pod, write it into the last line of `/workspace/authors/<you>/.env` with an editor:
  `ANTHROPIC_API_KEY=sk-ant-...`, nothing else on the line. Do not paste it into a chat.
- A command that needs the key is started as `with-keys <command>`. The key is in no other
  process's environment.
- "The model" above says which model is called, what a run costs and which checks cost nothing.

## What each author does next

1. Open a terminal on the pod and set your git identity:
   `git -C /workspace/authors/<you> config user.name "..."`, and the same for `user.email`. The
   repository is public; a GitHub no-reply address keeps your e-mail out of it.
2. In that terminal, open `/workspace/authors/<you>/.env` in an editor (`nano` is installed),
   remove the `#` in front of `ANTHROPIC_API_KEY=` in the last line and add your key. Leave the
   lines about an OpenAI endpoint above it commented out. Do this yourself: the key should not
   pass through Claude.
3. Start your Claude: `claude-rah --tmux` or `claude-cho --tmux`. With `--tmux` it keeps running
   when the connection drops, and the same command brings you back to it. cho logs in once with
   `/login`. If the command is not found, see Known problems, 5. One Claude session per author:
   rah, see Known problems, 4, for the sessions that are still open.
4. Paste your prompt (below) as the first message. Your Claude checks your environment, runs the
   checks of the agent that cost nothing, then runs one episode of `general_pickup` with the real
   model capped at 10 calls, and after your go-ahead one without the cap. It reports the baseline:
   the latency and tokens of each model call and where the episode's time goes. It asks before
   each run that costs money; "The model" says what a run can cost.
5. Then describe the first method you want to test. The code to change is in
   `RoboDojo/XPolicyLab/policy/GPT_6_Astra_Direct_EEF/`. Commit on your own branch. A change both
   authors need (the client, the eval client, a setup script) goes to `main` through a pull
   request that the other author merges, so that both see it.

Three things the two authors have to agree on before either takes a baseline, because both
branches need the same answer:

- **What latency costs.** In the stock harness the simulator is not stepped while the agent waits
  for the model, so latency costs wall-clock time and nothing else, and a faster agent does not
  succeed more often (`START_HERE.md`, "The stock agent, in short"). Either the methods are
  compared by time alone, or the harness is changed so that simulated time passes during a model
  call.
- **The baseline's settings** in "The model": effort `medium`, all images kept, the 5-minute
  cache, no fast mode. Each one changes what a latency means.
- **Two settings of the simulator that change every wall-clock number**: whether it is confined
  to a few CPU cores (Known problems, 1) and how many threads it starts (Known problems, 3).

Transcripts do not name the commit that produced them (`policy_config.code.commit` is empty in
this repository). Note the output of `git rev-parse HEAD` with every baseline and method run;
`policy_config.code.adapter_sha1` changes whenever the agent's code changes.

## Prompts for the first session

For `rah`, in `claude-rah`:

```text
I'm rah, one of the two authors of a paper on real-time agentic robotics. A robot agent driven by
an LLM waits a long time on every model call. We want to propose methods that make such agents
usable in real time, and test them in simulation with the RoboDojo benchmark on this shared pod.
The agent's model is Claude Sonnet 5.6 (claude-sonnet-5-6) for now. My co-author cho works in
/workspace/authors/cho on branch cho with their own Claude. You and I work in
/workspace/authors/rah on branch rah.

The pod was replaced on 2026-12-22. An earlier session checked the setup on the new pod and gave
the agent a client for the Claude API. That client passes its offline tests, and one capped episode on the real model has run from
rah's directory. No experiment has been run. Start by reading POD_STATUS.md in this directory, then START_HERE.md and CLAUDE.md
here and /workspace/README.md. POD_STATUS.md is the newest: where the others disagree with it, it
is right. The pod's checks for a new pod (rtar-simcheck, rtar-env-save) were done: do not repeat
them.

Then do these in order:
1. Check that this session has my environment: run RoboDojo's doctor and the client's offline
   tests (python tools/test_claude_client.py). Both are free. The demo episode and the offline
   agent episodes already ran from my directory on this pod (POD_STATUS.md has the results), so
   do not repeat them.
2. Run the agent for one episode of general_pickup with the real model, capped at 10 model calls
   (L4_INSPECT_MAX_LLM_CALLS=10 in front of the command, EVAL_NUM=1, started through with-keys).
   Before you start, tell me the settings the run will use (POD_STATUS.md, "The model", has the
   table) and what it can cost, and wait for my go-ahead. If my key is not in .env, tell me
   exactly what to put there and do not work around it. If the API rejects a request, show me what it answered before you change
   anything, and repeat the offline checks after any change to the agent.
3. Tell me what the capped run cost and what it showed. Remind me of the two open decisions
   that change every wall-clock number (POD_STATUS.md, Known problems 1 and 3), and wait for my
   go-ahead. Then run one episode without the cap.
4. Report the baseline from that run's transcript and log: how many model calls; for each one the
   latency, the tokens (cached and not) and how the time divides into the wait for the first
   event, thinking and the tool call; the time between calls; how many simulation steps were
   executed; the wall-clock time of the whole run; and whether the task succeeded.

Stop there and show me the numbers. I will then describe the first method I want to test. Do not
design methods on your own, but do tell me what you notice about where the time goes.

Before each simulation, run rtar-sim-status and start only if it lists no simulation; if it lists
one, tell me and wait. The pod runs one simulation at a time, and the automatic check stops me
only while cho is simulating, not for a second simulation of my own. After a run that failed,
check rtar-sim-status again: a simulator of mine that is still listed has to be stopped. With
every number, say that it comes from Isaac Sim 6.1 with the unofficial port, which GPU and CPU
the pod has, and whether another simulation was running. Change nothing outside my directory, and
ask me before running rtar-env-save: it replaces the snapshot both of us restore from.
```

For `cho`, in `claude-cho`:

```text
I'm cho, one of the two authors of a paper on real-time agentic robotics. A robot agent driven by
an LLM waits a long time on every model call. We want to propose methods that make such agents
usable in real time, and test them in simulation with the RoboDojo benchmark on this shared pod.
The agent's model is Claude Sonnet 5.6 (claude-sonnet-5-6) for now. My co-author rah works in
/workspace/authors/rah on branch rah with their own Claude. You and I work in
/workspace/authors/cho on branch cho.

The pod was replaced on 2026-12-22. An earlier session checked the setup on the new pod and gave
the agent a client for the Claude API. That client passes its offline tests, and one capped episode on the real model has run from
rah's directory. No experiment has been run. Nothing has been run in my environment on this pod. Start by reading POD_STATUS.md in this
directory, then START_HERE.md and CLAUDE.md here and /workspace/README.md. POD_STATUS.md is the
newest: where the others disagree with it, it is right. The pod's checks for a new pod
(rtar-simcheck, rtar-env-save) were done: do not repeat them.

Then do these in order:
1. Check that the setup works for me: run RoboDojo's doctor and the one-episode demo run from
   START_HERE.md, and confirm from the result file that the episode really ran. On this pod that
   episode takes about five minutes.
2. Check the agent in my environment without a key: the client's offline tests
   (python tools/test_claude_client.py), then one offline episode in the simulator
   (tools/agent_offline_run.sh). Both are free. Compare what you see with the results from rah's
   directory in POD_STATUS.md. The client is the same code in both branches: if something in it
   looks wrong, tell me and do not repair it in my branch alone.
3. Run the agent for one episode of general_pickup with the real model, capped at 10 model calls
   (L4_INSPECT_MAX_LLM_CALLS=10 in front of the command, EVAL_NUM=1, started through with-keys).
   Before you start, tell me the settings the run will use (POD_STATUS.md, "The model", has the
   table) and what it can cost, and wait for my go-ahead. If my key is not in .env, tell me
   exactly what to put there and do not work around it. If the API rejects a request, show me what it answered before you change
   anything, and repeat the offline checks after any change to the agent.
4. Tell me what the capped run cost and what it showed. Remind me of the two open decisions
   that change every wall-clock number (POD_STATUS.md, Known problems 1 and 3), and wait for my
   go-ahead. Then run one episode without the cap.
5. Report the baseline from that run's transcript and log: how many model calls; for each one the
   latency, the tokens (cached and not) and how the time divides into the wait for the first
   event, thinking and the tool call; the time between calls; how many simulation steps were
   executed; the wall-clock time of the whole run; and whether the task succeeded.

Stop there and show me the numbers. I will then describe the first method I want to test. Do not
design methods on your own, but do tell me what you notice about where the time goes.

Before each simulation, run rtar-sim-status and start only if it lists no simulation; if it lists
one, tell me and wait. The pod runs one simulation at a time, and the automatic check stops me
only while rah is simulating, not for a second simulation of my own. After a run that failed,
check rtar-sim-status again: a simulator of mine that is still listed has to be stopped. With
every number, say that it comes from Isaac Sim 6.1 with the unofficial port, which GPU and CPU
the pod has, and whether another simulation was running. Change nothing outside my directory, and
ask me before running rtar-env-save: it replaces the snapshot both of us restore from.
```

## Changes to shared files that would fix the problems above

None of these was made. Each touches something both authors use, so agree first, and for the
setup scripts run `tools/sync_pod_setup.sh` and commit on `main` afterwards.

- `/workspace/setup/simcheck.sh`: when the cgroup v2 files are missing, read
  `/sys/fs/cgroup/memory/memory.limit_in_bytes` and `/sys/fs/cgroup/cpu/cpu.cfs_quota_us` with
  `cpu.cfs_period_us` (problem 2). Let it stop when `rtar-sim-status --check` reports the other
  author (problem 6).
- `RoboDojo/src/eval_client/isaacsim6_launch.py`: the same fallback for the CPU limit (problem 3).
  It changes one of Isaac Sim's four thread pools for every later run, so decide it before the
  baseline, not after.
- `/workspace/setup/add_author.sh`: keep the Claude directory already named in
  `authors/<name>.conf` when it is run again. Today a second run resets it to the default, which
  is how `claude-rah` lost the earlier login (problem 4).
- `/workspace/setup/bootstrap.sh`: link `/root/.nv` into `/opt/rtar/cache` like the other caches,
  if a measurement after the next restart shows that it matters (problem 8).
- The pod's README and `/workspace/CLAUDE.md`: this pod's figures next to the previous pod's
  (problem 9), and the rule about `_result.json`, which does not hold for a failed agent run
  (problem 11).
- The template of `.env` in `/workspace/setup/`, and each author's own `.env`: the comment lines
  describe an OpenAI endpoint for the agent. They should say that the agent reads
  `ANTHROPIC_API_KEY`.
- `with-keys`: it runs `.env` as a shell script, so a line that is not `NAME=value` (a space in
  the value, a pasted command) is executed, the run ends with exit code 127 before it starts, and
  a word of that line lands in the log. It should check the lines first and name only the line
  number.
- The shared environment: `anthropic==2.24.0` installed there, on the local disk, and saved with
  `rtar-env-save`, would take the 60 to 90 s of import time off every agent run ("The model").

## What the checking session changed

- `/workspace/shared/env-snapshots/`: the new snapshot and `CURRENT`, at rah's request.
- `/workspace/setup/logs/`: the log files `rtar-simcheck` writes by itself (four runs, two files
  each).
- `/opt/rtar`: only what the simulator writes by itself (compiled code, logs, its settings file).
- `/root/.nv` and `/var/tmp/OptixCache_root` were moved aside for one test and put back.
- The repository, at rah's request: this file; the places in `README.md`, `CLAUDE.md` and
  `START_HERE.md` that point to it and describe the model; the agent's Claude client and what
  belongs to it (the files listed in "The model", the agent's `README.md`, and three files in
  `tools/`: `fake_claude_api.py`, `test_claude_client.py`, `agent_offline_run.sh`). Committed to
  `main`, `rah` and `cho`; cho's checkout and the shared one of `main` were moved forward to it.
- Both authors' `envs/RoboDojo`: the Anthropic SDK (`anthropic` 2.24.0 with `docstring_parser`
  0.18.0 and `opentelemetry-api` 1.46.2). No installed package was replaced. Besides the update
  of the checkout, this is the only change in cho's directory.
- `/workspace/.cache/pip`, the download cache of `pip` that both authors share.
- rah's directory: `runs/pod-check-20261222-rtx4000ada/`, `runs/claude-client-20261222/`, four
  directories `runs/offline-*`, four transcripts under `agent_traces/`, and result directories
  under `RoboDojo/eval_result/` for `stack_bowls` and `general_pickup`.
- No setup script, and nothing in the shared environment `/opt/rtar` beyond the line above.

## Evidence

In `/workspace/authors/rah/runs/pod-check-20261222-rtx4000ada/` (on the pod, not in git):

| File | What it is |
|---|---|
| `simcheck.out` | the first `rtar-simcheck` on this pod |
| `doctor.out` | RoboDojo's doctor |
| `stack_bowls-demo.log`, `sim-status-samples.log` | the first demo episode, and `rtar-sim-status` every 10 s during and after it |
| `stack_bowls-warm.log`, `cpu-samples-warm.tsv`, `gpu-warm.csv` | the second episode, with CPU use, CPU-limit counters and GPU use; `analyze.py warm` summarises them |
| `simcheck-warm.out`, `simcheck-driver-caches-cold.out` | `rtar-simcheck` again, and once more with the driver's caches moved aside |
| `guard-cross-author-check.log`, `simcheck-for-guard-check.out` | the status check asked as cho and as rah while rah's `rtar-simcheck` ran, and that run's output |
| `caches.txt` | cache sizes before and after the first episode |
| `env-save.log` | the save of the shared environment |
| `kit-logs/` | the simulator's own logs of all runs |
| `run_episode.sh`, `run_timed.sh` | the scripts that produced the two episodes |
| `email-to-authors.txt` | the e-mail to both authors that goes with this file |

For the agent's client, also in rah's directory and not in git:

| Where | What it is |
|---|---|
| `runs/claude-client-20261222/` | the output of the offline tests, the timing of the SDK's import, and the log of the run without a key |
| `runs/offline-20261222T085828Z/`, `runs/offline-20261222T092222Z/` | the two offline agent episodes: `eval.log`, and `requests.jsonl` with what the stand-in saw of every request |
| `runs/offline-20261222T090923Z/`, `runs/offline-20261222T091919Z/` | the runs with the key rejected, before and after `run_to_exit` |
| `runs/offline-traces-20261222/`, and `traces/` inside each later `runs/offline-*` | the transcripts of the offline runs. They are kept out of `agent_traces/`, which holds runs with the real model only |

The results and videos of the demo episodes are in
`/workspace/authors/rah/RoboDojo/eval_result/RoboDojo/stack_bowls/demo_policy/arx_x5/0_ckpt_name=demo,action_type=joint/`,
runs `2026-12-22_05-53-32_5745` and `2026-12-22_06-03-13_7117`. The two older runs next to them
are from the previous pod.
