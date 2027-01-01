"""Run the RGB-only Inspect EEF policy inside RoboDojo."""

from __future__ import annotations

import copy
from dataclasses import replace
from typing import Any

from XPolicyLab.policy.GPT_6_Astra_Direct_EEF.inspect import deploy as joint_deploy
from XPolicyLab.policy.GPT_6_Astra_Direct_EEF.inspect.policy import (
    InfrastructureFailure,
)

from .docs import eef_docs_from_joint_docs
from .locate_first import locate_first, with_locate_first
from .policy import EefAgentPolicy


def _planner(task_env: Any):
    manager = getattr(task_env, "robot_manager", None)
    if manager is None:
        raise InfrastructureFailure(
            "Inspect EEF requires RoboDojo robot_manager and its Cartesian planner"
        )

    def plan(*, arm: str, target_pose):
        robot = manager.get_robot_by_arm_name(f"{arm}_arm")
        planner = manager.planner.get(robot.robot_name)
        if planner is None:
            return {"status": "Unavailable"}
        env_idx = int(getattr(task_env, "env_idx", 0))
        current = manager.get_joint(robot, env_idx_list=[env_idx])[env_idx]
        return planner.plan_path(
            current,
            target_pose,
            real_robot_pose=copy.deepcopy(robot.entity_origin_pose),
        )

    return plan


def _finger_opening(task_env: Any):
    """How far the fingers of one arm are from fully closed, in metres."""
    manager = getattr(task_env, "robot_manager", None)

    def opening(arm: str) -> float | None:
        try:
            robot = manager.get_robot_by_arm_name(f"{arm}_arm")
            env_idx = int(getattr(task_env, "env_idx", 0))
            fingers = manager.get_end_effector_real_val(robot, env_idx_list=[env_idx])[env_idx]
        except Exception:
            return None
        # Each finger joint reads 0 when the jaws meet: measured on 2026-12-22, a
        # close on nothing left both at 0.0, whatever the lower end of gripper_scale.
        return float(sum(max(0.0, float(value)) for value in fingers))

    return opening


def _cameras(task_env: Any):
    """Calibration of every camera: name -> (3x3 intrinsics, 4x4 camera-to-world)."""
    manager = getattr(task_env, "camera_manager", None)

    def cameras() -> dict[str, tuple[Any, Any]]:
        if manager is None:
            return {}
        env_idx = int(getattr(task_env, "env_idx", 0))
        return {
            name: (
                manager.get_camera_intrinsics(index, env_idx),
                manager.get_camera_extrinsics(index, env_idx),
            )
            for index, name in enumerate(manager.camera_names[env_idx])
        }

    return cameras


def _policy_factory(*, action_spec, env, task_env):
    policy_class = with_locate_first(EefAgentPolicy) if locate_first(env) else EefAgentPolicy
    return policy_class(
        action_spec=replace(
            action_spec, docs=eef_docs_from_joint_docs(action_spec.docs)
        ),
        env=env,
        planner=_planner(task_env),
        finger_opening=_finger_opening(task_env),
        cameras=_cameras(task_env),
    )


def eval_one_episode(TASK_ENV: Any, model_client: Any) -> None:
    joint_deploy.eval_one_episode(
        TASK_ENV,
        model_client,
        policy_factory=_policy_factory,
    )


def eval_one_episode_batch(TASK_ENV: Any, model_client: Any) -> None:
    num_envs = int(getattr(TASK_ENV, "num_envs", 1) or 1)
    if num_envs > 1:
        raise InfrastructureFailure(
            f"RoboDojo started {num_envs} environments; Inspect EEF supports one "
            "conversation per environment. Set eval_batch=false."
        )
    eval_one_episode(TASK_ENV, model_client)
