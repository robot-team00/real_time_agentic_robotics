# The shared pod: how it is set up and how to use it

This pod is shared by the two authors of the real-time agentic robotics project. Each author has
their own directory, git branch, Python environments, API keys and Claude Code login. Isaac Sim,
the RoboDojo assets and the setup scripts are shared.

Only `/workspace` (the network volume) survives a pod restart. Everything here is built around that.

## The commands you need

| Command | What it does |
|---|---|
| `bash /workspace/setup/bootstrap.sh` | Run once after every pod restart, or on a new pod attached to this volume. Restores the simulation environment (about 2 minutes). Then open a new terminal. |
| `claude-rah` / `claude-cho` | Start Claude Code as that author: own login, own directory, own branch. Extra arguments go to Claude (`claude-rah --continue`). Put `--tmux` first to keep it alive when your connection drops. |
| `shell-rah` / `shell-cho` | A terminal as that author, with their Python environment and API keys loaded. |
| `with-keys <command>` | Inside a Claude session: run one command with your API keys (Claude itself does not hold them). |
| `rtar-sim-status` | Show who is running a simulation right now. RoboDojo makes the same check before it starts Isaac Sim (see "Sharing the GPU"). |
| `rtar-simcheck` | Check that this pod can run the simulator. Run it once on every new pod. |
| `rtar-runpod-hosts` | Show which NVIDIA driver branch RunPod's hosts are on, per GPU type (public catalogue, needs no account or key). `--all` for every data centre. |
| `rtar-env-save` | Save the shared simulation environment after you changed it on purpose. |
| `rtar-help` | Print this file. |

If a command is "not found" (first terminal after a restart), use the full path once:
`/workspace/setup/bin/claude-rah`. It repairs the links and starts the restore by itself.

## First time, for each author

1. Start your Claude: `claude-rah` or `claude-cho`. `cho` logs in once with `/login`;
   `rah` uses the login this pod already has.
2. Tell git who you are (both authors share the `root` account, so nothing is guessed):
   `git -C /workspace/authors/<you> config user.name "Your Name"` and the same for `user.email`.
   The repository is public; use your GitHub no-reply address if you do not want your e-mail in commits.
3. Put your model endpoint and API key in `/workspace/authors/<you>/.env` (git-ignored; the file
   explains what the stock agent needs).
4. GitHub access: each author has an SSH key, `/workspace/setup/ssh/<you>_ed25519.pub`. It must be
   added once on GitHub as a deploy key with write access (repository → Settings → Deploy keys).

## Where things are

```
/workspace                     network volume: persistent; fast for big files, slow for many small ones
├── setup/                     these scripts          (bin/ = the commands above, logs/, ssh/ = GitHub keys,
│                              isaacsim61/ = the Isaac Sim 6.1 port: patches, package pins, origin)
├── shared/
│   ├── env-snapshots/         the simulation environment as one compressed file (restored after a restart)
│   ├── Assets -> robodojo-hf/Assets    RoboDojo assets, 42 GB, read-only by convention
│   ├── upstream/              mirrors of upstream RoboDojo and XPolicyLab (used by tools/vendor_upstream.sh)
│   └── repo-main/             a clone on branch main, for maintaining main on the pod
├── authors/
│   ├── rah/                   clone of the project repository on branch rah
│   └── cho/                   clone of the project repository on branch cho
│       ├── RoboDojo/          YOUR copy of RoboDojo + XPolicyLab: edit freely, commit to your branch
│       ├── envs/RoboDojo      your simulator Python environment (an overlay on the shared one)
│       ├── envs/policy        your policy-server Python environment
│       ├── agent_traces/      the LLM agent's transcripts: every model call with its latency
│       └── .env               your API keys and agent settings
├── claude/                    Claude Code: share/ = program, config/ = rah, config-cho/ = cho
└── .cache/                    pip, uv and Hugging Face caches

/opt/rtar                      local disk: fast, WIPED on restart, restored from the snapshot
├── miniforge3/envs/RoboDojo   shared environment: Python 3.12, Isaac Sim 6.1, IsaacLab, cuRobo, PyTorch
│                              (Isaac Sim keeps its shader cache in here, so snapshots carry it)
├── third_party/               IsaacLab (with the Isaac Sim 6.1 patch) and cuRobo sources,
│                              linked into each RoboDojo/third_party
└── cache/                     kernel and other small caches
```

## Shared or personal?

- **Shared, change only on purpose:** `/opt/rtar` (Isaac Sim, IsaacLab, cuRobo), `/workspace/shared`,
  `/workspace/setup`. A change here affects both authors.
- **Personal:** everything under `/workspace/authors/<you>/`.
- `pip install <package>` in your shell or Claude session installs into **your** `envs/RoboDojo`.
  It does not touch the shared environment and it survives restarts.
- Packages for a policy server go into your other environment: `"$RTAR_POLICY_ENV/bin/pip" install <package>`.
- If the shared environment really must change: agree with the other author, install with
  `/opt/rtar/miniforge3/envs/RoboDojo/bin/python -m pip install ...`, test, then run `rtar-env-save`.
  Without `rtar-env-save` the change is lost at the next restart. Never change the versions of
  Isaac Sim, IsaacLab, PyTorch, numpy or warp there: they are pinned together (see "Isaac Sim version").
- When the agent packages are installed into your `envs/RoboDojo`, pip prints
  `isaacsim-kernel 6.1.0.0 requires idna==3.10, but you have idna 3.22`. That is expected: the OpenAI
  client needs a newer `idna` than Isaac Sim pins, and yours takes precedence. The episodes listed
  below ran in exactly that configuration.

## Running RoboDojo

Work inside `claude-<you>` or `shell-<you>`. There the environment names `RoboDojo` and `policy`
mean **your** two environments, so upstream's commands work as written.

```bash
cd "$ROBODOJO_ROOT"
bash scripts/robodojo.sh doctor --policy-dir XPolicyLab/policy/demo_policy --policy-env policy

# wiring check without the simulator (a few seconds)
(cd XPolicyLab/policy/demo_policy && EVAL_ENV_TYPE=debug bash eval.sh RoboDojo stack_bowls demo arx_x5 joint 0 0 0 policy RoboDojo)

# one simulated episode with the do-nothing demo policy (about 3 minutes)
bash scripts/robodojo.sh eval --policy-dir XPolicyLab/policy/demo_policy --task stack_bowls --ckpt demo --policy-env policy --eval-num 1 --action-type joint
```

What to expect from that episode: about a minute until the simulator takes its first step (several
minutes the first time a scene is rendered, while its shaders are compiled), then 800 steps at about
8 steps per second. It ends with `Success nums: 0, Fail nums: 1`, which is correct for a policy that
does nothing. The result file `_result.json` and three camera videos are written to
`eval_result/RoboDojo/stack_bowls/demo_policy/arx_x5/<settings>/<run>/`.

Two things that are easy to get wrong:

- **Exit code 0 does not mean the episode ran.** When policy or agent code raises an exception, the
  evaluation client catches it, counts the episode as failed and still exits with code 0. Such an
  episode has an `"error"` entry in `_result.json`, and the log has a line containing
  `unhandled exception`. Check for both before you trust a result.
  The port has a switch for its own test runner, `ROBODOJO_FAIL_FAST=1`, that makes the client
  re-raise such an exception. Do not use it with the commands above: the simulator then does not shut
  down (here it was still running three minutes after the exception) and has to be stopped by hand.
- **The demo policy needs `--action-type joint`.** `robodojo.sh eval` defaults to end-effector actions
  (`ee`), and the demo policy's own check then rejects the first action (`Missing action keys`),
  because the evaluation client is never told the action type. That is how the upstream code behaves;
  it has nothing to do with the simulator version.

The LLM agent harness is in `RoboDojo/XPolicyLab/policy/GPT_6_Astra_Direct_EEF/`. Its policy
environment is given as a directory, `"$ROBODOJO_ROOT/XPolicyLab"`, and it is run through
`with-keys` so it can read your settings and API key:

```bash
cd "$ROBODOJO_ROOT/XPolicyLab"
EVAL_NUM=1 with-keys bash policy/GPT_6_Astra_Direct_EEF/eval.sh \
    RoboDojo general_pickup no-checkpoint arx_x5 joint 0 0 0 "$ROBODOJO_ROOT/XPolicyLab" RoboDojo
```

- **`EVAL_NUM=1` limits the run to one episode.** Without it the task's own number of episodes is run:
  50 for `general_pickup`. One episode may make up to 100 model calls (`L4_INSPECT_MAX_LLM_CALLS`),
  each with camera images, so know what a run can cost before you start it.
- **The agent cannot reach a model with its own defaults.** Its built-in endpoint is an address
  inside its authors' company network. Your `.env` has to name an endpoint that speaks the OpenAI
  Responses API (`L4_INSPECT_BASE_URL`), the variable that holds the key (`L4_INSPECT_API_KEY_ENV`)
  and, if it is not `gpt-6-astra`, the model (`L4_INSPECT_MODEL`). Every assignment in `.env` reaches
  the command, not only keys.
- **Transcripts.** Each episode writes `l4_inspect_transcript.json`: every model call with its
  latency and token counts, and what the robot did in between. In an author environment they go to
  `/workspace/authors/<you>/agent_traces/<run>/layout-<n>/` (`L4_INSPECT_TRACE_DIR`). The harness's
  own default is a directory under `/tmp`, which both authors would share and a restart wipes.
- The harness can also save every camera frame as a JPEG next to the transcript, three files per
  simulation step. That is switched off here (`XPL_LIVE_FRAMES=0`): on the network volume it costs
  about 90 ms per step against about 125 ms for the step itself, and the episode's videos hold the
  same frames. Set `XPL_LIVE_FRAMES=1` together with a trace directory on the local disk if you
  want them.
- This agent has no offline mode: it always needs the simulator. On this pod it has been run up to
  the model call, with a call budget of zero (`L4_INSPECT_MAX_LLM_CALLS=0` and a placeholder key).
  It has not talked to a real model here, because that needs an API key.

Results are written to `RoboDojo/eval_result/` in your own directory.

The robot configuration files that upstream's install guide generates with
`utils/update_embodiment_config_path.py` (`Assets/Robots/*/curobo.yml`) already exist in the shared
assets, written with the shared path. Skip that step: running the script in your checkout would
rewrite the shared files with your own path.

## Sharing the GPU: one simulation at a time

A second simulation slows the first one down, which spoils its timing measurements, and on a small
GPU it can exhaust the memory of both. So the pod checks for you:

- `rtar-sim-status` lists the simulations that are running, whose they are, since when, and how much
  GPU memory and RAM they use. `rtar-sim-status --check` exits with code 75 if another author's
  simulation is running.
- RoboDojo's evaluation client makes the same check before it starts Isaac Sim. While the other
  author is simulating it prints who is running what and stops with exit code 75. Nothing has been
  started at that point, so nothing has to be cleaned up.
- `RTAR_SIM_IF_BUSY=wait <command>` waits and starts as soon as the pod is free: the choice for
  long runs. `RTAR_SIM_IF_BUSY=share <command>` starts anyway: only when you both agreed, because
  timing measured while two simulations run is valid for neither.
- Your own second simulation is not stopped; the check prints a note that one is running.

What counts as a simulation: any process that has Isaac Sim loaded, whether RoboDojo, `rtar-simcheck`
or a script of your own started it, and whoever started it. The owner is read from the process's
`RTAR_AUTHOR` variable, which `claude-<you>` and `shell-<you>` set. Only RoboDojo's own commands stop
by themselves; a script of your own that creates an `AppLauncher` should run `rtar-sim-status --check`
first. Policy servers that load a model onto the GPU are not counted. The code is
`/workspace/setup/simguard.py`; RoboDojo calls it from `RoboDojo/src/eval_client/shared_pod_guard.py`.

## Isaac Sim version: 6.1, through an unofficial port

RoboDojo officially supports Isaac Sim 5.1 only. Since 2026-12-22 this pod runs it on
**Isaac Sim 6.1** (Python 3.12, PyTorch 2.11 with CUDA 13, numpy 2.3). Read this section before you
report any number.

**Why.** Isaac Sim 5.1's renderer crashes at start-up on NVIDIA driver branch 595 (see "Hardware
limits" below). Every ray-tracing GPU in RunPod's Secure Cloud was on that branch when we looked, and
Secure Cloud is the only place where this network volume can be mounted. RoboDojo's maintainers do
not plan to move to Isaac Sim 6 yet
([RoboDojo issue 24](https://github.com/robodojo-benchmark/RoboDojo/issues/24)).

**What the port is.**
[RoboDojo pull request 74](https://github.com/robodojo-benchmark/RoboDojo/pull/74), written by an
outside contributor. RoboDojo's maintainers have not reviewed or merged it. It keeps RoboDojo's
Isaac Lab 2.3 interfaces and consists of a patch for RoboDojo (13 files), a patch for RoboDojo's
IsaacLab fork (24 files) and 269 pinned Python package versions. All of it is in
`/workspace/setup/isaacsim61/`, with a note on where each part comes from. Its author reports a
complete sweep of all 54 tasks with the do-nothing policy on RTX 4090 GPUs (driver 595.99.02), and
says what is not claimed: "No deterministic replay, physics/score equivalence with Isaac Sim 5.1,
trained policy quality, real-robot deployment, or official leaderboard approval".

**What it means for the paper.**

- Success rates measured here are **not comparable with RoboDojo's published or leaderboard
  numbers**, which are for Isaac Sim 5.1. Say in the paper that the experiments ran on Isaac Sim 6.1
  with this port, and give the commit of this repository.
- The two cloth tasks, `fold_clothes` and `fold_clothes_random`, use a different cloth model
  (PhysX surface deformables), because Isaac Sim 6.1 removed the old one. The port's author calls it
  "not numerically equivalent" and asks that its parameters be disclosed with any result
  (`isaacsim61/pr74/README.md`, "Garment physics"). These tasks run one environment per process.
- The three liquid tasks, `pour_by_language`, `pour_liquid_into_cup` and
  `pour_liquid_into_cup_random`: Isaac Sim 6.1 removed the fluid drag and lift settings. The port
  leaves them out where they are zero and stops with an error where they are not.
- If RoboDojo merges the pull request or publishes its own Isaac Sim 6 support, switch to that
  (`isaacsim61/README.md` says how).

**What has been run on this pod** (2026-12-22, RTX PRO 4500 Blackwell, driver 595.112.07):

| Check | Result |
|---|---|
| `rtar-simcheck`: physics, then the renderer | both pass |
| RoboDojo's `doctor`, from an author directory | 19 pass, 0 fail |
| `stack_bowls` with the do-nothing demo policy, through `scripts/robodojo.sh eval` from an author directory | all 800 steps, result file, three 640x480 videos of 801 frames each, no simulator errors, 161 s. Log: `/workspace/setup/logs/verify-isaacsim61-rah-stack_bowls-joint.log` |
| RoboDojo's motion planner (cuRobo) for one ARX X5 arm, outside the simulator. The LLM agent calls it for every move. | plans a Cartesian move in about 40 ms |
| The stock LLM agent in the simulator on `general_pickup`, with a call budget of zero and a placeholder key, so that no model is called | 12 episodes in a row: the scene loads, the agent reads its first observation and stops at the call budget as intended; transcript, result file and videos are written each time, about 55 s per episode. Stopped by hand after 12 of the task's 50 episodes. Log: `/workspace/setup/logs/verify-isaacsim61-rah-agent-offline.log` |
| Restoring the saved environment as after a restart, then `rtar-simcheck` | restored in 104 s; both tests pass, and with the saved shader cache the renderer starts in about 10 s |

The very first episode on this pod was run earlier the same day with the pull request's own test
runner, in a separate trial environment: the same task took 328 s on a cold start (about 225 s until
the first step, while shaders were compiled). Its result, videos and logs are kept in
`/workspace/shared/isaacsim61-trial/results/`.

**Not run here:** the LLM agent with a real model, so neither a model's reply being read nor a
planned move being played out in the simulator; any task other than `stack_bowls` and
`general_pickup`, so none of the cloth and liquid tasks; end-effector control inside the simulator;
more than one environment in a process; two simulations at the same time.

**Our own additions to the port.** `RoboDojo/src/eval_client/isaacsim6_launch.py` makes the evaluation
client start Isaac Sim 6 with the application profile the port was validated with
(`isaaclab.python.headless.rendering.kit`), so `robodojo.sh` and every policy's `eval.sh` work as
written. RoboDojo's default profile, `isaaclab.python.kit`, cannot be loaded by Isaac Sim 6.1: the
process exits with code 55 after a line about `isaacsim.asset.browser`. A script of your own that
creates an `AppLauncher` must pass that profile as `experience`; `/workspace/setup/simcheck/render.py`
is a minimal example. Only headless runs were validated. The same file sizes Isaac Sim's thread pool
by the CPU share this container may use (about 10 cores) instead of the 48 cores it can see.

**Start-up time and the shader cache.** Isaac Sim 6.1 keeps its shader cache inside the shared
environment (`/opt/rtar/miniforge3/envs/RoboDojo/lib/python3.12/site-packages/isaacsim/kit/cache`),
so the saved snapshot carries it across restarts. The first run of a scene that is not in the cache
yet takes minutes longer. Running `rtar-env-save` after such runs keeps the new cache entries.

**Going back to Isaac Sim 5.1.** Needs a pod whose host runs NVIDIA driver 570 or 580
(`rtar-runpod-hosts` shows where they are). It has not been tried end to end, because no such pod
was available.

1. Shared environment: the Isaac Sim 5.1 snapshot is kept on the volume.
   `echo isaacsim51-env-20261221-135507.tar.zst > /workspace/shared/env-snapshots/CURRENT`, then
   `bash /workspace/setup/env_snapshot.sh restore --force`.
2. RoboDojo code, on each branch that should run on 5.1: `git revert` the two commits named
   "RoboDojo: choose the headless rendering experience on Isaac Sim 6" and
   "RoboDojo: Isaac Sim 6.1 port (unofficial, from upstream pull request 74)", in that order.
3. Personal environments: `bash /workspace/setup/add_author.sh <name>` for each author. It notices the
   other Python version and rebuilds both environments.
4. `rtar-simcheck`.

The git tag `setup-isaacsim-5.1` is the last state of `main` before the switch; its
`pod/setup/build_base_env.sh` builds the Isaac Sim 5.1 environment from scratch.

## After a restart, or on a new pod

1. `bash /workspace/setup/bootstrap.sh`, then open a new terminal.
2. On a **new** pod also run `rtar-simcheck`: a different machine can have a different NVIDIA driver.
3. Start your Claude again. `claude-<you> --continue` resumes your last conversation.

**Choosing another pod.** Everything is on the network volume, so a pod can be replaced by a cheaper
or a faster one at any time. It needs:

- RunPod Secure Cloud, in the data centre where the network volume is (a volume cannot be mounted
  anywhere else), with the same template as the pod it replaces. `rtar-runpod-hosts` lists the GPU
  types that have a free machine there, with price, RAM and driver branch.
- A GPU with ray-tracing hardware and 16 GB of memory or more. One simulation of `general_pickup`
  (one environment, three cameras, 12 episodes) used 8 GB of GPU memory and 16 GB of RAM at its
  peak (2026-12-22, RTX PRO 4500 Blackwell).
- **A container disk of 50 GB.** The shared environment is restored onto it and takes 29 GB.
  With RunPod's default size the restore fails.
- 32 GB of RAM or more: Isaac Sim's stated minimum, and both authors' sessions run next to it.

What changes on a different GPU model: the Isaac Sim environment has been run on NVIDIA driver
branch 595 only, so `rtar-simcheck` is the first thing to run. Isaac Sim compiles its shaders again,
so the first start of each scene takes minutes longer; `rtar-env-save` after the first successful
episode keeps them for the next restart. Simulation steps take longer on a slower GPU: do not compare
wall-clock times across pods.

What a restart loses: running processes and tmux sessions, system packages (bootstrap reinstalls the
ones in `apt-packages.txt`), and anything you wrote outside `/workspace`.

## Hardware limits to know

- **NVIDIA driver:** the Isaac Sim 6.1 environment was run here on driver 595.112.07, and by the
  port's author on 595.99.02. Older driver branches have not been tried with it. The driver belongs
  to the host and cannot be changed from inside a pod. `rtar-simcheck` shows what a pod can do.
- **Isaac Sim 5.1 and driver 595** (why this setup left RoboDojo's official version): Isaac Sim 5.1
  crashes at renderer start-up on host driver branch 59x. NVIDIA tested it on 580.65.06, and
  RoboDojo's maintainers say the same: use driver 570 or 580
  ([RoboDojo issue 23](https://github.com/robodojo-benchmark/RoboDojo/issues/23); a user there confirmed
  580.173.02 works). On this pod's RTX PRO 4500 Blackwell (595.112.07) and on an RTX PRO 4000 Blackwell
  (595.112.13) it crashes in `librtx.scenedb.plugin.so` while the renderer creates its GPU tables.
  Tried without success: about 25 renderer settings, hiding Vulkan sparse-memory support from
  Isaac Sim, and NVIDIA's last patch release of the same Kit line (Kit 107.3.7 with its matching
  renderer build), which crashes at the same place. Physics without cameras works.
- **Which RunPod hosts have which driver:** RunPod labels each host with the CUDA version its driver
  supports: 13.0 is driver 580, 13.2 is driver 595. `rtar-runpod-hosts` reads RunPod's public catalogue
  and shows which GPU types have free hosts on which driver branch (`--all`: every data centre,
  `--community`: Community Cloud).
  **On 2026-12-22 every ray-tracing GPU in RunPod's Secure Cloud, in every data centre, was on CUDA 13.2
  (driver 595).** Secure Cloud is the only place where the network volume (`/workspace`) can be mounted.
  The Community Cloud had hosts on drivers 570 and 580 that day; its stock changes by the minute
  (RTX 3090, L40S, RTX 4000 Ada and RTX A4500 were seen). A pod there keeps its files on that one host
  and cannot mount this volume.
  To deploy on a 580 host when one exists (only needed for Isaac Sim 5.1): **Additional filters → CUDA
  Versions → 13.0**, with the CUDA 13.0, Ubuntu 24.04 version of the PyTorch template. First command
  on a new pod: `nvidia-smi --query-gpu=driver_version --format=csv,noheader`.
- **GPUs to avoid:** A100/H100-class cards (no ray-tracing hardware, unsupported by Isaac Sim).
- **Memory:** Isaac Sim needs 32 GB RAM as a minimum. Both authors share one GPU and one pool of RAM,
  so two simulations at once need room for both. `nvidia-smi` shows who is using the GPU.
- **CPU:** the pod shows 48 cores but may use only about 10 of them, shared by both authors. Keep
  that in mind when you measure latency: a second simulation, or a library that starts one thread
  per visible core, slows the first one down.
- **Local disk:** 50 GB, of which the shared environment takes 28 GB. Simulator logs and caches are
  written there too and disappear at a restart.

## Maintenance

| Task | Command |
|---|---|
| Add an author | `bash /workspace/setup/add_author.sh <name>` (safe to re-run; it repairs links and environments) |
| Remove an author | `bash /workspace/setup/remove_author.sh <name> [--delete-files]` |
| Rebuild the shared environment from scratch | `bash /workspace/setup/build_base_env.sh` (about 8 minutes), then one episode to fill the shader cache, then `rtar-env-save` |
| Download the assets again | `bash /workspace/setup/download_assets.sh` |
| Update the vendored upstream code | in `/workspace/shared/repo-main`: `tools/vendor_upstream.sh`, then `git merge upstream` on main |

A copy of these scripts is kept in the project repository under `pod/setup/`, so the pod can be
rebuilt even if the network volume is lost. `tools/sync_pod_setup.sh` in the repository refreshes
that copy; run it and commit on `main` after changing anything here.

Installing and starting Isaac Sim means accepting NVIDIA's licence terms for it. These scripts do
that for you by setting `OMNI_KIT_ACCEPT_EULA=YES` (`build_base_env.sh`, `activate.sh`, `simcheck.sh`).

## Rebuilding everything from nothing

If the network volume is ever lost, a new one can be rebuilt from the project repository
(about 15 minutes of work plus a 42 GB download):

```bash
git clone https://github.com/robot-team00/real_time_agentic_robotics.git /tmp/rtar
mkdir -p /workspace/setup && cp -a /tmp/rtar/pod/setup/. /workspace/setup/
cp /tmp/rtar/pod/workspace-CLAUDE.md /workspace/CLAUDE.md   # the pod-wide notes every Claude session loads
bash /workspace/setup/build_base_env.sh        # Isaac Sim 6.1, IsaacLab, cuRobo into /opt/rtar
bash /workspace/setup/env_snapshot.sh save     # so that it survives the next restart
bash /workspace/setup/download_assets.sh       # RoboDojo assets from Hugging Face
bash /workspace/setup/add_author.sh rah        # creates new SSH keys: add them on GitHub again
bash /workspace/setup/add_author.sh cho
ln -sfn setup/README.md /workspace/README.md
```

API keys, Claude logins and anything not pushed to GitHub are not recoverable this way.
