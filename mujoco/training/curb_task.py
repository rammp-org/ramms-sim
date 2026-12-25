"""Crossing a curb with RAMMP Gen1, up or down, as an mjlab task.

The chair, its arm folded, stands before a curb or on one, square to it within a few degrees. The policy is to take it over
at the speed it is asked for and stop past it with its lifts where they were, its seat level all the way, and nothing but its
wheels touching the ground. The curb is low at first; a robot that crosses gets a higher one, up to 15 cm.

A step is 20 ms. The policy sets where the six lifts are to go, no faster than the robot's do, and how fast the chair drives
and turns. The lifts go to the model's own servos; each wheel is turned at its speed within its motor's torque, as RAMMS does.
"""
import math
import os
from dataclasses import dataclass

import mujoco
import torch
from mjlab.entity import EntityCfg
from mjlab.envs import ManagerBasedRlEnvCfg
from mjlab.envs.mdp import dr
from mjlab.envs.mdp.rewards import action_rate_l2
from mjlab.envs.mdp.terminations import nan_detection, time_out
from mjlab.managers.action_manager import ActionTerm, ActionTermCfg
from mjlab.managers.event_manager import EventTermCfg
from mjlab.managers.metrics_manager import MetricsTermCfg
from mjlab.managers.observation_manager import ObservationGroupCfg, ObservationTermCfg
from mjlab.managers.reward_manager import RewardTermCfg
from mjlab.managers.scene_entity_config import SceneEntityCfg
from mjlab.managers.termination_manager import TerminationTermCfg
from mjlab.rl import RslRlModelCfg, RslRlOnPolicyRunnerCfg, RslRlPpoAlgorithmCfg
from mjlab.scene import SceneCfg
from mjlab.sensor import ContactMatch, ContactSensorCfg
from mjlab.sim import MujocoCfg, SimulationCfg
from mjlab.terrains import TerrainEntityCfg
from mjlab.utils.noise import UniformNoiseCfg
from mjlab.viewer import ViewerConfig

import training_model

HERE = os.path.dirname(os.path.abspath(__file__))
GEN1 = os.path.join(HERE, "..", "rammp_gen1", "rammp_gen1_powered_front.xml")
LIFTS = ("elevator_l", "elevator_r", "translator_l", "translator_r", "front_arm", "rear_lift")
DRIVE, FRONT, REAR = ("drive_wheel_l", "drive_wheel_r"), ("front_omni_l", "front_omni_r"), ("rear_omni_l", "rear_omni_r")
LEAD = (math.radians(8), math.radians(8), 0.04, 0.04, math.radians(8), math.radians(8))   # how far a lift's target may be ahead of it
FAST, TURN = 0.5, 0.4                           # the most it drives (m/s) and turns (rad/s)
SPEED_UP = 1.0                                  # how fast its speed changes (m/s^2)
DRIVE_GAIN, FRONT_GAIN = 40.0, 6.0              # a wheel's torque for its speed's error (N m per rad/s)
SLAB = (2.5, 1.5, 0.15)                         # half the size of the curb's block (m)
TOP = 0.15                                      # the highest curb (m)
SCRAPE, LEAN = 50.0, math.radians(6)            # a crossing with its frame on the ground harder than this (N), or leaning more, has failed
PAST = 0.35                                     # where it is to stop: its rear wheels this far past the edge (m)


def chair():
    spec = mujoco.MjSpec.from_file(GEN1)
    training_model.training_model(spec, "stowed")
    return spec


def whole():
    """The robot as RAMMS has it: for check_policy."""
    return mujoco.MjSpec.from_file(GEN1)


def stand(m, d):
    """Whole, its arm is held folded: how, for each step."""
    arm = [m.actuator(a).id for a in range(m.nu) if m.actuator(a).name.startswith("robot/arm_joint_")]
    if not arm:
        return None
    stow = m.numeric("robot/arm_stow").data

    def hold(d):
        d.ctrl[arm] = stow
    return hold


def curb():
    spec = mujoco.MjSpec()
    spec.worldbody.add_body(name="curb").add_geom(name="curb", type=mujoco.mjtGeom.mjGEOM_BOX, size=SLAB, rgba=[0.6, 0.6, 0.62, 1])
    return spec


class Robot:
    """Where the robot's parts are in the simulation, and what each environment is up against."""

    def __init__(self, env):
        m, dev, n = env.sim.mj_model, env.device, env.num_envs
        at = lambda *names: torch.tensor(names, device=dev)  # noqa: E731
        q = lambda j: int(m.joint("robot/" + j).qposadr[0])  # noqa: E731
        v = lambda j: int(m.joint("robot/" + j).dofadr[0])  # noqa: E731
        self.lift_q = at(*[q(j) for j in LIFTS])
        self.lift_u = at(*[m.actuator("robot/" + a).id for a in LIFTS])
        self.drive_u, self.front_u = at(*[m.actuator("robot/" + a).id for a in ("drive_l", "drive_r")]), at(*[m.actuator("robot/" + a).id for a in FRONT])
        self.drive_v = at(*[v(j) for j in DRIVE])
        self.follow_q = at(q("rear_arm"), q("rear_spring"))
        self.chassis = m.body("robot/chassis").id
        self.wheels = at(*[m.body("robot/" + b).id for b in FRONT + DRIVE + REAR])
        num = lambda k: m.numeric("robot/" + k).data  # noqa: E731
        deg = math.radians
        rise, tilt, rear, slide = deg(num("elevator_speed_deg_s")[0]), deg(num("caster_arm_speed_deg_s")[0]), deg(num("rear_lift_speed_deg_s")[0]), num("translator_speed_cm_s")[0] / 100
        self.rate = torch.tensor([rise, rise, slide, slide, tilt, rear], device=dev, dtype=torch.float)
        self.r = {k: float(num(k + "_radius")[0]) for k in ("drive_wheel", "front_omni", "rear_omni")}
        self.radius = torch.tensor([self.r["front_omni"]] * 2 + [self.r["drive_wheel"]] * 2 + [self.r["rear_omni"]] * 2, device=dev)
        rng = torch.tensor(m.actuator_ctrlrange, device=dev, dtype=torch.float)
        self.lo, self.hi = rng[self.lift_u, 0], rng[self.lift_u, 1]
        self.drive_max, self.front_max = float(rng[self.drive_u[0], 1]), float(rng[self.front_u[0], 1])
        self.force = torch.tensor(m.actuator_forcerange, device=dev, dtype=torch.float)[self.lift_u, 1]
        d = mujoco.MjData(m)
        mujoco.mj_kinematics(m, d)
        self.track = abs(d.body("robot/drive_wheel_l").xpos[1])
        self.front_track = abs(d.body("robot/front_omni_l").xpos[1])
        self.ahead = torch.tensor([d.body("robot/" + b).xpos[0] - d.body("robot/chassis").xpos[0] for b in FRONT + DRIVE + REAR], device=dev, dtype=torch.float)
        self.height = float(d.body("robot/chassis").xpos[2])
        self.home = torch.tensor(m.key("init_state").qpos, device=dev, dtype=torch.float)
        zeros = lambda *k: torch.zeros(n, *k, device=dev)  # noqa: E731
        self.level = zeros()                    # the curb each is given, 0 to 1 of the highest
        self.step = zeros()                     # its height, down negative (m)
        self.edge = zeros()                     # where it is (x, m)
        self.asked = zeros() + 0.2              # the speed it is asked for (m/s)
        self.off = zeros(2)                     # what is wrong with the robot's idea of the edge and the height
        self.still = zeros()                    # for how long it has stood finished (s)
        self.vel = zeros(3)                     # the chassis's last velocity, for its acceleration
        self.jolt = zeros()
        self.worst, self.hit = zeros(), zeros()  # the most it has leaned (rad), and scraped its frame (N)
        self.given = None                       # for check_policy: the one curb and speed to begin with


def robot(env):
    if not hasattr(env, "own"):
        env.own = Robot(env)
    return env.own


# --- what the policy does

@dataclass(kw_only=True)
class ChairActionCfg(ActionTermCfg):
    entity_name: str = "robot"

    def build(self, env):
        return ChairAction(self, env)


class ChairAction(ActionTerm):
    """-1 to 1 for each: where the six lifts are to be in their range (0 is where they start), which they go to at their own
    speed; the chair's speed, and its turning."""

    def __init__(self, cfg, env):
        super().__init__(cfg, env)
        self.of = robot(env)
        n, dev = self.num_envs, self.device
        self.raw = torch.zeros(n, 8, device=dev)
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
        a = actions.clamp(-1, 1)
        q = self._env.sim.data.qpos[:, o.lift_q]
        want = torch.where(a[:, :6] > 0, a[:, :6] * o.hi, -a[:, :6] * o.lo)
        new = (self.target + (want - self.target).clamp(-o.rate * dt, o.rate * dt)).clamp(q - self.lead, q + self.lead)
        self.slide = (new - self.target)[:, 2:4] / dt
        self.target = new
        self.v = self.v + (a[:, 6] * FAST - self.v).clamp(-SPEED_UP * dt, SPEED_UP * dt)
        self.w = self.w + (a[:, 7] * TURN - self.w).clamp(-2 * dt, 2 * dt)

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


# --- an episode's beginning

def begin(env, env_ids):
    """The curb it is given next: higher after a crossing, lower after a failure, and after the highest that one again or any.
    Up or down, 5 to 50 cm ahead of its front wheels."""
    o, n, dev = robot(env), len(env_ids), env.device
    u = torch.rand(n, 8, device=dev)
    if env.common_step_counter > 0:
        won = crossed(env)[env_ids]
        level = o.level[env_ids] + torch.where(won, 0.07, -0.035)
        o.level[env_ids] = torch.where((level > 1) & (u[:, 7] < 0.5), u[:, 0], level.clamp(0, 1))
    h = 0.01 + (TOP - 0.01) * o.level[env_ids]
    up = u[:, 1] < 0.5
    if o.given:
        h, up = torch.full_like(h, abs(o.given)), torch.full_like(up, o.given > 0)
    edge = o.ahead[0] + o.r["front_omni"] + 0.05 + 0.45 * u[:, 2]
    o.step[env_ids], o.edge[env_ids] = torch.where(up, h, -h), edge
    o.asked[env_ids] = 0.15 + 0.15 * u[:, 3]
    o.off[env_ids] = (u[:, 4:6] * 2 - 1) * torch.tensor([0.015, 0.005], device=dev)
    for x in (o.still, o.vel, o.jolt, o.worst, o.hit):
        x[env_ids] = 0
    pose = torch.zeros(n, 7, device=dev)
    pose[:, 0], pose[:, 2], pose[:, 3] = edge + torch.where(up, SLAB[0], -SLAB[0]), h - SLAB[2], 1
    env.scene["curb"].write_mocap_pose_to_sim(pose, env_ids=env_ids)
    q = o.home.repeat(n, 1)
    turn = (u[:, 6] * 2 - 1) * math.radians(4)
    q[:, 0], q[:, 1], q[:, 2] = 0, 0, o.height + torch.where(up, 0.0, h) + 0.002
    q[:, 3], q[:, 4:6], q[:, 6] = torch.cos(turn / 2), 0, torch.sin(turn / 2)
    env.sim.data.qpos[env_ids] = q
    env.sim.data.qvel[env_ids] = 0


def keep(env):
    """What train.py saves with the policy: how high a curb each robot has come to."""
    return robot(env).level.cpu()


def go_on(env, level):
    """And gives back, from their second curb on. Without it, or for another number of robots, they go on with curbs of all
    heights."""
    o = robot(env)
    o.level[:] = level.to(env.device) if level is not None and len(level) == env.num_envs else torch.rand_like(o.level)


# --- where things are

class State:
    """What the terms below share, worked out once a step."""

    def __init__(self, env):
        o, d = robot(env), env.sim.data
        R = d.xmat[:, o.chassis].reshape(-1, 3, 3)
        self.down = -R[:, 2]                                                        # which way is down, in the chassis's frame
        self.v = (R.transpose(1, 2) @ d.qvel[:, :3, None]).squeeze(-1)
        self.w = d.qvel[:, 3:6]
        self.pitch, self.roll = torch.asin((-R[:, 2, 0]).clamp(-1, 1)), torch.atan2(R[:, 2, 1], R[:, 2, 2])
        self.heading = torch.atan2(R[:, 1, 0], R[:, 0, 0])
        at = d.xpos[:, o.wheels]
        self.past, self.over = self.wheels(o, at, o.edge, o.step)
        self.lift = d.qpos[:, o.lift_q]
        self.left = PAST - self.past[:, 4:].min(-1).values                          # how far it has to go
        self.want = torch.minimum(o.asked, (2.0 * self.left).clamp_min(-0.1))       # past where it is to stop, it is to come back
        self.landed = (self.past[:, 4:] > 0.05).all(-1) & (self.over.abs() < 0.01).all(-1)


    @staticmethod
    def wheels(o, at, edge, step):
        """Each wheel past an edge there, and over the ground under it (m): front, drive, rear."""
        past = at[:, :, 0] - edge[:, None]
        ground = torch.where(step[:, None] > 0, (past > 0) * step[:, None], (past <= 0) * -step[:, None])
        return past, at[:, :, 2] - o.radius - ground


def state(env):
    now = env.common_step_counter
    if getattr(env, "_state_of", None) != now:
        env._state, env._state_of = State(env), now
    return env._state


# --- what the policy sees

def see_motion(env):
    s = State(env)
    return torch.cat([s.down[:, :2] * 10, s.w * 2, s.v[:, :2] * 4], -1)


def see_lifts(env):
    o, d, a = robot(env), env.sim.data, env.action_manager.get_term("chair")
    q = d.qpos[:, o.lift_q]
    return torch.cat([q / o.hi, (a.target - q) / a.lead, d.actuator_force[:, o.lift_u] / o.force, d.qpos[:, o.follow_q] * torch.tensor([1.5, 200.0], device=env.device)], -1)


def see_wheels(env):
    o, d, a = robot(env), env.sim.data, env.action_manager.get_term("chair")
    return torch.cat([(d.qvel[:, o.drive_v] * o.r["drive_wheel"]) * 4, d.actuator_velocity[:, o.front_u] * o.r["front_omni"] * 4, a.v[:, None] * 4, a.w[:, None] * 2], -1)


def see_curb(env, exact=False):
    """Each wheel past the edge and over the ground under it, and how far it has to go, all from where the robot takes the
    edge and the step to be; the step, its heading to the edge, and the speed it is asked for."""
    o, s = robot(env), State(env)
    off = torch.zeros_like(o.off) if exact else o.off
    step = o.step + off[:, 1]
    past, over = s.wheels(o, env.sim.data.xpos[:, o.wheels], o.edge + off[:, 0], step)
    left = PAST - past[:, 4:].min(-1).values
    return torch.cat([past.clamp(-0.6, 0.6) * 3, over.clamp(-0.05, 0.2) * 20, step[:, None] * 10, torch.sin(s.heading)[:, None] * 5,
                      o.asked[:, None] * 5, left.clamp(-0.5, 0.5)[:, None] * 3], -1)


def see_action(env):
    return env.action_manager.action


def see_more(env):
    f = lambda k: env.scene[k].data.force.norm(dim=-1) / 500  # noqa: E731
    return torch.cat([f("wheels"), f("frame").sum(-1, keepdim=True), robot(env).jolt[:, None] / 3], -1)


# --- what counts

def going(env):
    """At the speed it is to have: some of it for any headway, the rest for the very speed."""
    s = state(env)
    v = s.v[:, 0]
    return 0.5 * (v / s.want.clamp_min(0.05)).clamp(-1, 1) * (s.want > 0.03) + torch.exp(-((v - s.want) / 0.08) ** 2)


def leaning(env):
    s = state(env)
    return ((s.pitch / math.radians(2)) ** 2 + (s.roll / math.radians(2)) ** 2).clamp(max=9)


def shaking(env):
    """The seat's acceleration, squared (m/s^2)."""
    o, d = robot(env), env.sim.data
    v = d.qvel[:, :3].clone()
    a = ((v - o.vel) / env.step_dt).norm(dim=-1) * (env.episode_length_buf > 3)
    o.vel = v
    o.jolt = torch.nan_to_num(o.jolt + 0.3 * (a - o.jolt))
    return (o.jolt ** 2).clamp(max=20)


def scrape(env):
    """The hardest its frame has touched anything since the last step (N)."""
    return torch.nan_to_num(env.scene["frame"].data.force_history.norm(dim=-1).sum(1).amax(-1))


def scraping(env):
    return (scrape(env) / 100).clamp(0, 1)


def straying(env):
    s = state(env)
    return (s.heading / math.radians(5)) ** 2


def away(env):
    """The lifts away from where they started: a little all the while, more once it is over."""
    o, s = robot(env), state(env)
    return (s.lift / o.hi).abs().mean(-1) * torch.where((s.past[:, 4:] > 0.05).all(-1), 3.0, 0.1)


def finished(env):
    """Over the curb, all six wheels down, stopped, level and with its lifts back."""
    o, s = robot(env), state(env)
    lift, v = (s.lift / o.hi).abs().amax(-1), s.v[:, 0].abs()
    ok = s.landed & (s.left.abs() < 0.10) & (v < 0.06) & (lift < 0.2) & (s.pitch.abs() < math.radians(3))
    o.still = torch.where(ok, o.still + env.step_dt, 0.0)
    near = (s.past[:, 4:] > 0.05).all(-1) * torch.exp(-(s.left / 0.15) ** 2)
    return near * (0.3 * torch.exp(-(v / 0.06) ** 2) + 0.2 * (1 - lift).clamp_min(0) + 0.2 * torch.exp(-(lift / 0.2) ** 2) + 0.3 * torch.exp(-(s.over.abs().amax(-1) / 0.02) ** 2)) + ok


def done(env):
    """It has stood there for a second: on to the next curb."""
    return robot(env).still > 1.0


def over(env):
    return (state(env).past[:, 4:] > 0.05).all(-1).float()


def failed(env):
    """Its frame on the curb, leaning too far, or off its way: no use going on."""
    o, s = robot(env), state(env)
    o.hit, o.worst = torch.maximum(o.hit, scrape(env)), torch.maximum(o.worst, torch.maximum(s.pitch.abs(), s.roll.abs()))
    return (o.hit > SCRAPE) | (o.worst > LEAN) | (s.heading.abs() > math.radians(25)) | (s.past[:, 0] < -1.2)


def lost(env):
    return env.termination_manager.terminated.float()


def crossed(env):
    """Over and finished, and on the way there it neither touched the curb with its frame nor leaned far."""
    o = robot(env)
    return (o.still > 0.5) & (o.hit < SCRAPE) & (o.worst < LEAN)


def success(env):
    return crossed(env).float()


def curb_height(env):
    return robot(env).step.abs()


def crossed_high(env):
    """Of the robots at 12 cm and more, whether they made it (the others count for nothing: see share_high)."""
    o = robot(env)
    return (crossed(env) & (o.step.abs() > 0.12)).float()


def share_high(env):
    return (robot(env).step.abs() > 0.12).float()


# --- the task

def again(env, k, n):
    """check_policy's next go: a curb of 5 to 15 cm, up and down by turns."""
    robot(env).given = (0.05 + 0.10 * (k // 2) / max(1, (n - 1) // 2)) * (1 if k % 2 == 0 else -1)


def outcome(env):
    o = robot(env)
    return {"success": bool(crossed(env)[0]), "finished": bool(o.still[0] > 0.5), "curb, cm": float(o.step[0]) * 100, "asked, m/s": float(o.asked[0]), "took, s": float(env.episode_length_buf[0]) * env.step_dt,
            "leaned, deg": math.degrees(float(o.worst[0])), "scraped, N": float(o.hit[0])}


def env_cfg(play=False, full=False):
    """play: for check_policy, with the load and the grip as they are. full: the full robot."""
    noise = lambda x: UniformNoiseCfg(n_min=-x, n_max=x)  # noqa: E731
    T, R, M = ObservationTermCfg, RewardTermCfg, MetricsTermCfg
    varied = {} if play else {
        "grip": EventTermCfg(func=dr.geom_friction, mode="startup", params={"asset_cfg": SceneEntityCfg("robot", geom_names=("drive_wheel_.*", "front_omni_[lr]")), "operation": "scale", "axes": [0], "ranges": (0.7, 1.1), "shared_random": True}),
        "load": EventTermCfg(func=dr.pseudo_inertia, mode="startup", params={"asset_cfg": SceneEntityCfg("robot", body_names=("seat", "rider")), "alpha_range": (-0.1, 0.1)})}
    body = "(chassis|translator_[lr]|elevator_[lr]|front_arm|rear_arm)"
    return ManagerBasedRlEnvCfg(
        scene=SceneCfg(
            num_envs=1, env_spacing=0.0, terrain=TerrainEntityCfg(terrain_type="plane"),
            entities={"robot": EntityCfg(spec_fn=whole if full else chair, init_state=EntityCfg.InitialStateCfg(joint_pos=None)), "curb": EntityCfg(spec_fn=curb, init_state=EntityCfg.InitialStateCfg(pos=(5.0, 0, -0.1)))},
            sensors=(ContactSensorCfg(name="frame", primary=ContactMatch(mode="body", pattern=body, entity="robot"), fields=("found", "force"), reduce="netforce", history_length=10),
                     ContactSensorCfg(name="wheels", primary=ContactMatch(mode="body", pattern="(front_omni_[lr]|drive_wheel_[lr]|rear_omni_[lr])", entity="robot"), fields=("found", "force"), reduce="netforce"))),
        actions={"chair": ChairActionCfg()},
        observations={
            "actor": ObservationGroupCfg(terms={"motion": T(func=see_motion, noise=noise(0.05)), "lifts": T(func=see_lifts, noise=noise(0.02)), "wheels": T(func=see_wheels, noise=noise(0.05)),
                                                "curb": T(func=see_curb, noise=noise(0.03)), "action": T(func=see_action)}, enable_corruption=True, nan_policy="sanitize"),
            "critic": ObservationGroupCfg(terms={"motion": T(func=see_motion), "lifts": T(func=see_lifts), "wheels": T(func=see_wheels), "curb": T(func=see_curb, params={"exact": True}),
                                                 "action": T(func=see_action), "more": T(func=see_more)}, enable_corruption=False, nan_policy="sanitize")},
        events={**varied, "begin": EventTermCfg(func=begin, mode="reset")},
        rewards={
            "going": R(func=going, weight=2.0), "finished": R(func=finished, weight=2.0), "over": R(func=over, weight=1.0),
            "leaning": R(func=leaning, weight=-0.3), "shaking": R(func=shaking, weight=-0.1), "scraping": R(func=scraping, weight=-5.0), "straying": R(func=straying, weight=-0.1),
            "away": R(func=away, weight=-1.0), "jerk": R(func=action_rate_l2, weight=-0.01), "lost": R(func=lost, weight=-250.0)},
        terminations={"time": TerminationTermCfg(func=time_out, time_out=True), "done": TerminationTermCfg(func=done, time_out=True), "failed": TerminationTermCfg(func=failed), "nan": TerminationTermCfg(func=nan_detection)},
        metrics={"success": M(func=success, reduce="last"), "curb": M(func=curb_height, reduce="last"), "crossed_high": M(func=crossed_high, reduce="last"), "share_high": M(func=share_high, reduce="last")},
        viewer=ViewerConfig(lookat=(0.8, 0, 0.4), distance=3.5, elevation=-12.0, azimuth=110.0),
        sim=SimulationCfg(nconmax=40, njmax=160, mujoco=MujocoCfg(timestep=0.002, integrator="implicitfast", cone="elliptic", impratio=100, iterations=20, ls_iterations=30)),
        decimation=10, episode_length_s=20.0)


def rl_cfg():
    net = dict(hidden_dims=(256, 256, 128), activation="elu", obs_normalization=True)
    return RslRlOnPolicyRunnerCfg(
        actor=RslRlModelCfg(**net, distribution_cfg={"class_name": "GaussianDistribution", "init_std": 0.8, "std_type": "scalar"}),
        critic=RslRlModelCfg(**net),
        algorithm=RslRlPpoAlgorithmCfg(value_loss_coef=1.0, use_clipped_value_loss=True, clip_param=0.2, entropy_coef=0.003, num_learning_epochs=5, num_mini_batches=4,
                                       learning_rate=1e-3, schedule="adaptive", gamma=0.99, lam=0.95, desired_kl=0.01, max_grad_norm=1.0),
        experiment_name="curb", save_interval=100, num_steps_per_env=32, max_iterations=1500, logger="tensorboard", upload_model=False)
