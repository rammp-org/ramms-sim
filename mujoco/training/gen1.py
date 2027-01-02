"""RAMMP Gen1 for a training task: the robot itself, where its parts are, how a policy drives it, and what it feels.

A task imports what it needs from here (drive_task.py is the shortest one). Nothing here is about any one task.
"""
import math
import os
from dataclasses import dataclass

import mujoco
import torch
from mjlab.managers.action_manager import ActionTerm, ActionTermCfg
from mjlab.rl import RslRlModelCfg, RslRlOnPolicyRunnerCfg, RslRlPpoAlgorithmCfg
from mjlab.sim import MujocoCfg, SimulationCfg

import training_model

MODEL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "rammp_gen1", "rammp_gen1_powered_front.xml")
LIFTS = ("elevator_l", "elevator_r", "translator_l", "translator_r", "front_arm", "rear_lift")
DRIVE, FRONT, REAR = ("drive_wheel_l", "drive_wheel_r"), ("front_omni_l", "front_omni_r"), ("rear_omni_l", "rear_omni_r")
STEP = 10                                       # physics steps of 2 ms in one step of the policy: 20 ms


# --- the robot, as an mjlab entity's spec_fn takes it

def chair():
    """Its training model with the arm folded: for driving."""
    spec = mujoco.MjSpec.from_file(MODEL)
    training_model.training_model(spec, "stowed")
    for w in DRIVE:                             # their friction counts, not the ground's, so that a task can vary it
        for g in spec.body(w).geoms:
            g.priority = 1
    return spec


def whole():
    """The full robot, as RAMMS has it: for check_policy."""
    return mujoco.MjSpec.from_file(MODEL)


def hold_arm(m):
    """Keeps the full robot's arm folded: what check_policy is to do before each physics step, or None for a robot whose
    folded arm is one piece with its seat."""
    arm = [m.actuator(a).id for a in range(m.nu) if m.actuator(a).name.startswith("robot/arm_joint_")]
    stow = m.numeric("robot/arm_stow").data if arm else None

    def hold(d):
        d.ctrl[arm] = stow
    return hold if arm else None


class Chair:
    """Where the chair's parts are in the simulation, and what they can do."""

    def __init__(self, env):
        m, dev = env.sim.mj_model, env.device
        at = lambda *names: torch.tensor(names, device=dev)  # noqa: E731
        q = lambda j: int(m.joint("robot/" + j).qposadr[0])  # noqa: E731
        v = lambda j: int(m.joint("robot/" + j).dofadr[0])  # noqa: E731
        num = lambda k: float(m.numeric("robot/" + k).data[0])  # noqa: E731
        deg = math.radians
        self.lift_q, self.lift_u = at(*[q(j) for j in LIFTS]), at(*[m.actuator("robot/" + a).id for a in LIFTS])
        self.drive_u, self.front_u = at(*[m.actuator("robot/" + a).id for a in ("drive_l", "drive_r")]), at(*[m.actuator("robot/" + a).id for a in FRONT])
        self.drive_v = at(*[v(j) for j in DRIVE])
        self.follow_q = at(q("rear_arm"), q("rear_spring"))                         # the rear's own suspension
        self.chassis = m.body("robot/chassis").id
        self.wheels = at(*[m.body("robot/" + b).id for b in FRONT + DRIVE + REAR])
        rise, slide = deg(num("elevator_speed_deg_s")), num("translator_speed_cm_s") / 100
        self.rate = torch.tensor([rise, rise, slide, slide, deg(num("caster_arm_speed_deg_s")), deg(num("rear_lift_speed_deg_s"))], device=dev)   # the lifts' speeds
        self.r = {k: num(k + "_radius") for k in ("drive_wheel", "front_omni", "rear_omni")}
        self.radius = torch.tensor([self.r[k] for k in ("front_omni", "front_omni", "drive_wheel", "drive_wheel", "rear_omni", "rear_omni")], device=dev)
        rng = torch.tensor(m.actuator_ctrlrange, device=dev, dtype=torch.float)
        self.lo, self.hi = rng[self.lift_u, 0], rng[self.lift_u, 1]
        self.drive_max, self.front_max = float(rng[self.drive_u[0], 1]), float(rng[self.front_u[0], 1])
        self.force = torch.tensor(m.actuator_forcerange, device=dev, dtype=torch.float)[self.lift_u, 1]
        d = mujoco.MjData(m)
        mujoco.mj_kinematics(m, d)
        self.track, self.front_track = abs(d.body("robot/drive_wheel_l").xpos[1]), abs(d.body("robot/front_omni_l").xpos[1])
        self.ahead = torch.tensor([d.body("robot/" + b).xpos[0] - d.body("robot/chassis").xpos[0] for b in FRONT + DRIVE + REAR], device=dev, dtype=torch.float)
        self.height = float(d.body("robot/chassis").xpos[2])
        self.home = torch.tensor(m.key("init_state").qpos, device=dev, dtype=torch.float)

    def place(self, env, env_ids, up=0.0, turn=0.0):
        """Puts these robots at the origin, so much higher and turned so far, standing still."""
        q = self.home.repeat(len(env_ids), 1)
        turn = torch.as_tensor(turn, device=env.device).expand(len(env_ids))
        q[:, :2], q[:, 2] = 0, self.height + up + 0.002
        q[:, 3], q[:, 4:6], q[:, 6] = torch.cos(turn / 2), 0, torch.sin(turn / 2)
        env.sim.data.qpos[env_ids], env.sim.data.qvel[env_ids] = q, 0


def parts(env):
    if not hasattr(env, "gen1"):
        env.gen1 = Chair(env)
    return env.gen1


# --- how a policy drives it

LEAD = (math.radians(8), math.radians(8), 0.04, 0.04, math.radians(8), math.radians(8))   # how far a lift's target may be ahead of it
FAST, TURN = 0.5, 0.4                           # the most it drives (m/s) and turns (rad/s)
SPEED_UP, TURN_UP = 1.0, 2.0                    # how fast these change (m/s^2, rad/s^2)
DRIVE_GAIN, FRONT_GAIN = 40.0, 6.0              # a wheel's torque for its speed's error (N m per rad/s)


LATE = (0, 2)                                   # by how many steps of 20 ms what a policy sets comes late: each try's own


class Late:
    """What a policy sets, as it reaches the robot: late, by as much as lasts the whole try."""

    def __init__(self, late, env, size):
        self.least, self.most = late
        self.sent = torch.zeros(self.most + 1, env.num_envs, size, device=env.device)                                # the last few, newest first
        self.by = torch.full((env.num_envs,), self.least, device=env.device)
        self.each = torch.arange(env.num_envs, device=env.device)

    def __call__(self, actions):
        self.sent = torch.cat([actions[None], self.sent[:-1]])
        return self.sent[self.by, self.each]

    def reset(self, ids):
        self.sent[:, ids] = 0
        self.by[ids] = torch.randint_like(self.by[ids], self.least, self.most + 1)


@dataclass(kw_only=True)
class ChairActionCfg(ActionTermCfg):
    entity_name: str = "robot"
    late: tuple = LATE

    def build(self, env):
        return ChairAction(self, env)


class ChairAction(ActionTerm):
    """Eight numbers, -1 to 1: where the six lifts are to be in their range (0 is where they start), which they go to at their
    own speed; the chair's speed, and its turning. Each wheel is turned at its speed within its motor's torque."""

    def __init__(self, cfg, env):
        super().__init__(cfg, env)
        self.of = parts(env)
        n, dev = self.num_envs, self.device
        self.raw, self.late = torch.zeros(n, 8, device=dev), Late(cfg.late, env, 8)
        self.lead = torch.tensor(LEAD, device=dev)
        self.target, self.slide = torch.zeros(n, 6, device=dev), torch.zeros(n, 2, device=dev)
        self.v, self.w = torch.zeros(n, device=dev), torch.zeros(n, device=dev)

    @property
    def action_dim(self):
        return 8

    @property
    def raw_action(self):
        return self.raw

    def process_actions(self, actions):
        o, dt = self.of, self._env.step_dt
        self.raw[:] = actions
        a = self.late(actions).clamp(-1, 1)
        q = self._env.sim.data.qpos[:, o.lift_q]
        want = torch.where(a[:, :6] > 0, a[:, :6] * o.hi, -a[:, :6] * o.lo)
        new = (self.target + (want - self.target).clamp(-o.rate * dt, o.rate * dt)).clamp(q - self.lead, q + self.lead)
        self.slide = (new - self.target)[:, 2:4] / dt
        self.target = new
        self.v = self.v + (a[:, 6] * FAST - self.v).clamp(-SPEED_UP * dt, SPEED_UP * dt)
        self.w = self.w + (a[:, 7] * TURN - self.w).clamp(-TURN_UP * dt, TURN_UP * dt)

    def apply_actions(self):
        o, d = self.of, self._env.sim.data
        d.ctrl[:, o.lift_u] = self.target
        side = torch.stack([-self.w, self.w], -1)
        # The drive wheels go at the chair's speed and their carriages', so that it keeps its speed while they slide.
        want = (self.v[:, None] + side * o.track + self.slide) / o.r["drive_wheel"]
        d.ctrl[:, o.drive_u] = (DRIVE_GAIN * (want - d.qvel[:, o.drive_v])).clamp(-o.drive_max, o.drive_max)
        want = (self.v[:, None] + side * o.front_track) / o.r["front_omni"]
        d.ctrl[:, o.front_u] = (FRONT_GAIN * (want - d.actuator_velocity[:, o.front_u])).clamp(-o.front_max, o.front_max)

    def reset(self, env_ids=None):
        ids = slice(None) if env_ids is None else env_ids
        self.raw[ids] = self.slide[ids] = self.target[ids] = 0
        self.v[ids] = self.w[ids] = 0
        self.late.reset(ids)


# --- what it feels, and sees

# How late that comes, in steps of 20 ms: for an observation term, ObservationTermCfg(func=..., **FELT).
FELT = dict(delay_max_lag=1, delay_update_period=25)                                # its own sensors: at once, or a step late
LOOKED = dict(delay_min_lag=1, delay_max_lag=4, delay_update_period=25)             # what cameras are to tell it: 20 to 80 ms


class Motion:
    """The chair's own motion now."""

    def __init__(self, env):
        o, d = parts(env), env.sim.data
        R = d.xmat[:, o.chassis].reshape(-1, 3, 3)
        self.down = -R[:, 2]                                                        # which way is down, in the chassis's frame
        self.v = (R.transpose(1, 2) @ d.qvel[:, :3, None]).squeeze(-1)              # ahead, left, up (m/s)
        self.w = d.qvel[:, 3:6]
        self.pitch, self.roll = torch.asin((-R[:, 2, 0]).clamp(-1, 1)), torch.atan2(R[:, 2, 1], R[:, 2, 2])
        self.heading = torch.atan2(R[:, 1, 0], R[:, 0, 0])


def after_step(env, make):
    """make(env), once for all the rewards and terminations of a step. What the policy sees is worked out later, when the
    robots that are done have begun again: observations call make(env) themselves."""
    if getattr(env, "_after_step", (None,))[0] != env.common_step_counter:
        env._after_step = (env.common_step_counter, make(env))
    return env._after_step[1]


def see_motion(env):
    """Its tilt, how it turns, and its speed ahead and sideways."""
    s = Motion(env)
    return torch.cat([s.down[:, :2] * 10, s.w * 2, s.v[:, :2] * 4], -1)


def see_lifts(env):
    """Where its lifts are, how far from where they are sent, and what they carry; and the rear's suspension."""
    o, d, a = parts(env), env.sim.data, env.action_manager.get_term("chair")
    q = d.qpos[:, o.lift_q]
    return torch.cat([q / o.hi, (a.target - q) / a.lead, d.actuator_force[:, o.lift_u] / o.force, d.qpos[:, o.follow_q] * torch.tensor([1.5, 200.0], device=env.device)], -1)


def see_wheels(env):
    """Its powered wheels' speeds, and the speed and turning it is driven at."""
    o, d, a = parts(env), env.sim.data, env.action_manager.get_term("chair")
    return torch.cat([(d.qvel[:, o.drive_v] * o.r["drive_wheel"]) * 4, d.actuator_velocity[:, o.front_u] * o.r["front_omni"] * 4, a.v[:, None] * 4, a.w[:, None] * 2], -1)


def see_action(env):
    """What it did last."""
    return env.action_manager.action


# --- how it is simulated and trained

def physics(contacts, rows):
    """MuJoCo Warp's settings, with room for so many contacts and constraint rows a robot (bench.py says what a scene needs)."""
    return SimulationCfg(nconmax=contacts, njmax=rows, mujoco=MujocoCfg(timestep=0.002, integrator="implicitfast", cone="elliptic", impratio=100, iterations=20, ls_iterations=30))


def ppo(name, steps, iterations, gamma, spread=1.0):
    """PPO's settings. steps: how many a robot takes in an iteration; gamma: how much the next step's reward is worth of this
    one's; spread: how much it tries out at first."""
    net = dict(hidden_dims=(256, 256, 128), activation="elu", obs_normalization=True)
    return RslRlOnPolicyRunnerCfg(
        actor=RslRlModelCfg(**net, distribution_cfg={"class_name": "GaussianDistribution", "init_std": spread, "std_type": "scalar"}),
        critic=RslRlModelCfg(**net),
        algorithm=RslRlPpoAlgorithmCfg(value_loss_coef=1.0, use_clipped_value_loss=True, clip_param=0.2, entropy_coef=0.003, num_learning_epochs=5, num_mini_batches=4,
                                       learning_rate=1e-3, schedule="adaptive", gamma=gamma, lam=0.95, desired_kl=0.01, max_grad_norm=1.0),
        experiment_name=name, save_interval=100, num_steps_per_env=steps, max_iterations=iterations, logger="tensorboard", upload_model=False)
