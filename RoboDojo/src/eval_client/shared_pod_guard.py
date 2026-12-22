"""Do not start a simulation while the other author is running one.

Added by the real_time_agentic_robotics project. Two authors share one GPU pod, and a second
simulation slows the first one down, which spoils its timing measurements. The rule and the code
that applies it live outside this checkout, in the pod's shared setup (``/workspace/setup/simguard.py``,
copy in ``pod/setup/`` of the project repository), so that both authors run the same version whatever
their branches contain. What happens when the pod is busy is chosen with ``RTAR_SIM_IF_BUSY``
(``refuse``, the default; ``wait``; ``share``); ``rtar-sim-status`` shows who is simulating.

Outside an author environment of that pod this module does nothing.
"""

from __future__ import annotations

import importlib.util
import os

GUARD_PATH = "/workspace/setup/simguard.py"


def admit_simulation(task: str | None = None) -> None:
    """Call before ``AppLauncher``. Ends the process with exit code 75 when the pod is busy and the mode is ``refuse``."""
    path = os.environ.get("RTAR_SIM_GUARD_PATH", GUARD_PATH)
    if not os.environ.get("RTAR_AUTHOR") or not os.path.isfile(path):
        return
    try:
        spec = importlib.util.spec_from_file_location("rtar_simguard", path)
        guard = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(guard)
    except Exception as error:  # a guard that cannot be loaded must not stop anybody's work
        print(f"[sim-guard] could not load {path} ({type(error).__name__}: {error}); starting without the check")
        return
    guard.admit(task=task)
