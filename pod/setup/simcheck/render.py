"""rtar-simcheck, step 2: start Isaac Sim the way RoboDojo's eval client does (headless + cameras).

This brings up the RTX renderer, which every RoboDojo camera needs. On a host whose NVIDIA
driver does not fit the installed Isaac Sim the process dies here with a segmentation fault
(Isaac Sim 5.1 does on driver branch 59x).
"""
import importlib.metadata
import os
import time

t0 = time.time()
from isaaclab.app import AppLauncher

kwargs = {}
if int(importlib.metadata.version("isaacsim").split(".")[0]) >= 6:
    # Same choice as RoboDojo/src/eval_client/isaacsim6_launch.py: the default of RoboDojo's IsaacLab
    # fork, isaaclab.python.kit, cannot be loaded by Isaac Sim 6.1.
    kwargs["experience"] = os.path.join(os.environ["RTAR_ISAACLAB"], "apps", "isaaclab.python.headless.rendering.kit")
    kwargs["kit_args"] = "--/app/extensions/registryEnabled=false"
app = AppLauncher(headless=True, enable_cameras=True, **kwargs).app
print(f"[simcheck] Kit with the RTX renderer started in {time.time() - t0:.0f}s", flush=True)
for _ in range(60):
    app.update()
print("[simcheck] RENDER_OK", flush=True)
os._exit(0)  # skip Kit's slow shutdown; the verdict is already printed
