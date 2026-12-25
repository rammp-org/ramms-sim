"""Crossing a curb with RAMMP Gen1, up or down, as an mjlab task.

The chair, its arm folded, stands before a curb or on one, square to it within a few degrees. The policy is to take it over
at the speed it is asked for and stop past it with its lifts where they were, its seat level all the way, and nothing but its
wheels touching the ground; and it is not to need its speed to stay up: its center of mass stays between the wheels it stands on,
so that it can stop anywhere; nor to drop its rider down it. The curb is low at first; a robot that crosses gets a higher one, up to 15 cm.

A step is 20 ms. The policy sets where the six lifts are to go, no faster than the robot's do, and how fast the chair drives
and turns. The lifts go to the model's own servos; each wheel is turned at its speed within its motor's torque.
"""
import math

import mujoco
import torch
from mjlab.entity import EntityCfg
from mjlab.envs import ManagerBasedRlEnvCfg
from mjlab.envs.mdp import dr
from mjlab.envs.mdp.rewards import action_rate_l2
from mjlab.envs.mdp.terminations import nan_detection, time_out
from mjlab.managers.event_manager import EventTermCfg
from mjlab.managers.metrics_manager import MetricsTermCfg
from mjlab.managers.observation_manager import ObservationGroupCfg, ObservationTermCfg
from mjlab.managers.reward_manager import RewardTermCfg
from mjlab.managers.scene_entity_config import SceneEntityCfg
from mjlab.managers.termination_manager import TerminationTermCfg
from mjlab.scene import SceneCfg
from mjlab.sensor import ContactMatch, ContactSensorCfg
from mjlab.terrains import TerrainEntityCfg
from mjlab.utils.noise import UniformNoiseCfg
from mjlab.viewer import ViewerConfig

import gen1
from gen1 import see_action, see_lifts, see_motion, see_wheels

SLAB = (2.5, 1.5, 0.15)                         # half the size of the curb's block (m)
TOP = 0.15                                      # the highest curb (m)
SCRAPE, LEAN = 50.0, math.radians(6)            # a crossing with its frame on the ground harder than this (N), or leaning more, has failed
JOLT = 5.0                                      # so has one that jolts its rider harder than this (m/s^2),
TIPPY = 0.2                                     # or that leans on its speed for longer than this, all told (s)
STEADY = 0.03                                   # how far inside its wheels the center of mass is to be (m)
LEVEL = math.radians(3)                         # and finished, it is to be this level
PAST = 0.35                                     # where it is to stop: its rear wheels this far past the edge (m)

stand = gen1.hold_arm                           # (for check_policy)


def curb():
    spec = mujoco.MjSpec()
    spec.worldbody.add_body(name="curb").add_geom(name="curb", type=mujoco.mjtGeom.mjGEOM_BOX, size=SLAB, rgba=[0.6, 0.6, 0.62, 1])
    return spec


class Robot(gen1.Chair):
    """The chair, and what each one is up against."""

    def __init__(self, env):
        super().__init__(env)
        zeros = lambda *k: torch.zeros(env.num_envs, *k, device=env.device)  # noqa: E731
        self.level = zeros()                    # the curb each is given, 0 to 1 of the highest
        self.step = zeros()                     # its height, down negative (m)
        self.edge = zeros()                     # where it is (x, m)
        self.asked = zeros() + 0.2              # the speed it is asked for (m/s)
        self.off = zeros(2)                     # what is wrong with the robot's idea of the edge and the height
        self.still = zeros()                    # for how long it has stood finished (s)
        self.vel = zeros(3)                     # the chassis's last velocity, for its acceleration
        self.jolt = zeros()
        self.worst, self.hit = zeros(), zeros()  # the most it has leaned (rad), and scraped its frame (N),
        self.least = zeros()                    # the least its center of mass has been inside its wheels (m),
        self.tippy = zeros()                    # for how long it was not (s),
        self.jolted = zeros()                   # and its hardest jolt (m/s^2)
        names = [n.split("/")[-1] for n in env.scene["wheels"].primary_names]
        self.order = torch.tensor([names.index(w) for w in gen1.FRONT + gen1.DRIVE + gen1.REAR], device=env.device)   # its wheels, among the sensor's
        self.given = None                       # for check_policy: the one curb it is to cross


def robot(env):
    if not hasattr(env, "own"):
        env.own = Robot(env)
    return env.own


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
    for x in (o.still, o.vel, o.jolt, o.worst, o.hit, o.tippy, o.jolted):
        x[env_ids] = 0
    o.least[env_ids] = 1.0
    pose = torch.zeros(n, 7, device=dev)
    pose[:, 0], pose[:, 2], pose[:, 3] = edge + torch.where(up, SLAB[0], -SLAB[0]), h - SLAB[2], 1
    env.scene["curb"].write_mocap_pose_to_sim(pose, env_ids=env_ids)
    o.place(env, env_ids, up=torch.where(up, 0.0, h), turn=(u[:, 6] * 2 - 1) * math.radians(4))


def keep(env):
    """What train.py saves with the policy: how high a curb each robot has come to."""
    return robot(env).level.cpu()


def go_on(env, level):
    """And gives back, from their second curb on. Without it, or for another number of robots, they go on with curbs of all
    heights."""
    o = robot(env)
    o.level[:] = level.to(env.device) if level is not None and len(level) == env.num_envs else torch.rand_like(o.level)


# --- where things are

class State(gen1.Motion):
    """The chair's motion, and where it is to the curb."""

    def __init__(self, env):
        super().__init__(env)
        o, d = robot(env), env.sim.data
        self.past, self.over = self.wheels(o, d.xpos[:, o.wheels], o.edge, o.step)
        self.lift = d.qpos[:, o.lift_q]
        self.left = PAST - self.past[:, 4:].min(-1).values                          # how far it has to go
        self.want = torch.minimum(o.asked, (2.0 * self.left).clamp_min(-0.1))       # past where it is to stop, it is to come back
        self.landed = (self.past[:, 4:] > 0.05).all(-1) & (self.over.abs() < 0.01).all(-1)
        # How far its center of mass is inside the wheels that bear something, fore and aft (m).
        x, com = d.xpos[:, o.wheels, 0], d.subtree_com[:, o.chassis, 0]
        bears = torch.nan_to_num(env.scene["wheels"].data.force_history.norm(dim=-1).mean(-1))[:, o.order] > 30
        far = torch.full_like(x, 1.0)
        ahead, behind = torch.where(bears, x - com[:, None], -far).amax(-1), torch.where(bears, com[:, None] - x, -far).amax(-1)
        self.margin = torch.minimum(ahead, behind).clamp(-0.3, 0.3)

    @staticmethod
    def wheels(o, at, edge, step):
        """Each wheel past an edge there, and over the ground under it (m): front, drive, rear."""
        past = at[:, :, 0] - edge[:, None]
        ground = torch.where(step[:, None] > 0, (past > 0) * step[:, None], (past <= 0) * -step[:, None])
        return past, at[:, :, 2] - o.radius - ground


def state(env):
    """For the rewards and terminations."""
    return gen1.after_step(env, State)


# --- what the policy sees, besides its own motion, lifts and wheels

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


def see_more(env):
    """What the robot could not know, for the critic alone: what its wheels and its frame bear, and the jolts."""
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
    return (o.jolt ** 2).clamp(max=2 * JOLT ** 2)


def scrape(env):
    """The hardest its frame has touched anything since the last step (N)."""
    return torch.nan_to_num(env.scene["frame"].data.force_history.norm(dim=-1).sum(1).amax(-1))


def scraping(env):
    return (scrape(env) / 100).clamp(0, 1)


def tipping(env):
    """Its center of mass near the edge of the wheels it stands on, or past it."""
    return ((STEADY - state(env).margin) / STEADY).clamp(0, 2)


def straying(env):
    s = state(env)
    return (s.heading / math.radians(5)) ** 2


def away(env):
    """The lifts away from where they started: a little all the while, more once it is over."""
    o, s = robot(env), state(env)
    return (s.lift / o.hi).abs().mean(-1) * torch.where((s.past[:, 4:] > 0.05).all(-1), 3.0, 0.1)


def finished_now(env):
    """Over the curb, all six wheels down, stopped, level and with its lifts back."""
    o, s = robot(env), state(env)
    return s.landed & (s.left.abs() < 0.10) & (s.v[:, 0].abs() < 0.06) & ((s.lift / o.hi).abs().amax(-1) < 0.2) & (s.pitch.abs() < LEVEL) & (s.roll.abs() < LEVEL)


def finished(env):
    """Finished, and some of it for coming near."""
    o, s = robot(env), state(env)
    lift, v = (s.lift / o.hi).abs().amax(-1), s.v[:, 0].abs()
    near = (s.past[:, 4:] > 0.05).all(-1) * torch.exp(-(s.left / 0.15) ** 2)
    return near * (0.3 * torch.exp(-(v / 0.06) ** 2) + 0.2 * (1 - lift).clamp_min(0) + 0.2 * torch.exp(-(lift / 0.2) ** 2) + 0.3 * torch.exp(-(s.over.abs().amax(-1) / 0.02) ** 2)) + finished_now(env)


def done(env):
    """It has stood there for a second: on to the next curb."""
    return robot(env).still > 1.0


def over(env):
    return (state(env).past[:, 4:] > 0.05).all(-1).float()


def failed(env):
    """Its frame on the curb, leaning too far, tipping, jolting, or off its way: no use going on. The first of the terminations, so it
    keeps the try's record too."""
    o, s = robot(env), state(env)
    o.still = torch.where(finished_now(env), o.still + env.step_dt, 0.0)
    o.hit, o.worst = torch.maximum(o.hit, scrape(env)), torch.maximum(o.worst, torch.maximum(s.pitch.abs(), s.roll.abs()))
    began = env.episode_length_buf > 10                                             # it is set down first
    o.tippy += (began & (s.margin < 0)) * env.step_dt
    o.least = torch.where(began, torch.minimum(o.least, s.margin), o.least)
    o.jolted = torch.where(began, torch.maximum(o.jolted, o.jolt), o.jolted)
    return (o.hit > SCRAPE) | (o.worst > LEAN) | (o.tippy > TIPPY) | (o.jolted > JOLT) | (s.heading.abs() > math.radians(25)) | (s.past[:, 0] < -1.2)


def lost(env):
    return env.termination_manager.terminated.float()


def crossed(env):
    """Over and finished, and on the way there it neither touched the curb with its frame nor leaned far nor tipped, nor jolted its rider."""
    o = robot(env)
    return (o.still > 0.5) & (o.hit < SCRAPE) & (o.worst < LEAN) & (o.tippy < TIPPY) & (o.jolted < JOLT)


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
            "leaned, deg": math.degrees(float(o.worst[0])), "scraped, N": float(o.hit[0]),
            "margin, cm": float(o.least[0]) * 100, "tippy, s": float(o.tippy[0]), "jolted, m/s2": float(o.jolted[0])}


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
            entities={"robot": EntityCfg(spec_fn=gen1.whole if full else gen1.chair, init_state=EntityCfg.InitialStateCfg(joint_pos=None)), "curb": EntityCfg(spec_fn=curb, init_state=EntityCfg.InitialStateCfg(pos=(5.0, 0, -0.1)))},
            sensors=(ContactSensorCfg(name="frame", primary=ContactMatch(mode="body", pattern=body, entity="robot"), fields=("found", "force"), reduce="netforce", history_length=10),
                     ContactSensorCfg(name="wheels", primary=ContactMatch(mode="subtree", pattern="(front_omni_[lr]|drive_wheel_[lr]|rear_omni_[lr])", entity="robot"), fields=("found", "force"), reduce="netforce", history_length=10))),
        actions={"chair": gen1.ChairActionCfg()},
        observations={
            "actor": ObservationGroupCfg(terms={"motion": T(func=see_motion, noise=noise(0.05), **gen1.FELT), "lifts": T(func=see_lifts, noise=noise(0.02), **gen1.FELT),
                                                "wheels": T(func=see_wheels, noise=noise(0.05), **gen1.FELT), "curb": T(func=see_curb, noise=noise(0.03), **gen1.LOOKED), "action": T(func=see_action)}, enable_corruption=True, nan_policy="sanitize"),
            "critic": ObservationGroupCfg(terms={"motion": T(func=see_motion), "lifts": T(func=see_lifts), "wheels": T(func=see_wheels), "curb": T(func=see_curb, params={"exact": True}),
                                                 "action": T(func=see_action), "more": T(func=see_more)}, enable_corruption=False, nan_policy="sanitize")},
        events={**varied, "begin": EventTermCfg(func=begin, mode="reset")},
        rewards={
            "going": R(func=going, weight=2.0), "finished": R(func=finished, weight=2.0), "over": R(func=over, weight=1.0),
            "leaning": R(func=leaning, weight=-0.3), "shaking": R(func=shaking, weight=-0.1), "scraping": R(func=scraping, weight=-5.0), "straying": R(func=straying, weight=-0.1), "tipping": R(func=tipping, weight=-0.5),
            "away": R(func=away, weight=-1.0), "jerk": R(func=action_rate_l2, weight=-0.01), "lost": R(func=lost, weight=-250.0)},
        terminations={"failed": TerminationTermCfg(func=failed), "time": TerminationTermCfg(func=time_out, time_out=True), "done": TerminationTermCfg(func=done, time_out=True), "nan": TerminationTermCfg(func=nan_detection)},
        metrics={"success": M(func=success, reduce="last"), "curb": M(func=curb_height, reduce="last"), "crossed_high": M(func=crossed_high, reduce="last"), "share_high": M(func=share_high, reduce="last")},
        viewer=ViewerConfig(lookat=(0.8, 0, 0.4), distance=3.5, elevation=-12.0, azimuth=110.0),
        sim=gen1.physics(contacts=40, rows=160), decimation=gen1.STEP, episode_length_s=20.0)


def rl_cfg():
    return gen1.ppo("curb", steps=32, iterations=1500, gamma=0.99, spread=0.8)
