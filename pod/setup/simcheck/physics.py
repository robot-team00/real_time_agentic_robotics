"""rtar-simcheck, step 1: Omniverse Kit + GPU PhysX WITHOUT a renderer (IsaacLab's headless app).

Drops a 1 kg cube from 1 m and checks that it comes to rest on the ground plane.
"""
import os
import time

t0 = time.time()
from isaaclab.app import AppLauncher

experience = os.path.join(os.environ["RTAR_ISAACLAB"], "apps", "isaaclab.python.headless.kit")
app = AppLauncher(headless=True, enable_cameras=False, experience=experience).app
print(f"[simcheck] Kit (no renderer) started in {time.time() - t0:.0f}s", flush=True)

import isaaclab.sim as sim_utils  # noqa: E402  (must come after the app is launched)
from isaaclab.assets import RigidObject, RigidObjectCfg  # noqa: E402
from isaaclab.sim import SimulationCfg, SimulationContext  # noqa: E402

sim = SimulationContext(SimulationCfg(dt=0.01, device="cuda:0"))
ground = sim_utils.GroundPlaneCfg()
ground.func("/World/ground", ground)
cube = RigidObject(
    RigidObjectCfg(
        prim_path="/World/cube",
        spawn=sim_utils.CuboidCfg(
            size=(0.2, 0.2, 0.2),
            rigid_props=sim_utils.RigidBodyPropertiesCfg(),
            mass_props=sim_utils.MassPropertiesCfg(mass=1.0),
            collision_props=sim_utils.CollisionPropertiesCfg(),
        ),
        init_state=RigidObjectCfg.InitialStateCfg(pos=(0.0, 0.0, 1.0)),
    )
)
sim.reset()
t1 = time.time()
for _ in range(300):
    sim.step(render=False)
    cube.update(0.01)
z = float(cube.data.root_pos_w[0, 2])
ok = abs(z - 0.1) < 0.03
print(f"[simcheck] device={sim.device}  cube height after 3 s: {z:.3f} m (expected 0.100)  {300 / (time.time() - t1):.0f} steps/s", flush=True)
print("[simcheck] PHYSICS_OK" if ok else "[simcheck] PHYSICS_BAD", flush=True)
os._exit(0 if ok else 1)  # Kit's own shutdown can hang without a renderer; the verdict is already printed
