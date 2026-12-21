"""rtar-simcheck, step 2: start Isaac Sim the way RoboDojo's eval client does (headless + cameras).

This brings up the RTX renderer, which every RoboDojo camera needs. On a host whose NVIDIA
driver is incompatible with Isaac Sim 5.1 the process dies here with a segmentation fault.
"""
import os
import time

t0 = time.time()
from isaaclab.app import AppLauncher

app = AppLauncher(headless=True, enable_cameras=True).app
print(f"[simcheck] Kit with the RTX renderer started in {time.time() - t0:.0f}s", flush=True)
for _ in range(60):
    app.update()
print("[simcheck] RENDER_OK", flush=True)
os._exit(0)  # skip Kit's slow shutdown; the verdict is already printed
