#!/usr/bin/env python3
"""A trained policy on the robot as RAMMS has it: the full RAMMP Gen1, rollers and all, stepped by MuJoCo on the processor.

    python mujoco/training/check_policy.py curb [Saved/train/curb/policy.onnx] [--episodes 200] [--jobs 20]
    python mujoco/training/check_policy.py curb --episodes 4 --clip curb.mp4

Without a policy it runs the one kept in policies/. The task is the one train.py trained on, one robot at a time, and what
the robot sees is as noisy, but the policy does not try things out, the curbs are 5 to 15 cm, and the chair is the nominal
one: level for the arm, its load and grip as they are for the curb. It says how often the policy succeeds. --model training
steps the training model the same way, and --model warp steps that with MuJoCo Warp, as training does: that tells what the
model costs from what the engine does. The same --episodes and --seed are the same tries, whatever the rest. Needs mjlab,
like train.py; on a machine without a screen, filming needs MUJOCO_GL=egl.
"""
import argparse
import concurrent.futures
import contextlib
import importlib
import io
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mujoco  # noqa: E402

from train import TASKS  # noqa: E402

GIVEN = ("qpos", "qvel", "ctrl", "mocap_pos", "mocap_quat")
# What a step works out that a task may look at.
TAKEN = ("qpos", "qvel", "qacc", "xpos", "xquat", "xmat", "xipos", "subtree_com", "cvel", "geom_xpos", "geom_xmat", "site_xpos", "site_xmat", "sensordata",
         "actuator_force", "actuator_length", "actuator_velocity", "qfrc_actuator")
TRIES = 10                                      # how many one environment is for: the next ones have boxes, say, of their own


class Plain:
    """Stands in for the environment's MuJoCo Warp simulation: MuJoCo steps instead, and the results go where Warp's would."""

    def __init__(self, env, task):
        import torch
        self.torch, self.env, self.sim, self.m = torch, env, env.sim, env.sim.mj_model
        # RAMMS's solver settings, not training's: with 30 line search iterations MuJoCo's solver now and then gives up on a
        # step of the full robot, and its rear linkage jumps (in 4 crossings of 22).
        self.m.opt.iterations, self.m.opt.ls_iterations = 100, 50
        # MuJoCo sorts out what may touch by boxes round the geoms as they were compiled, and these are given other sizes.
        self.m.opt.disableflags |= mujoco.mjtDisableBit.mjDSBL_MIDPHASE
        self.d = mujoco.MjData(self.m)
        self.hold = task.stand(self.m) if hasattr(task, "stand") else None
        self.sim.step, self.sim.forward = self.step, self.forward
        self.own = [f for f in env.event_manager.domain_randomization_fields if hasattr(self.m, f)]
        self.given, self.taken = ([f for f in names if getattr(self.d, f).size] for names in (GIVEN, TAKEN))
        self.watch = None

    def give(self):
        s, d = self.sim.data, self.d
        for f in self.given:
            getattr(d, f)[:] = getattr(s, f)[0].cpu().numpy().reshape(getattr(d, f).shape)
        for f in self.own:                      # what this robot was given of its own: sizes, masses, friction
            v = getattr(self.sim.model, f)[0].cpu().numpy()
            getattr(self.m, f)[:] = v.reshape(getattr(self.m, f).shape)

    def take(self):
        for f in self.taken:
            to = getattr(self.sim.data, f)
            to[0] = self.torch.as_tensor(np.asarray(getattr(self.d, f)).reshape(tuple(to.shape[1:])), dtype=to.dtype)

    def step(self):
        self.give()
        if self.hold:
            self.hold(self.d)
        mujoco.mj_step(self.m, self.d)
        self.take()
        if self.watch:
            self.watch(self.d)

    def forward(self):
        self.give()
        mujoco.mj_forward(self.m, self.d)
        self.take()


class Clip:
    """A film of what the policy does, 25 pictures a second."""

    def __init__(self, path, task, env, m):
        import imageio.v2 as imageio
        self.task, self.env, self.m = task, env, m
        m.vis.global_.offwidth, m.vis.global_.offheight = 960, 540
        self.r, self.opt = mujoco.Renderer(m, 540, 960), mujoco.MjvOption()
        self.opt.geomgroup[:] = [1, 1, 1, 0, 0, 0]
        self.cam = mujoco.MjvCamera()
        v = task.env_cfg().viewer
        self.cam.lookat[:], self.cam.distance, self.cam.elevation, self.cam.azimuth = v.lookat, v.distance, v.elevation, v.azimuth
        self.out, self.last = imageio.get_writer(path, fps=25, quality=8, macro_block_size=1), -1.0

    def __call__(self, d):
        if 0 <= d.time - self.last < 0.04 - 1e-9:
            return
        self.last = d.time
        self.r.update_scene(d, self.cam, self.opt)
        if hasattr(self.task, "draw"):
            self.task.draw(self.env, self.r.scene)
        self.out.append_data(self.r.render())


def run(name, policy, episodes, model, clip=None, seed=1, late=None):
    """These tries, one after the other in one environment: what the task says came of each."""
    import torch
    from mjlab.envs import ManagerBasedRlEnv
    from onnx.reference import ReferenceEvaluator
    task = importlib.import_module(name + "_task")
    cfg = task.env_cfg(play=True, full=model == "full")
    cfg.scene.num_envs, cfg.seed, cfg.auto_reset = 1, seed, False
    if late is not None:
        for action in cfg.actions.values():
            action.late = (late, late)
    with contextlib.redirect_stdout(io.StringIO()):     # (mjlab's tables)
        env = ManagerBasedRlEnv(cfg, device="cpu")
    plain = Plain(env, task) if model != "warp" else None
    net = ReferenceEvaluator(policy)
    put = net.input_names[0]
    if clip:
        plain.watch = clip = Clip(clip, task, env, plain.m)
    rows = []
    for k in range(episodes):
        torch.manual_seed(1000 * seed + k)      # the same try for every model and policy
        if hasattr(task, "again"):
            task.again(env, k, episodes)
        obs, _ = env.reset()
        over = False
        while not over:
            a = net.run(None, {put: obs["actor"].numpy().astype(np.float32)})[0]
            obs, _, ended, late, _ = env.step(torch.as_tensor(a))
            over = bool(ended[0] or late[0])
        rows.append(task.outcome(env))
    if clip:
        clip.out.close()
    env.close()
    return rows


def told(row):
    return "  ".join("%s %s" % (a, ("%.3g" % b) if not isinstance(b, bool) else ("yes" if b else "NO")) for a, b in row.items())


def whose(path):
    """The task a policy was trained for, as train.py wrote it in its file (none for one that did not come from it)."""
    import onnx
    return {p.key: p.value for p in onnx.load(path).metadata_props}.get("task")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("task", choices=TASKS)
    ap.add_argument("policy", nargs="?", help="policy.onnx, as train.py writes it (default: the one in policies/)")
    ap.add_argument("--episodes", type=int, default=50, help="how many tries")
    ap.add_argument("--jobs", type=int, default=1, help="how many %d tries each to run at once, on a core each" % TRIES)
    ap.add_argument("--model", choices=("full", "training", "warp"), default="full")
    ap.add_argument("--clip", metavar="FILE.mp4", help="film them all, one after the other")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--late", type=int, metavar="STEPS", help="what the policy sets comes this many steps of 20 ms late in every try (default: as in training)")
    args = ap.parse_args()
    policy = args.policy or os.path.join(HERE, "policies", args.task + ".onnx")
    if not policy.endswith(".onnx") or not os.path.exists(policy):
        ap.error("there is no policy %s: it takes the policy.onnx that train.py writes" % policy)
    if whose(policy) not in (None, args.task):
        ap.error("%s was trained for %s, not %s" % (policy, whose(policy), args.task))
    if args.clip and (args.model == "warp" or args.jobs > 1):
        ap.error("--clip films MuJoCo, one try after the other: --model full or training, and no --jobs")
    if args.clip:
        rows = run(args.task, policy, args.episodes, args.model, args.clip, args.seed, args.late)
    else:
        parts = [(args.seed + k, min(TRIES, args.episodes - k * TRIES)) for k in range((args.episodes + TRIES - 1) // TRIES)]
        rows = []
        with concurrent.futures.ProcessPoolExecutor(max(1, args.jobs)) as pool:
            for part in pool.map(run, *zip(*[(args.task, policy, n, args.model, None, seed, args.late) for seed, n in parts])):
                rows += part
                for k, row in enumerate(part):
                    print("%3d  %s" % (len(rows) - len(part) + k + 1, told(row)), flush=True)
    n = sum(r["success"] for r in rows)
    print("%d of %d succeeded on the %s model" % (n, len(rows), args.model))


if __name__ == "__main__":
    main()
