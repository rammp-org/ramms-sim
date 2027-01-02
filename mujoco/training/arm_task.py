"""Picking things up from a table with RAMMP Gen1's arm, as an mjlab task.

The chair stands still, so it is part of the ground here; its arm starts folded over its right front corner. In front of
it is a table with a box on it that the gripper can take. The policy is to grasp the box, lift it to a goal and hold it.

Everything the policy sees is in the frame of the arm's base, so it does not matter what the arm stands on: the table is
from just under that base (an arm bolted to the table itself) to 40 cm above it.

A step is 20 ms. The policy sets how fast each joint's target moves, no faster than the real joint turns, and how far the
gripper is to close. What it does goes to the model's own servos, with their gains and torque limits.
"""
import math
from dataclasses import dataclass

import mujoco
import numpy as np
import torch
from mjlab.entity import EntityCfg
from mjlab.envs import ManagerBasedRlEnvCfg
from mjlab.envs.mdp import dr
from mjlab.envs.mdp.rewards import action_rate_l2
from mjlab.envs.mdp.terminations import nan_detection, time_out
from mjlab.managers.action_manager import ActionTerm, ActionTermCfg
from mjlab.managers.event_manager import EventTermCfg, RecomputeLevel, requires_model_fields
from mjlab.managers.metrics_manager import MetricsTermCfg
from mjlab.managers.observation_manager import ObservationGroupCfg, ObservationTermCfg
from mjlab.managers.reward_manager import RewardTermCfg
from mjlab.managers.scene_entity_config import SceneEntityCfg
from mjlab.managers.termination_manager import TerminationTermCfg
from mjlab.scene import SceneCfg
from mjlab.sensor import ContactMatch, ContactSensorCfg
from mjlab.terrains import TerrainEntityCfg
from mjlab.utils.lab_api.math import matrix_from_quat, quat_from_euler_xyz
from mjlab.utils.noise import UniformNoiseCfg
from mjlab.viewer import ViewerConfig

import gen1
import training_model
from gen1 import see_action

ARM = ["arm_joint_%d" % n for n in range(1, 8)]
SPEED = [1.39] * 4 + [1.22] * 3                 # what the Gen3's joints turn at, by Kinova's user guide (rad/s)
LEAD = 0.25                                     # how far a joint's target may be ahead of the joint (rad)
TOUCH = 5.0                                     # the arm touching its rider harder than this has failed (N)
STRUCK = 100.0                                  # so has it if it strikes the table harder than this (N)
ROOM = 0.01                                     # how much bigger its rider is in training, all round, so that it keeps clear of them (m)
GRIP_TIME = 0.7                                 # the gripper from open to closed (s)
PADS = "arm_2f85_(left|right)_pad[12]"
PINCH = "arm_2f85_pinch"
BASE = (-0.034, -0.262, 0.465)                  # the arm's base, on the chair standing at the origin (m)
STANDS = (-0.538656, 0.002557, 0.088418)        # and the chassis then
WRONG = 0.006                                   # the most the robot is wrong about where the box is, along each axis (m)
TABLE = (0.4, 0.6, 0.02)                        # half the size of its top (m)
# The rider, roughly, as boxes: what the arm must not reach through. (Where from the origin the chair stands at, x ahead, y
# left, z up from the ground; and half their sizes. All m.)
RIDER = {"torso": ((-0.30, 0, 0.76), (0.13, 0.20, 0.29)), "head": ((-0.27, 0, 1.18), (0.11, 0.10, 0.13)),
         "thighs": ((0.02, 0, 0.53), (0.25, 0.17, 0.07)), "shins": ((0.32, 0, 0.29), (0.07, 0.15, 0.20))}


# --- the scene

def chair():
    """RAMMP Gen1 as training_model makes it, standing still, with its rider. The arm collides with both here; in RAMMS the
    robot collides only with the world."""
    spec = mujoco.MjSpec.from_file(gen1.MODEL)
    training_model.training_model(spec, "moving", chair="parked")
    arm = {b.name for b in training_model.subtree(spec.body("arm_base_link"))}
    seat_rider(spec, room=ROOM, contype=1, conaffinity=2)
    for b in spec.bodies:
        for g in b.geoms:
            if b.name not in arm and (g.contype or g.conaffinity):
                g.contype, g.conaffinity = 1, 2
    for k in list(spec.keys):
        spec.delete(k)
    return spec


def seat_rider(spec, room=0.0, **how):
    m = spec.copy().compile()
    d = mujoco.MjData(m)
    mujoco.mj_forward(m, d)
    for name, (pos, half) in RIDER.items():
        spec.body("seat").add_geom(name="rider_" + name, type=mujoco.mjtGeom.mjGEOM_BOX, pos=pos - d.body("seat").xpos, size=np.array(half) + room, mass=0,
                                   rgba=[0.3, 0.5, 0.8, 0.3], **how)


def folded():
    """The arm's joints as it is stowed, by name (rad)."""
    m = mujoco.MjModel.from_xml_path(gen1.MODEL)
    return dict(zip(ARM, (float(q) for q in m.numeric("arm_stow").data)))


def whole():
    """The robot as RAMMS has it, on its wheels, for check_policy. Its arm collides with the chair and its rider here too."""
    spec = mujoco.MjSpec.from_file(gen1.MODEL)
    arm = {b.name for b in training_model.subtree(spec.body("arm_base_link"))}
    for b in spec.bodies:
        for g in b.geoms:
            if g.contype or g.conaffinity:
                if b.name in arm:
                    g.conaffinity |= 4
                else:
                    g.contype |= 4
    seat_rider(spec, contype=4, conaffinity=0)
    for k in list(spec.keys):
        spec.delete(k)
    return spec


def stand(m):
    """Whole, its drive wheels are braked: what check_policy is to do before each physics step. (Fixed, it needs none.)"""
    if not any(m.joint(j).name == "robot/drive_wheel_l" for j in range(m.njnt)):
        return None
    wheels = [(m.joint("robot/drive_wheel_" + s), m.actuator("robot/drive_" + s).id) for s in ("l", "r")]
    most = m.actuator_ctrlrange[wheels[0][1], 1]

    def hold(d):
        for j, a in wheels:
            d.ctrl[a] = min(most, max(-most, -400 * d.qpos[j.qposadr[0]] - 30 * d.qvel[j.dofadr[0]]))
    return hold


def table():
    spec = mujoco.MjSpec()
    top = spec.worldbody.add_body(name="table")
    top.add_geom(name="table", type=mujoco.mjtGeom.mjGEOM_BOX, size=TABLE, pos=[0, 0, -TABLE[2]], rgba=[0.6, 0.5, 0.4, 1])
    return spec


def thing():
    spec = mujoco.MjSpec()
    b = spec.worldbody.add_body(name="thing")
    b.add_freejoint(name="thing")
    b.add_geom(name="thing", type=mujoco.mjtGeom.mjGEOM_BOX, size=[0.03, 0.03, 0.06], mass=0.35, contype=1, conaffinity=5, rgba=[0.8, 0.2, 0.2, 1])
    return spec


class Robot:
    """Where the arm's parts are in the simulation, and what each environment is up against."""

    def __init__(self, env):
        m, dev, n = env.sim.mj_model, env.device, env.num_envs
        at = lambda ids: torch.tensor([int(i) for i in ids], device=dev)  # noqa: E731
        self.q = at(m.joint("robot/" + j).qposadr[0] for j in ARM)
        self.v = at(m.joint("robot/" + j).dofadr[0] for j in ARM)
        self.u = at(m.actuator("robot/" + j).id for j in ARM)
        self.finger_u = m.actuator("robot/arm_2f85_fingers_actuator").id
        self.finger_q = at(m.joint("robot/arm_2f85_%s_driver_joint" % s).qposadr[0] for s in ("left", "right"))
        self.base, self.pinch = m.body("robot/arm_base_link").id, m.site("robot/" + PINCH).id
        self.box, self.box_q, self.box_v = m.body("thing/thing").id, int(m.joint("thing/thing").qposadr[0]), int(m.joint("thing/thing").dofadr[0])
        self.box_geom = m.geom("thing/thing").id
        self.home = torch.tensor(m.key("init_state").qpos, device=dev, dtype=torch.float)
        zeros = lambda *k: torch.zeros(n, *k, device=dev)  # noqa: E731
        self.half, self.mass = zeros(3) + 0.03, zeros() + 0.35                      # half the box's size, and its mass
        self.table = zeros(3)                   # the table: the middle of its near edge (m)
        self.goal = zeros(3)                    # where the box is to go (m)
        self.wrong = zeros(3)                   # what is wrong with where the robot takes the box to be (m)
        self.held = zeros()                     # for how long it has been held there (s)
        self.touch = zeros()                    # the hardest the arm or the box has touched its rider or their seat (N),
        self.struck = zeros()                   # and the arm the table
        self.fastest = zeros()                  # the fastest a joint has turned, by what it can


def robot(env):
    if not hasattr(env, "own"):
        env.own = Robot(env)
    return env.own


# --- what the policy does

@dataclass(kw_only=True)
class ArmActionCfg(ActionTermCfg):
    entity_name: str = "robot"
    late: tuple = gen1.LATE

    def build(self, env):
        return ArmAction(self, env)


class ArmAction(ActionTerm):
    """-1 to 1 for each joint: the speed of its target, as a share of the joint's. And for the gripper: where it is to be,
    open to closed, as fast as it goes."""

    def __init__(self, cfg, env):
        super().__init__(cfg, env)
        self.of = o = robot(env)
        m, n, dev = env.sim.mj_model, self.num_envs, self.device
        self.step = torch.tensor(SPEED, device=dev) * env.step_dt
        self.home = o.home[o.q]
        low, high = [], []
        for j, home in zip(ARM, self.home.tolist()):
            # The joints that turn without end: half a turn from where they start, either way, is all that is needed.
            lo, hi = m.joint("robot/" + j).range if m.joint("robot/" + j).limited[0] else (home - math.pi, home + math.pi)
            low, high = low + [lo + 0.02], high + [hi - 0.02]
        self.low, self.high = torch.tensor(low, device=dev, dtype=torch.float), torch.tensor(high, device=dev, dtype=torch.float)
        self.raw, self.late = torch.zeros(n, 8, device=dev), gen1.Late(cfg.late, env, 8)
        self.target = self.home.repeat(n, 1)
        self.grip = torch.zeros(n, 1, device=dev)                                   # 0 open, 1 closed

    @property
    def action_dim(self):
        return 8

    @property
    def raw_action(self):
        return self.raw

    def process_actions(self, actions):
        self.raw[:] = actions
        a = self.late(actions).clamp(-1, 1)
        q = self._env.sim.data.qpos[:, self.of.q]
        self.target = (self.target + a[:, :7] * self.step).clamp(q - LEAD, q + LEAD).clamp(self.low, self.high)
        most = self._env.step_dt / GRIP_TIME
        self.grip = self.grip + (0.5 + 0.5 * a[:, 7:] - self.grip).clamp(-most, most)

    def apply_actions(self):
        ctrl = self._env.sim.data.ctrl
        ctrl[:, self.of.u] = self.target
        ctrl[:, self.of.finger_u] = self.grip[:, 0] * 255

    def reset(self, env_ids=None):
        ids = slice(None) if env_ids is None else env_ids
        self.raw[ids] = 0
        self.grip[ids] = 0
        self.target[ids] = self._env.sim.data.qpos[ids][:, self.of.q]
        self.late.reset(ids)


# --- an episode's beginning

@requires_model_fields("geom_size", "geom_rbound", "geom_aabb", "body_mass", "body_inertia", recompute=RecomputeLevel.set_const)
def things(env, env_ids, half_width=(0.02, 0.037), half_height=(0.03, 0.10), mass=(0.1, 0.8)):
    """Every robot its own box, for good: its size and mass."""
    o, dev, m = robot(env), env.device, env.sim.model
    lo, hi = torch.tensor([half_width[0]] * 2 + [half_height[0], mass[0]], device=dev), torch.tensor([half_width[1]] * 2 + [half_height[1], mass[1]], device=dev)
    v = lo + torch.rand(env.num_envs, 4, device=dev) * (hi - lo)
    size, kg, sq = v[:, :3], v[:, 3], v[:, :3] ** 2
    m.geom_size[:, o.box_geom] = size
    m.geom_rbound[:, o.box_geom] = size.norm(dim=-1)
    m.geom_aabb[:, o.box_geom, 1] = size
    m.body_mass[:, o.box] = kg
    m.body_inertia[:, o.box] = kg[:, None] / 3 * torch.stack([sq[:, 1] + sq[:, 2], sq[:, 0] + sq[:, 2], sq[:, 0] + sq[:, 1]], -1)
    o.half[:], o.mass[:] = size, kg


def begin(env, env_ids, joints=0.10, table_z=(-0.05, 0.40), tilt=0.0):
    """The arm folded, near enough, on a chair that leans a little; a table; the box somewhere on it that the arm reaches;
    and where to hold it."""
    o, n, dev = robot(env), len(env_ids), env.device
    u = torch.rand(n, 20, device=dev)
    q = o.home.repeat(n, 1)
    arm = env.action_manager.get_term("arm")
    q[:, o.q] = (q[:, o.q] + (u[:, 8:15] * 2 - 1) * joints).clamp(arm.low, arm.high)
    base = torch.tensor(BASE, device=dev)
    zero = torch.zeros(n, device=dev)
    if env.scene["robot"].is_mocap:
        lean = (u[:, 15:17] * 2 - 1) * math.radians(tilt)
        turn = quat_from_euler_xyz(lean[:, 0], lean[:, 1], zero)
        at = base - (matrix_from_quat(turn) @ base)                                 # about the arm's base, which stays put
        env.scene["robot"].write_mocap_pose_to_sim(torch.cat([at, turn], -1), env_ids=env_ids)

    z = table_z[0] + u[:, 0] * (table_z[1] - table_z[0])
    # Its edge is over the rider's lap when it is high enough for their knees, and in front of them when not.
    edge = torch.where(z > 0.19, 0.25 + 0.20 * u[:, 1], 0.44 + 0.08 * u[:, 1])
    top = torch.stack([edge + TABLE[0], zero + 0.2, z], -1) + base
    env.scene["table"].write_mocap_pose_to_sim(torch.cat([top, quat_from_euler_xyz(zero, zero, zero)], -1), env_ids=env_ids)
    o.table[env_ids] = torch.stack([edge, zero, z], -1) + base

    y = -0.30 + 0.60 * u[:, 2]
    far = (0.75 ** 2 - y ** 2 - (z - 0.28) ** 2).clamp_min(0).sqrt()                  # from the shoulder, at arm's length
    x = edge + 0.06 + u[:, 3] * (far - edge - 0.06).clamp(0.02, 0.25)
    high = o.half[env_ids, 2]
    q[:, o.box_q:o.box_q + 3] = torch.stack([x, y, z + high + 0.002], -1) + base
    q[:, o.box_q + 3:o.box_q + 7] = quat_from_euler_xyz(zero, zero, (u[:, 4] * 2 - 1) * math.pi)
    env.sim.data.qpos[env_ids] = q
    env.sim.data.qvel[env_ids] = 0
    o.goal[env_ids] = torch.stack([x + (u[:, 5] - 0.7) * 0.2, y + (u[:, 6] - 0.5) * 0.3, z + high + 0.10 + 0.20 * u[:, 7]], -1) + base
    o.wrong[env_ids] = (u[:, 17:20] * 2 - 1) * WRONG
    for x in (o.held, o.touch, o.struck, o.fastest):
        x[env_ids] = 0


# --- where things are

class State:
    """Where the hand, the box and the rest are, from the arm's base and level."""

    def __init__(self, env):
        o, d = robot(env), env.sim.data
        base = d.xpos[:, o.base]
        self.frame = d.xmat[:, o.base].reshape(-1, 3, 3)
        self.pinch = d.site_xpos[:, o.pinch] - base
        self.hand = d.site_xmat[:, o.pinch].reshape(-1, 3, 3)
        self.box = d.xpos[:, o.box] - base
        self.goal, self.table = o.goal - base, o.table - base
        self.turn = d.xmat[:, o.box].reshape(-1, 3, 3)
        self.speed = d.qvel[:, o.box_v:o.box_v + 6]
        # The point to take it at: its middle, or as near the hand as its height allows.
        up = self.turn[:, :, 2]
        along = ((self.pinch - self.box) * up).sum(-1, keepdim=True)
        room = (o.half[:, 2:] - 0.02).clamp_min(0)
        self.take = self.box + up * along.clamp(-room, room)
        self.reach = (self.pinch - self.take).norm(dim=-1)
        # How well the fingers would close on two of its sides, 0 to 1: their way of closing along one of its own.
        self.square = (self.hand[:, :, 1, None] * self.turn[:, :, :2]).sum(1).abs().amax(-1)
        self.off = (self.goal - self.box).norm(dim=-1)
        self.rise = self.box[:, 2] - self.table[:, 2] - o.half[:, 2]
        # What the fingers hold it with (N): their pads' forces toward each other, not what they press it down with.
        f = torch.nan_to_num(env.scene["pads"].data.force)
        left = torch.tensor(["left" in n for n in env.scene["pads"].primary_names], device=f.device)
        close = self.hand[:, :, 1]
        a, b = ((f * left[:, None]).sum(1) * close).sum(-1), ((f * ~left[:, None]).sum(1) * close).sum(-1)
        self.squeeze = torch.where(a * b < 0, torch.minimum(a.abs(), b.abs()), torch.zeros_like(a))
        self.press = f.sum(1).norm(dim=-1)                                            # what is left over: its weight, once it is held
        self.grip = self.squeeze > 1.0
        self.upright = up[:, 2]

    def seen(self, v):
        """A direction or an offset as the arm's base has it."""
        return (v[:, None] @ self.frame).squeeze(1)


def state(env):
    """For the rewards and terminations."""
    return gen1.after_step(env, State)


# --- what the policy sees: its own joints and gripper, the box, the table and the goal

def see_joints(env):
    o, a, q = robot(env), env.action_manager.get_term("arm"), env.sim.data.qpos
    return torch.cat([q[:, o.q] - a.home, a.target - q[:, o.q]], -1)


def see_speeds(env):
    return env.sim.data.qvel[:, robot(env).v]


def see_grip(env):
    return torch.cat([env.sim.data.qpos[:, robot(env).finger_q] / 0.8, env.action_manager.get_term("arm").grip], -1)


def see_hand(env):
    s = State(env)
    return torch.cat([s.seen(s.pinch), s.seen(s.hand[:, :, 0]), s.seen(s.hand[:, :, 2])], -1)


def see_box(env, exact=False):
    """Where it is from the hand, as the robot takes it to be, and how it stands. (A box looks the same turned half round:
    its turn's double.)"""
    s = State(env)
    off = 0 if exact else robot(env).wrong
    side = s.seen(s.turn[:, :, 0])
    c, n = side[:, 0], side[:, 1]
    return torch.cat([s.seen(s.box + off - s.pinch), s.seen(s.turn[:, :, 2]), torch.stack([c * c - n * n, 2 * c * n], -1)], -1)


def see_place(env, exact=False):
    """The box's size, and the table's edge and height, as wrong as the box's place."""
    o, s = robot(env), State(env)
    return torch.cat([o.half, s.seen(s.table + (0 if exact else o.wrong))[:, ::2]], -1)


def see_goal(env, exact=False):
    s = State(env)
    return s.seen(s.goal - s.box - (0 if exact else robot(env).wrong))


def see_more(env):
    """What the robot could not know, for the critic alone."""
    s = State(env)
    return torch.cat([s.speed, s.grip[:, None].float(), robot(env).mass[:, None], env.scene["pads"].data.force.norm(dim=-1) / 10], -1)


# --- what counts

def reaching(env):
    s = state(env)
    d, square = s.reach, ((s.square - 0.7) / 0.3).clamp(0, 1)
    return 0.4 * (1 - torch.tanh(d / 0.3)) + (0.3 * (1 - torch.tanh(d / 0.08)) + 0.3 * (1 - torch.tanh(d / 0.025))) * (0.4 + 0.6 * square)


def taking(env):
    s = state(env)
    return (s.grip & (s.reach < 0.04)) * (0.3 + 0.7 * (s.squeeze / 10).clamp(0, 1))


def closing(env):
    """The gripper told to close where it has the box between its fingers, and to stay open where it has not."""
    s, grip = state(env), env.action_manager.get_term("arm").grip[:, 0]
    there = torch.exp(-(s.reach / 0.02) ** 2) * (s.square > 0.85)
    return grip * (1.2 * there - 0.2)


def lifting(env):
    s = state(env)
    return s.grip * (s.reach < 0.04) * (s.rise / 0.10).clamp(0, 1)


def bringing(env, scale):
    s = state(env)
    return s.grip * (s.reach < 0.04) * (s.rise > 0.02) * torch.exp(-(s.off / scale) ** 2)


def there_now(env):
    s = state(env)
    return s.grip & (s.off < 0.03) & (s.speed[:, :3].norm(dim=-1) < 0.05) & (s.upright > 0.9)


def there(env):
    """The box at the goal, held still and upright."""
    return there_now(env).float()


def tipping(env):
    return (1 - state(env).upright).clamp(0, 1)


def hardest(env, sensor):
    """The most this contact has borne since the last step (N)."""
    return torch.nan_to_num(env.scene[sensor].data.force_history.norm(dim=-1).amax((1, 2)))


def table_knocked(env):
    return (hardest(env, "on_table") / 20).clamp(0, 1)


def lost(env):
    return env.termination_manager.terminated.float()


def pressing(env):
    """Leaning on the box: more than it weighs and it takes to pick it up."""
    return ((state(env).press - 15) / 50).clamp(0, 1)


def haste(env):
    """How fast each joint turns, by what it can."""
    return env.sim.data.qvel[:, robot(env).v].abs() / env.action_manager.get_term("arm").step * env.step_dt


def rushing(env):
    """Joints faster than they can be: overshooting."""
    return (haste(env) - 1).clamp(0, 1).sum(-1)


def fell(env):
    s = state(env)
    return (s.rise < -0.05) | (s.upright < 0.3)


def touched(env):
    """The arm, or the box, against its rider or their seat. The first of the terminations, so it keeps the try's record
    too: for how long the box has been held at the goal, the hardest touches, and the fastest joint."""
    o = robot(env)
    o.held = torch.where(there_now(env), o.held + env.step_dt, 0.0)
    o.touch = torch.stack([o.touch, hardest(env, "arm_on_rider"), hardest(env, "box_on_rider")]).amax(0)
    o.struck = torch.maximum(o.struck, hardest(env, "on_table"))
    o.fastest = torch.maximum(o.fastest, haste(env).amax(-1))
    return o.touch > TOUCH


def struck(env):
    """The arm against the table, hard."""
    return robot(env).struck > STRUCK


def success(env):
    """Held at the goal for its last half second, the rider left alone, and the table never struck."""
    o = robot(env)
    return ((o.held > 0.5) & (o.touch <= TOUCH) & (o.struck <= STRUCK)).float()


# --- the task

def again(env, k, n):
    """Another box, for check_policy's next go."""
    env.event_manager.apply(mode="startup")


def outcome(env):
    o, s = robot(env), State(env)
    return {"success": bool(success(env)[0]), "off the goal, cm": float(s.off[0]) * 100, "lifted, cm": float(s.rise[0]) * 100,
            "box, kg": float(o.mass[0]), "table, cm": float(o.table[0, 2]) * 100, "touched the rider, N": float(o.touch[0]),
            "struck the table, N": float(o.struck[0]), "fastest joint, %": float(o.fastest[0]) * 100}


def draw(env, scene):
    """The goal, as a green ball."""
    at = robot(env).goal[0].cpu().numpy()
    mujoco.mjv_initGeom(scene.geoms[scene.ngeom], mujoco.mjtGeom.mjGEOM_SPHERE, [0.02, 0, 0], at, np.eye(3).ravel(), np.array([0.1, 0.8, 0.2, 0.7], np.float32))
    scene.ngeom += 1


def env_cfg(play=False, full=False):
    """play: for check_policy, on a level chair. full: the full robot."""
    noise = lambda x: UniformNoiseCfg(n_min=-x, n_max=x)  # noqa: E731
    T = ObservationTermCfg
    felt, looked = gen1.FELT, gen1.LOOKED
    seen = {"joints": T(func=see_joints, noise=noise(0.005), **felt), "speeds": T(func=see_speeds, noise=noise(0.05), scale=0.5, **felt),
            "grip": T(func=see_grip, **felt), "hand": T(func=see_hand, **felt), "box": T(func=see_box, noise=noise(0.005), **looked),
            "place": T(func=see_place), "goal": T(func=see_goal, noise=noise(0.005), **looked), "action": T(func=see_action)}
    R = RewardTermCfg
    return ManagerBasedRlEnvCfg(
        scene=SceneCfg(
            num_envs=1, env_spacing=0.0, terrain=TerrainEntityCfg(terrain_type="plane"),
            entities={
                "robot": EntityCfg(spec_fn=whole if full else chair, init_state=EntityCfg.InitialStateCfg(pos=STANDS if full else (0, 0, 0), joint_pos={**folded(), "(?!arm_joint).*": 0.0})),
                "table": EntityCfg(spec_fn=table), "thing": EntityCfg(spec_fn=thing, init_state=EntityCfg.InitialStateCfg(pos=(0.6, 0, 0.8)))},
            sensors=(
                ContactSensorCfg(name="pads", primary=ContactMatch(mode="geom", pattern=PADS, entity="robot"), secondary=ContactMatch(mode="body", pattern="thing", entity="thing"),
                                 fields=("found", "force"), reduce="netforce"),
                ContactSensorCfg(name="on_table", primary=ContactMatch(mode="body", pattern="table", entity="table"), secondary=ContactMatch(mode="subtree", pattern="arm_shoulder_link", entity="robot"),
                                 fields=("found", "force"), reduce="netforce", history_length=10),
                ContactSensorCfg(name="arm_on_rider", primary=ContactMatch(mode="subtree", pattern="arm_half_arm_1_link", entity="robot"), secondary=ContactMatch(mode="body", pattern="seat", entity="robot"),
                                 fields=("found", "force"), reduce="netforce", history_length=10),
                ContactSensorCfg(name="box_on_rider", primary=ContactMatch(mode="body", pattern="thing", entity="thing"), secondary=ContactMatch(mode="body", pattern="seat", entity="robot"),
                                 fields=("found", "force"), reduce="netforce", history_length=10))),
        actions={"arm": ArmActionCfg()},
        observations={"actor": ObservationGroupCfg(terms=dict(seen), enable_corruption=True, nan_policy="sanitize"),
                      "critic": ObservationGroupCfg(terms={**{k: T(func=t.func, scale=t.scale, params={"exact": True} if k in ("box", "goal", "place") else {}) for k, t in seen.items()}, "more": T(func=see_more)}, enable_corruption=False, nan_policy="sanitize")},
        events={
            "things": EventTermCfg(func=things, mode="startup"),
            "pads": EventTermCfg(func=dr.geom_friction, mode="startup", params={"asset_cfg": SceneEntityCfg("robot", geom_names=(PADS,)), "operation": "scale", "axes": [0], "ranges": (0.7, 1.5), "shared_random": True}),
            "begin": EventTermCfg(func=begin, mode="reset", params={"tilt": 0.0 if play else 2.0})},
        rewards={
            "reaching": R(func=reaching, weight=2.0), "taking": R(func=taking, weight=2.0), "closing": R(func=closing, weight=1.0), "lifting": R(func=lifting, weight=5.0),
            "bringing": R(func=bringing, weight=5.0, params={"scale": 0.25}), "exactly": R(func=bringing, weight=5.0, params={"scale": 0.05}),
            "there": R(func=there, weight=5.0),
            "tipping": R(func=tipping, weight=-3.0), "pressing": R(func=pressing, weight=-2.0), "on_table": R(func=table_knocked, weight=-1.0), "rushing": R(func=rushing, weight=-1.0),
            "lost": R(func=lost, weight=-250.0), "jerk": R(func=action_rate_l2, weight=-0.004)},
        terminations={"touched": TerminationTermCfg(func=touched), "struck": TerminationTermCfg(func=struck), "time": TerminationTermCfg(func=time_out, time_out=True), "fell": TerminationTermCfg(func=fell), "nan": TerminationTermCfg(func=nan_detection)},
        metrics={"success": MetricsTermCfg(func=success, reduce="last")},
        viewer=ViewerConfig(lookat=(0.35, -0.2, 0.7), distance=2.0, elevation=-20.0, azimuth=140.0),
        sim=gen1.physics(contacts=30, rows=160), decimation=gen1.STEP, episode_length_s=8.0)


def rl_cfg():
    return gen1.ppo("arm", steps=24, iterations=3000, gamma=0.985)
