"""Driving straight ahead at an asked speed with RAMMP Gen1, as an mjlab task: a small one, to begin a task of your own from.

README.md goes through its parts under "A task of your own".
"""
import math

import torch
from mjlab.entity import EntityCfg
from mjlab.envs import ManagerBasedRlEnvCfg
from mjlab.envs.mdp.rewards import action_rate_l2
from mjlab.envs.mdp.terminations import nan_detection, time_out
from mjlab.managers.event_manager import EventTermCfg
from mjlab.managers.metrics_manager import MetricsTermCfg
from mjlab.managers.observation_manager import ObservationGroupCfg, ObservationTermCfg
from mjlab.managers.reward_manager import RewardTermCfg
from mjlab.managers.termination_manager import TerminationTermCfg
from mjlab.scene import SceneCfg
from mjlab.terrains import TerrainEntityCfg

import gen1

stand = gen1.hold_arm                           # (for check_policy)


class Robot(gen1.Chair):
    """The chair, and what each one is up against."""

    def __init__(self, env):
        super().__init__(env)
        self.asked = torch.zeros(env.num_envs, device=env.device)                   # the speed it is asked for (m/s)
        self.held = torch.zeros_like(self.asked)                                    # for how long it has kept it (s)


def robot(env):
    if not hasattr(env, "own"):
        env.own = Robot(env)
    return env.own


def begin(env, env_ids):
    """Every try has a speed of its own, and begins turned up to 10 degrees off."""
    o, u = robot(env), torch.rand(len(env_ids), 2, device=env.device)
    o.asked[env_ids], o.held[env_ids] = 0.1 + 0.3 * u[:, 0], 0
    o.place(env, env_ids, turn=(u[:, 1] * 2 - 1) * math.radians(10))


def see_asked(env):
    return torch.stack([robot(env).asked * 4, gen1.Motion(env).heading * 5], -1)


def driving(env):
    """At the asked speed, straight ahead."""
    o, s = robot(env), gen1.after_step(env, gen1.Motion)
    return torch.exp(-((s.v[:, 0] - o.asked) / 0.1) ** 2) * torch.exp(-(s.heading / math.radians(5)) ** 2)


def lifting(env):
    """The lifts away from where they started."""
    o = robot(env)
    return (env.sim.data.qpos[:, o.lift_q] / o.hi).abs().mean(-1)


def strayed(env):
    """Turned too far off. The first of the terminations, so it keeps the try's record too."""
    o, s = robot(env), gen1.after_step(env, gen1.Motion)
    good = ((s.v[:, 0] - o.asked).abs() < 0.03) & (s.heading.abs() < math.radians(3))
    o.held = torch.where(good, o.held + env.step_dt, 0.0)
    return s.heading.abs() > math.radians(30)


def success(env):
    """At the asked speed, within 3 cm/s, and straight, within 3 degrees, for its last second."""
    return (robot(env).held > 1.0).float()


def outcome(env):
    return {"success": bool(success(env)[0]), "asked, m/s": float(robot(env).asked[0]), "went, m/s": float(gen1.Motion(env).v[0, 0])}


def env_cfg(play=False, full=False):
    seen = {"motion": ObservationTermCfg(func=gen1.see_motion), "lifts": ObservationTermCfg(func=gen1.see_lifts), "wheels": ObservationTermCfg(func=gen1.see_wheels),
            "asked": ObservationTermCfg(func=see_asked), "action": ObservationTermCfg(func=gen1.see_action)}
    return ManagerBasedRlEnvCfg(
        scene=SceneCfg(num_envs=1, env_spacing=0.0, terrain=TerrainEntityCfg(terrain_type="plane"),
                       entities={"robot": EntityCfg(spec_fn=gen1.whole if full else gen1.chair, init_state=EntityCfg.InitialStateCfg(joint_pos=None))}),
        actions={"chair": gen1.ChairActionCfg()},
        observations={"actor": ObservationGroupCfg(terms=dict(seen)), "critic": ObservationGroupCfg(terms=dict(seen))},
        events={"begin": EventTermCfg(func=begin, mode="reset")},
        rewards={"driving": RewardTermCfg(func=driving, weight=2.0), "lifting": RewardTermCfg(func=lifting, weight=-1.0), "jerk": RewardTermCfg(func=action_rate_l2, weight=-0.01)},
        terminations={"strayed": TerminationTermCfg(func=strayed), "time": TerminationTermCfg(func=time_out, time_out=True), "nan": TerminationTermCfg(func=nan_detection)},
        metrics={"success": MetricsTermCfg(func=success, reduce="last")},
        sim=gen1.physics(contacts=40, rows=160), decimation=gen1.STEP, episode_length_s=5.0)


def rl_cfg():
    return gen1.ppo("drive", steps=24, iterations=200, gamma=0.98)
