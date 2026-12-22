#!/usr/bin/env python3
"""Who is running a simulation on the shared pod, and may another one start?

Two authors share one GPU, one pool of RAM and about ten CPU cores. A second simulation slows the
first one down, which spoils its timing measurements, and on a small GPU it can exhaust the memory
of both. This file is the one place that answers "is somebody simulating right now?":

    rtar-sim-status              list the simulations that are running and whose they are
    rtar-sim-status --check      the same, and exit with code 75 if another author's is running
    admit(task=...)              called by RoboDojo's evaluation client before it starts Isaac Sim
                                 (RoboDojo/src/eval_client/shared_pod_guard.py in the project repository)

What happens when the other author is simulating is set by the variable RTAR_SIM_IF_BUSY:

    refuse   (default) do not start; print who is running what, and exit with code 75
    wait     start as soon as the other simulation has ended
    share    start anyway (use it only when both authors agreed)

A simulation is recognised in two ways, so that nothing has to be cleaned up after a crash:
  * a process that has Isaac Sim loaded (Omniverse Kit with PhysX or the RTX renderer), whoever
    started it and however: RoboDojo, rtar-simcheck or a script of your own;
  * a process that passed admit() and is still starting Isaac Sim. It holds a lock on a file in
    /tmp/rtar-sim-guard, which the kernel releases when the process ends in any way.
The author is the RTAR_AUTHOR variable of the process (set by claude-<author> and shell-<author>).
Policy servers are not simulations and are not counted.

Standard library only: this file is loaded into the simulator's interpreter.
"""

from __future__ import annotations

import fcntl
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path

LOCK_DIR = Path(os.environ.get("RTAR_SIM_LOCK_DIR", "/tmp/rtar-sim-guard"))
MODES = ("refuse", "wait", "share")
EXIT_BUSY = 75  # EX_TEMPFAIL. RoboDojo's eval_policy.sh retries only after 99, 134 and 139.
AUTHORS_ROOT = "/workspace/authors/"

_slot_fd: int | None = None  # this process's lock, kept open until the process ends


def _read(path: str, limit: int | None = None) -> bytes:
    try:
        with open(path, "rb") as handle:
            return handle.read() if limit is None else handle.read(limit)
    except OSError:
        return b""


def _boot_time() -> float:
    for line in _read("/proc/stat").splitlines():
        if line.startswith(b"btime "):
            return float(line.split()[1])
    return 0.0


def _start_time(pid: int) -> float | None:
    """When the process started, in seconds since the epoch."""
    stat = _read(f"/proc/{pid}/stat")
    try:
        fields = stat[stat.rindex(b")") + 2 :].split()  # the name may contain spaces and brackets
        return _boot_time() + int(fields[19]) / os.sysconf("SC_CLK_TCK")
    except (ValueError, IndexError):
        return None


def _is_simulator(pid: int) -> bool:
    """True for a process that has Omniverse Kit loaded together with PhysX or the RTX renderer.

    The telemetry helper that Isaac Sim leaves running for a while after it ends has Kit's core
    library loaded too, but neither of the other two, so it is not counted.
    """
    maps = _read(f"/proc/{pid}/maps")
    return b"libcarb.so" in maps and (b"physx" in maps or b"rtx" in maps)


def _author_of(pid: int) -> str:
    for item in _read(f"/proc/{pid}/environ").split(b"\0"):
        if item.startswith(b"RTAR_AUTHOR=") and len(item) > 12:
            return item[12:].decode("utf-8", "replace")
    try:
        cwd = os.readlink(f"/proc/{pid}/cwd")
    except OSError:
        cwd = ""
    if cwd.startswith(AUTHORS_ROOT):
        return cwd[len(AUTHORS_ROOT) :].split("/", 1)[0]
    return "unknown"


def _describe(pid: int, state: str, author: str | None = None) -> dict:
    args = [part.decode("utf-8", "replace") for part in _read(f"/proc/{pid}/cmdline").split(b"\0") if part]
    task = None
    for index, arg in enumerate(args):
        if arg in ("--task_name", "--task") and index + 1 < len(args):
            task = args[index + 1]
        elif arg.startswith(("--task_name=", "--task=")):
            task = arg.split("=", 1)[1]
    rss_kb = 0
    for line in _read(f"/proc/{pid}/status").splitlines():
        if line.startswith(b"VmRSS:"):
            rss_kb = int(line.split()[1])
    return {
        "pid": pid,
        "author": author or _author_of(pid),
        "state": state,
        "task": task,
        "since": _start_time(pid),
        "ram_gb": rss_kb / 1048576,
        "gpu_gb": None,
        "command": " ".join(args)[:160],
    }


def _lock_is_held(path: Path) -> bool:
    try:
        fd = os.open(path, os.O_RDWR)
    except OSError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return True
    else:
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    finally:
        os.close(fd)


def _gpu_memory_by_pid() -> dict[int, float]:
    """GPU memory per process in GB. Empty where the container cannot see it."""
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    used: dict[int, float] = {}
    for line in out.splitlines():
        try:
            pid, mib = (part.strip() for part in line.split(",")[:2])
            used[int(pid)] = max(used.get(int(pid), 0.0), float(mib) / 1024)
        except ValueError:
            continue
    return used


def running_simulations(exclude_pid: int | None = None, with_gpu: bool = False) -> list[dict]:
    """Every simulation on the pod right now, oldest first."""
    found: dict[int, dict] = {}
    for entry in os.listdir("/proc"):
        if not entry.isdigit():
            continue
        pid = int(entry)
        if pid != exclude_pid and _is_simulator(pid):
            found[pid] = _describe(pid, "running")
    if LOCK_DIR.is_dir():
        for lock in LOCK_DIR.glob("*.lock"):
            match = re.fullmatch(r"(.+)\.(\d+)\.lock", lock.name)
            if not match:
                continue
            author, pid = match.group(1), int(match.group(2))
            if pid == exclude_pid or pid in found:
                continue
            if _lock_is_held(lock):
                found[pid] = _describe(pid, "starting", author)
            elif not os.path.exists(f"/proc/{pid}"):
                try:
                    lock.unlink()  # left behind by a process that has ended
                except OSError:
                    pass
    if with_gpu and found:
        for pid, gb in _gpu_memory_by_pid().items():
            if pid in found:
                found[pid]["gpu_gb"] = gb
    return sorted(found.values(), key=lambda sim: sim["since"] or 0.0)


def _age(since: float | None) -> str:
    if not since:
        return "?"
    seconds = max(0, int(time.time() - since))
    if seconds < 90:
        return f"{seconds} s"
    if seconds < 5400:
        return f"{seconds // 60} min"
    return f"{seconds / 3600:.1f} h"


def describe_line(sim: dict) -> str:
    parts = [f"{sim['author']:<8}", f"pid {sim['pid']:<8}", f"{sim['task'] or 'not a RoboDojo task':<28}"]
    parts.append(f"{sim['state']} for {_age(sim['since'])}")
    if sim.get("gpu_gb") is not None:
        parts.append(f"GPU {sim['gpu_gb']:.1f} GB")
    parts.append(f"RAM {sim['ram_gb']:.1f} GB")
    return "   ".join(parts)


def _hold_slot(author: str, pid: int) -> int | None:
    """Lock this process's own file, so that others see it before Isaac Sim is loaded."""
    try:
        LOCK_DIR.mkdir(parents=True, exist_ok=True)
        os.chmod(LOCK_DIR, 0o1777)
    except OSError:
        pass
    path = LOCK_DIR / f"{author}.{pid}.lock"
    for _ in range(20):
        try:
            fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o666)
        except OSError:
            return None
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:  # the file may have been removed as stale between our open and our lock
            if os.fstat(fd).st_ino == os.stat(path).st_ino:
                return fd
        except OSError:
            pass
        os.close(fd)
    return None


def _release_slot() -> None:
    global _slot_fd
    if _slot_fd is not None:
        try:
            os.close(_slot_fd)
        except OSError:
            pass
        _slot_fd = None


def admit(task: str | None = None, author: str | None = None, mode: str | None = None) -> list[dict]:
    """Call once before starting Isaac Sim.

    Returns the other authors' simulations that are running (empty when the pod is free). Raises
    SystemExit(75) when one is running and the mode is "refuse". Any unexpected error inside the
    check lets the simulation start: a broken guard must not stop anybody's work.
    """
    global _slot_fd
    author = author or os.environ.get("RTAR_AUTHOR") or "unknown"
    mode = (mode or os.environ.get("RTAR_SIM_IF_BUSY") or "refuse").strip().lower()
    say = lambda text: print(f"[sim-guard] {text}", flush=True)  # noqa: E731
    if mode not in MODES:
        say(f"RTAR_SIM_IF_BUSY={mode!r} is not one of {', '.join(MODES)}: using refuse")
        mode = "refuse"
    me = os.getpid()
    what = f"task {task}" if task else "a simulation"
    try:
        # RoboDojo's client can replace itself (os.execv) to recover from a PhysX error. The new
        # program has the same process id and must not be turned away in the middle of a run.
        readmitted = os.environ.get("RTAR_SIM_ADMITTED") == str(me)
        _slot_fd = _hold_slot(author, me)
        if readmitted:
            say(f"{author}: {what} restarted itself, already admitted")
            return []
        announced = 0.0
        while True:
            sims = running_simulations(exclude_pid=me, with_gpu=True)
            others = [sim for sim in sims if sim["author"] != author]
            mine = [sim for sim in sims if sim["author"] == author]
            if not others:
                break
            names = " and ".join(sorted({sim["author"] for sim in others}))
            if mode == "share":
                say(f"{author}: starting {what} although {names} is simulating (RTAR_SIM_IF_BUSY=share).")
                say("Timing measured in either simulation is not valid while both run:")
                for sim in others:
                    say("  " + describe_line(sim))
                break
            if mode == "refuse":
                _release_slot()
                say(f"NOT STARTED ({author}, {what}): {names} is running a simulation on this pod.")
                for sim in others:
                    say("  " + describe_line(sim))
                say("One GPU and about ten CPU cores are shared: a second simulation slows the first one")
                say("down and spoils its timing. `rtar-sim-status` shows when the pod is free. Or run again with")
                say("  RTAR_SIM_IF_BUSY=wait    to start as soon as the other simulation has ended")
                say("  RTAR_SIM_IF_BUSY=share   to start now, if both authors agreed to share the pod")
                raise SystemExit(EXIT_BUSY)
            # wait: give the slot back meanwhile, so that two waiting authors cannot block each other
            _release_slot()
            if time.time() - announced >= 300:
                say(f"{author}: waiting to start {what}; {names} is simulating:")
                for sim in others:
                    say("  " + describe_line(sim))
                announced = time.time()
            time.sleep(random.uniform(10, 20))
            _slot_fd = _hold_slot(author, me)
        os.environ["RTAR_SIM_ADMITTED"] = str(me)
        if not others:
            note = f" ({len(mine)} other of your own is running)" if mine else ""
            say(f"{author}: no other author is simulating; starting {what}{note}")
        return others
    except SystemExit:
        raise
    except Exception as error:  # noqa: BLE001
        say(f"the check failed ({type(error).__name__}: {error}); starting without it")
        return []


def main(argv: list[str]) -> int:
    check = "--check" in argv
    if any(arg in ("-h", "--help") for arg in argv):
        print(__doc__.strip())
        return 0
    me = os.environ.get("RTAR_AUTHOR") or ""
    sims = running_simulations(with_gpu=True)
    stamp = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
    if not sims:
        print(f"No simulation is running on this pod ({stamp}).")
    else:
        print(f"Simulations running on this pod ({stamp}):")
        for sim in sims:
            print("  " + describe_line(sim))
    try:
        gpu = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        ).stdout.splitlines()[0]
        used, total = (float(part) / 1024 for part in gpu.split(","))
        print(f"GPU memory in use: {used:.1f} of {total:.1f} GB.")
    except (OSError, subprocess.SubprocessError, IndexError, ValueError):
        pass
    others = [sim for sim in sims if sim["author"] != me] if me else sims
    if me:
        if others:
            names = " and ".join(sorted({sim["author"] for sim in others}))
            print(f"You are {me}: wait for {names}, or agree with them before you start a simulation.")
        else:
            print(f"You are {me}: the pod is free for your simulation.")
    return EXIT_BUSY if check and others else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
