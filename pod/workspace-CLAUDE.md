# Shared pod notes (loaded by every Claude Code session started under /workspace)

Two authors share this RunPod pod and the `root` account. You are working for ONE of them:
`$RTAR_AUTHOR` names who, and `$RTAR_AUTHOR_DIR` (`/workspace/authors/<name>`) is their directory.
If `$RTAR_AUTHOR` is empty, this session was not started with `claude-<name>`; ask which author
you are working for before changing anything under `/workspace/authors/`.

The full description of the machine is in `/workspace/setup/README.md`. Read it before any work
that involves environments, restarts, the simulator, or the other author.

Rules that keep two people from breaking each other's work:

- Only change files under your own author directory. The other author's directory, `/opt/rtar`,
  `/workspace/shared` and `/workspace/setup` are shared or theirs: do not modify them unless your
  user asks for exactly that.
- `pip install` goes to the author's own `envs/RoboDojo` (it is first on `PATH`). Never install into
  `/opt/rtar/miniforge3/envs/RoboDojo` to "fix" a missing package.
- Only `/workspace` survives a pod restart. Do not leave results, checkpoints or notes in `/tmp`,
  `/root` or `/opt`.
- `/workspace` is slow for many small files (about 50 file creations per second). Do not create
  large Python environments, node_modules trees or datasets of small files there without saying so.
- API keys live in `$RTAR_AUTHOR_DIR/.env` and are not in your environment. Run a command that
  needs them as `with-keys <command>`. Never print, commit or copy the keys.
- One GPU and one pool of RAM are shared. Check `nvidia-smi` before starting a simulation, and do
  not kill processes you did not start.
- The simulator is Isaac Sim 6.1 through an unofficial RoboDojo port, not the Isaac Sim 5.1 that
  RoboDojo officially supports (`/workspace/setup/README.md`, section "Isaac Sim version"). Never
  install another version of Isaac Sim, IsaacLab, PyTorch, numpy or warp to "fix" an error. When you
  report benchmark numbers, say they come from this port: they are not comparable with RoboDojo's
  published results.
- If simulations fail right at start-up, run `rtar-simcheck` first: it separates a problem of the pod
  (GPU, NVIDIA driver, shared environment) from a problem in the code.
- A RoboDojo command that exits with code 0 has not necessarily run its episodes. Check the result
  file `_result.json` (a crashed episode has an `"error"` entry) before you report a result.
- After a restart the shared environment may still be restoring: `/opt/rtar/.ready` exists when it
  is usable (`bash /workspace/setup/bootstrap.sh` restores it and waits).
