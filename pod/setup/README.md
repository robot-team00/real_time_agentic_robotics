# The shared pod: how it is set up and how to use it

This pod is shared by the two authors of the real-time agentic robotics project. Each author has
their own directory, git branch, Python environments, API keys and Claude Code login. Isaac Sim,
the RoboDojo assets and the setup scripts are shared.

Only `/workspace` (the network volume) survives a pod restart. Everything here is built around that.

## The commands you need

| Command | What it does |
|---|---|
| `bash /workspace/setup/bootstrap.sh` | Run once after every pod restart, or on a new pod attached to this volume. Restores the simulation environment (about 1.5 minutes). Then open a new terminal. |
| `claude-rah` / `claude-cho` | Start Claude Code as that author: own login, own directory, own branch. Extra arguments go to Claude (`claude-rah --continue`). Put `--tmux` first to keep it alive when your connection drops. |
| `shell-rah` / `shell-cho` | A terminal as that author, with their Python environment and API keys loaded. |
| `with-keys <command>` | Inside a Claude session: run one command with your API keys (Claude itself does not hold them). |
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
3. Put your API keys in `/workspace/authors/<you>/.env` (git-ignored).
4. GitHub access: each author has an SSH key, `/workspace/setup/ssh/<you>_ed25519.pub`. It must be
   added once on GitHub as a deploy key with write access (repository → Settings → Deploy keys).

## Where things are

```
/workspace                     network volume: persistent; fast for big files, slow for many small ones
├── setup/                     these scripts          (bin/ = the commands above, logs/, ssh/ = GitHub keys)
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
│       └── .env               your API keys
├── claude/                    Claude Code: share/ = program, config/ = rah, config-cho/ = cho
└── .cache/                    pip, uv and Hugging Face caches

/opt/rtar                      local disk: fast, WIPED on restart, restored from the snapshot
├── miniforge3/envs/RoboDojo   shared environment: Python 3.11, Isaac Sim 5.1, IsaacLab, cuRobo, PyTorch
├── third_party/               IsaacLab and cuRobo sources (linked into each RoboDojo/third_party)
└── cache/                     shader and kernel caches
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
  Without `rtar-env-save` the change is lost at the next restart.

## Running RoboDojo

Work inside `claude-<you>` or `shell-<you>`. There the environment names `RoboDojo` and `policy`
mean **your** two environments, so upstream's commands work as written.

```bash
cd "$ROBODOJO_ROOT"
bash scripts/robodojo.sh doctor --policy-dir XPolicyLab/policy/demo_policy --policy-env policy

# wiring check without the simulator (a few seconds)
(cd XPolicyLab/policy/demo_policy && EVAL_ENV_TYPE=debug bash eval.sh RoboDojo stack_bowls demo arx_x5 joint 0 0 0 policy RoboDojo)

# one simulated episode with the do-nothing demo policy
bash scripts/robodojo.sh eval --policy-dir XPolicyLab/policy/demo_policy --task stack_bowls --ckpt demo --policy-env policy --eval-num 1
```

The LLM agent harness is in `RoboDojo/XPolicyLab/policy/GPT_6_Astra_Direct_EEF/`. Its policy
environment is given as a directory, `"$ROBODOJO_ROOT/XPolicyLab"`, and it is run through
`with-keys` so it can read your API key:

```bash
cd "$ROBODOJO_ROOT/XPolicyLab"
with-keys bash policy/GPT_6_Astra_Direct_EEF/eval.sh \
    RoboDojo general_pickup no-checkpoint arx_x5 joint 0 0 0 "$ROBODOJO_ROOT/XPolicyLab" RoboDojo
```

This agent has no offline mode: it always needs the simulator.

Results are written to `RoboDojo/eval_result/` in your own directory.

The robot configuration files that upstream's install guide generates with
`utils/update_embodiment_config_path.py` (`Assets/Robots/*/curobo.yml`) already exist in the shared
assets, written with the shared path. Skip that step: running the script in your checkout would
rewrite the shared files with your own path.

## After a restart, or on a new pod

1. `bash /workspace/setup/bootstrap.sh`, then open a new terminal.
2. On a **new** pod also run `rtar-simcheck`: a different machine can have a different NVIDIA driver.
3. Start your Claude again. `claude-<you> --continue` resumes your last conversation.

What a restart loses: running processes and tmux sessions, system packages (bootstrap reinstalls the
ones in `apt-packages.txt`), and anything you wrote outside `/workspace`.

## Hardware limits to know

- **NVIDIA driver:** Isaac Sim 5.1 crashes at renderer start-up on host driver branch 59x. NVIDIA
  tested it on 580.65.06, and RoboDojo's maintainers say the same: use driver 570 or 580
  ([RoboDojo issue 23](https://github.com/robodojo-benchmark/RoboDojo/issues/23); a user there confirmed
  580.173.02 works). The driver belongs to the host and cannot be changed from inside a pod, so a pod on
  a 59x driver cannot run RoboDojo evaluations with Isaac Sim 5.1 (physics without cameras still works).
  `rtar-simcheck` tells you which case you are in.
- **Which RunPod hosts have which driver:** RunPod labels each host with the CUDA version its driver
  supports: 13.0 is driver 580, 13.2 is driver 595. `rtar-runpod-hosts` reads RunPod's public catalogue
  and shows which GPU types have free hosts on which driver branch (`--all`: every data centre,
  `--community`: Community Cloud).
  **On 2026-12-22 every ray-tracing GPU in RunPod's Secure Cloud, in every data centre, was on CUDA 13.2
  (driver 595).** Secure Cloud is the only place where the network volume (`/workspace`) can be mounted.
  The Community Cloud had hosts on drivers 570 and 580 that day; its stock changes by the minute
  (RTX 3090, L40S, RTX 4000 Ada and RTX A4500 were seen). A pod there keeps its files on that one host
  and cannot mount this volume.
  To deploy on a 580 host when one exists: **Additional filters → CUDA Versions → 13.0**, with the
  CUDA 13.0, Ubuntu 24.04 version of the PyTorch template. Prefer a card that is not Blackwell (RTX PRO
  4000/4500/6000, RTX 50). First command on a new pod:
  `nvidia-smi --query-gpu=driver_version --format=csv,noheader`.
- **What was tried on driver 595 (it cannot be fixed from inside a pod):** RTX PRO 4000 Blackwell
  (595.112.13) and RTX PRO 4500 Blackwell (595.112.07) both crash in `librtx.scenedb.plugin.so` while
  the renderer creates its GPU tables. Tried without success: about 25 renderer settings, hiding Vulkan
  sparse-memory support from Isaac Sim, and NVIDIA's last patch release of the same Kit line
  (Kit 107.3.7 with its matching renderer build), which crashes at the same place.
- **Isaac Sim 6 on driver 595:** Isaac Sim 6.3 starts and renders a camera image on this host (tested
  2026-12-21). RoboDojo itself supports only Isaac Sim 5.1, and its maintainers do not plan to move yet
  ([RoboDojo issue 24](https://github.com/robodojo-benchmark/RoboDojo/issues/24)). An unofficial pull
  request that the maintainers have not reviewed
  ([RoboDojo pull request 74](https://github.com/robodojo-benchmark/RoboDojo/pull/74)) ports RoboDojo to
  Isaac Sim 6.1 on driver 595. It replaces the cloth physics model (2 of the 54 tasks) and claims no
  score equivalence with 5.1. Its patch, ported to the RoboDojo version in this repository, and the
  build recipe are in `/workspace/shared/isaacsim61-trial/`.
  **One episode has been run with it on this pod** (2026-12-22, RTX PRO 4500 Blackwell, driver
  595.112.07): `stack_bowls` with the do-nothing `demo_policy` completed all 800 steps and wrote its
  result file and three 640x480 camera videos. It took 328 s on a first run: about 225 s of start-up
  with shader compilation, then about 8 steps per second. Result, videos and logs are in
  `/workspace/shared/isaacsim61-trial/results/`. No other task has been tried here, in particular none
  of the cloth and fluid tasks. **This setup has not been switched to it:** `/opt/rtar`, `rtar-simcheck`
  and the authors' environments are still Isaac Sim 5.1.
  To repeat the trial: `bash /workspace/shared/isaacsim61-trial/restore-trial-env.sh` unpacks the trial
  environment to `/opt/rtar-scratch/pr74` (26 GB; together with `/opt/rtar` this fills a 50 GB local
  disk, and the first run adds about 1.5 GB of shader caches inside it), then
  `/opt/rtar-scratch/pr74/run61.sh --tasks stack_bowls --gpu 0 --timeout 2400`.
- **GPUs to avoid:** A100/H100-class cards (no ray-tracing hardware, unsupported by Isaac Sim).
- **Memory:** Isaac Sim needs 32 GB RAM as a minimum. Both authors share one GPU and one pool of RAM,
  so two simulations at once need room for both. `nvidia-smi` shows who is using the GPU.

## Maintenance

| Task | Command |
|---|---|
| Add an author | `bash /workspace/setup/add_author.sh <name>` (safe to re-run; it repairs links and environments) |
| Remove an author | `bash /workspace/setup/remove_author.sh <name> [--delete-files]` |
| Rebuild the shared environment from scratch | `bash /workspace/setup/build_base_env.sh`, then `rtar-env-save` |
| Download the assets again | `bash /workspace/setup/download_assets.sh` |
| Update the vendored upstream code | in `/workspace/shared/repo-main`: `tools/vendor_upstream.sh`, then `git merge upstream` on main |

A copy of these scripts is kept in the project repository under `pod/setup/`, so the pod can be
rebuilt even if the network volume is lost.

## Rebuilding everything from nothing

If the network volume is ever lost, a new one can be rebuilt from the project repository
(about 15 minutes of work plus a 42 GB download):

```bash
git clone https://github.com/robot-team00/real_time_agentic_robotics.git /tmp/rtar
mkdir -p /workspace/setup && cp -a /tmp/rtar/pod/setup/. /workspace/setup/
bash /workspace/setup/build_base_env.sh        # Isaac Sim 5.1, IsaacLab, cuRobo into /opt/rtar
bash /workspace/setup/env_snapshot.sh save     # so that it survives the next restart
bash /workspace/setup/download_assets.sh       # RoboDojo assets from Hugging Face
bash /workspace/setup/add_author.sh rah        # creates new SSH keys: add them on GitHub again
bash /workspace/setup/add_author.sh cho
ln -sfn setup/README.md /workspace/README.md
```

API keys, Claude logins and anything not pushed to GitHub are not recoverable this way.
