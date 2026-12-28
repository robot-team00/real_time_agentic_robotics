"""Run the RGB-only Inspect EEF policy inside RoboDojo."""

from __future__ import annotations

import copy
from dataclasses import replace
from typing import Any

from XPolicyLab.policy.GPT_6_Astra_Direct_EEF.inspect import deploy as joint_deploy
from XPolicyLab.policy.GPT_6_Astra_Direct_EEF.inspect.policy import (
    InfrastructureFailure,
)

from .checked import CheckedKeyposePolicy, check_mode
from .docs import eef_docs_from_joint_docs
from .keyposes import KeyposeAgentPolicy, keypose_limit
from .locate import CAMERA, locate_first, with_locate_first
from .policy import EefAgentPolicy


def _planner(task_env: Any):
    manager = getattr(task_env, "robot_manager", None)
    if manager is None:
        raise InfrastructureFailure(
            "Inspect EEF requires RoboDojo robot_manager and its Cartesian planner"
        )

    def plan(*, arm: str, target_pose, start=None):
        robot = manager.get_robot_by_arm_name(f"{arm}_arm")
        planner = manager.planner.get(robot.robot_name)
        if planner is None:
            return {"status": "Unavailable"}
        env_idx = int(getattr(task_env, "env_idx", 0))
        current = (
            manager.get_joint(robot, env_idx_list=[env_idx])[env_idx]
            if start is None
            else start
        )
        return planner.plan_path(
            current,
            target_pose,
            real_robot_pose=copy.deepcopy(robot.entity_origin_pose),
        )

    return plan


def _head_camera(task_env: Any):
    def read():
        manager = getattr(task_env, "camera_manager", None)
        if manager is None:
            raise InfrastructureFailure(
                "L4_INSPECT_LOCATE_FIRST=1 requires RoboDojo's camera_manager"
            )
        env_idx = int(getattr(task_env, "env_idx", 0))
        index = list(manager.camera_names[env_idx]).index(CAMERA)
        return (
            manager.get_camera_intrinsics(index, env_idx),
            manager.get_camera_extrinsics(index, env_idx),
        )

    return read


def _policy_factory(*, action_spec, env, task_env):
    policy_class = KeyposeAgentPolicy if keypose_limit(env) else EefAgentPolicy
    if check_mode(env) != "0":
        # Without a sequence there is nothing to check in between; the policy says so.
        policy_class = CheckedKeyposePolicy
    extra = {}
    if locate_first(env):
        policy_class = with_locate_first(policy_class)
        extra["head_camera"] = _head_camera(task_env)
    return policy_class(
        action_spec=replace(
            action_spec, docs=eef_docs_from_joint_docs(action_spec.docs)
        ),
        env=env,
        planner=_planner(task_env),
        **extra,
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
