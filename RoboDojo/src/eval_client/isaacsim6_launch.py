"""Launch defaults for Isaac Sim 6.

Added by the real_time_agentic_robotics project on top of the Isaac Sim 6.1 port (RoboDojo pull
request 74). On Isaac Sim 5 this module changes nothing.

RoboDojo's IsaacLab fork resolves an empty ``--experience`` to ``isaaclab.python.kit`` in every
case. Isaac Sim 6.1 cannot load that file: its dependency solver stops at the extension
``isaacsim.asset.browser``, which 6.1 does not ship. The port was validated with
``isaaclab.python.headless.rendering.kit`` and the Kit settings below, which its own test runner
passes on the command line. Making them the default here lets ``scripts/eval_policy.sh`` and
every policy's ``eval.sh`` work unchanged. Anything the caller passes explicitly is kept.
"""

from __future__ import annotations

from importlib import metadata
import math
import os
import sys
import traceback

HEADLESS_RENDERING_EXPERIENCE = "isaaclab.python.headless.rendering.kit"
MAX_KIT_THREADS = 16  # the value the port's validation runs used


def isaacsim_major() -> int | None:
    """Major version of the installed Isaac Sim, or None when it cannot be determined."""
    try:
        return int(metadata.version("isaacsim").split(".")[0])
    except Exception:
        return None


def usable_cpu_count() -> int:
    """CPUs this process may really use: the cgroup quota when there is one, else the visible cores."""
    visible = os.cpu_count() or 1
    try:
        with open("/sys/fs/cgroup/cpu.max", encoding="ascii") as f:
            quota, period = f.read().split()[:2]
        if quota != "max":
            return max(1, min(visible, math.floor(int(quota) / int(period))))
    except (OSError, ValueError):
        pass
    try:
        return max(1, len(os.sched_getaffinity(0)))
    except (AttributeError, OSError):
        return visible


def isaacsim6_kit_settings() -> dict[str, str]:
    """Kit settings the Isaac Sim 6.1 port runs with."""
    return {
        # Everything needed is installed: never fetch extensions from the online registry at start-up.
        "/app/extensions/registryEnabled": "false",
        "/renderer/multiGpu/enabled": "false",
        # Kit sizes its task pool by the visible cores, which in a container is the whole host.
        "/plugins/carb.tasking.plugin/threadCount": str(min(MAX_KIT_THREADS, usable_cpu_count())),
    }


def apply_isaacsim6_launch_defaults(args) -> bool:
    """Fill in the experience file and Kit settings on an ``AppLauncher`` argparse namespace.

    Must run before ``AppLauncher(args)``. Returns True when Isaac Sim 6 or newer is installed.
    """
    major = isaacsim_major()
    if major is None or major < 6:
        return False
    if not (getattr(args, "experience", "") or ""):
        if getattr(args, "headless", False) or os.environ.get("HEADLESS", "0").strip() == "1":
            # A bare file name is resolved by AppLauncher against IsaacLab's own apps directory.
            args.experience = HEADLESS_RENDERING_EXPERIENCE
        else:
            print(
                "[isaacsim6] no --experience given for a non-headless launch. The Isaac Sim 6.1 port was "
                f"validated headless only: pass --headless, or --experience {HEADLESS_RENDERING_EXPERIENCE}."
            )
    current = getattr(args, "kit_args", None) or ""
    missing = [f"--{key}={value}" for key, value in isaacsim6_kit_settings().items() if f"--{key}=" not in current]
    if missing:
        args.kit_args = (current + " " + " ".join(missing)).strip()
    print(
        f"[isaacsim6] experience={getattr(args, 'experience', '') or '(AppLauncher default)'}"
        f" added kit settings: {' '.join(missing) or '(none)'}"
    )
    return True


def run_to_exit(main) -> None:
    """Run the eval client's ``main`` and end the process if it fails.

    An exception that leaves ``main`` used to leave the simulator running. Isaac Sim then shuts
    down by itself at interpreter exit ("SimulationApp.close() was not called explicitly"), and on
    Isaac Sim 6.1 that shutdown did not finish: the process kept its GPU memory, and its place as
    the shared pod's one simulation, until someone stopped it. Seen on 2026-12-22 after an LLM
    agent's ``InfrastructureFailure`` (a rejected API key), which derives from ``BaseException`` so
    that no handler inside ``main`` swallows it.

    Here the traceback is printed and the process ends at once with exit code 1, without that
    shutdown. ``sys.exit`` and Ctrl-C are passed on as before.
    """
    try:
        main()
    except (SystemExit, KeyboardInterrupt):
        raise
    except BaseException:
        # The PhysX warning monitor may hold stdout and stderr in pipes that its
        # threads drain; os._exit would end them before the text is forwarded.
        try:
            from src.eval_client.recovery import _restore_monitored_stdio

            _restore_monitored_stdio()
        except Exception:
            pass
        traceback.print_exc()
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(1)
