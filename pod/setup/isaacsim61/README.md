# Isaac Sim 6.1 port: where it comes from

RoboDojo officially supports Isaac Sim 5.1. This project runs it on Isaac Sim 6.1 instead, because
Isaac Sim 5.1 cannot render on the NVIDIA driver branch (595) of the hosts we can rent. The reasons
and the consequences for results are in `/workspace/README.md`, section "Isaac Sim version".

The port is not ours. It is
[RoboDojo pull request 74](https://github.com/robodojo-benchmark/RoboDojo/pull/74)
("experimental/isaacsim61", by GitHub user SSS-Sunshine), taken at commit `538f838b2b` on 2026-12-22.
At that time RoboDojo's maintainers had neither reviewed nor merged it.

| Path | What it is |
|---|---|
| `pr74/` | The pull request's `contrib/isaacsim61/` directory, unchanged. `pr74/README.md` is its author's description of what was changed and validated, and of what is not claimed. |
| `pr74/constraints.txt` | The exact Python package versions. `build_base_env.sh` installs with these pins. |
| `pr74/isaaclab61.patch` | Patch for RoboDojo's IsaacLab fork at `afca7b09`. `build_base_env.sh` applies it to `/opt/rtar/third_party/IsaacLab` as one local commit. |
| `pr74/robodojo61-portable.patch` | The pull request's patch for RoboDojo itself, written for upstream commit `09bd5f5e`. It does not apply to the RoboDojo version vendored in this repository. |
| `robodojo-main-isaacsim61.patch` | The same change ported to the vendored RoboDojo (`d419d611`). Four hunks were ported by hand: the garment guard in `env/environment/task_env.py`, the `PhysxSchema` import in `env/scene_manager/objects/rigid.py`, the fail-fast handling in `src/eval_client/main.py`, and one hunk in `utils/func_parser.py` that was dropped because upstream already contains it. |

The ported patch and the pull request's three new files (`isaac61_compat.py`, `surface_cloth61.py`,
`audit61.py`) are already applied in `RoboDojo/` on branch `main`: nothing here has to be run by
hand. `git diff upstream -- RoboDojo` shows them together with the project's own changes.

One file in that diff is ours and not part of the pull request:
`RoboDojo/src/eval_client/isaacsim6_launch.py`, called from `src/eval_client/main.py`. The pull
request was validated only through its own runner (`pr74/validate.py`), which passes the experience
file `isaaclab.python.headless.rendering.kit` and three Kit settings on the command line. RoboDojo's
normal entry points (`scripts/robodojo.sh`, the policies' `eval.sh`) pass neither, and the default
experience of RoboDojo's IsaacLab fork, `isaaclab.python.kit`, cannot be loaded by Isaac Sim 6.1.
Our file makes the validated choice the default when Isaac Sim 6 is installed.

Not used from the pull request: `pr74/install.sh`, `pr74/prepare.py`, `pr74/run.sh` and
`pr74/validate.py`. They expect the layout of an upstream checkout. `build_base_env.sh` does what
`install.sh` does, for this pod's layout.

If upstream merges the pull request or publishes its own Isaac Sim 6 support, prefer that: refresh
the vendored copy with `tools/vendor_upstream.sh` and resolve the merge in favour of upstream.
