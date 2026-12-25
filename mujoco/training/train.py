#!/usr/bin/env python3
"""Trains a policy for RAMMP Gen1 on the GPU, with mjlab.

    python mujoco/training/train.py arm --out Saved/train/arm [--worlds 8192] [--iterations 3000] [--resume model_500.pt]

What it writes in OUT, every 100 iterations and at the end: the policy with all it takes to go on learning (model_N.pt), and
policy.onnx, which runs anywhere: the observations in, the actions out. And its progress, for TensorBoard. A file called stop
in OUT ends it at the next of those. The tasks: arm (arm_task.py) and curb (curb_task.py).
"""
import argparse
import importlib
import os
import sys
import time
from dataclasses import asdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
TASKS = {"arm": "arm_task", "curb": "curb_task"}


def make(task, worlds, device):
    """The task's environment with that many robots, as the runner takes it, and its learning settings."""
    from mjlab.envs import ManagerBasedRlEnv
    from mjlab.rl import RslRlVecEnvWrapper
    mod = importlib.import_module(TASKS[task])
    cfg, rl = mod.env_cfg(), mod.rl_cfg()
    cfg.scene.num_envs, cfg.seed = worlds, rl.seed
    return RslRlVecEnvWrapper(ManagerBasedRlEnv(cfg, device=device)), rl


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("task", choices=sorted(TASKS))
    ap.add_argument("--out", required=True)
    ap.add_argument("--worlds", type=int, default=8192)
    ap.add_argument("--iterations", type=int)
    ap.add_argument("--resume", metavar="MODEL.pt", help="go on from this policy")
    ap.add_argument("--device", default="cuda:0")
    args = ap.parse_args()
    from mjlab.rl import MjlabOnPolicyRunner

    class Runner(MjlabOnPolicyRunner):
        """Keeps what the task has to go on with (the curbs its robots have come to) with the policy, and pays less and less
        for trying things out: nothing at the end, when the policy is to do its best."""

        def save(self, path, infos=None):
            self.alg.entropy_coef = rl.algorithm.entropy_coef * max(0.0, 1 - (self.current_learning_iteration - first) / n)
            super().save(path, {**(infos or {}), "task": task.keep(env.unwrapped) if hasattr(task, "keep") else None})
            self.export_policy_to_onnx(args.out)
            if os.path.exists(stop):
                print("stopped at iteration %d" % self.current_learning_iteration)
                raise SystemExit
    from mjlab.utils.torch import configure_torch_backends
    configure_torch_backends()
    os.makedirs(args.out, exist_ok=True)
    stop = os.path.join(args.out, "stop")
    if os.path.exists(stop):                    # from last time
        os.remove(stop)
    env, rl = make(args.task, args.worlds, args.device)
    task = importlib.import_module(TASKS[args.task])
    n = args.iterations or rl.max_iterations
    runner = Runner(env, asdict(rl), args.out, args.device)
    if args.resume:
        infos = runner.load(args.resume)
        if hasattr(task, "keep"):
            task.go_on(env.unwrapped, infos.get("task"))
    t0, first = time.time(), runner.current_learning_iteration
    runner.learn(num_learning_iterations=n, init_at_random_ep_len=True)
    print("%d iterations of %d robots in %.0f min; %s" % (n, args.worlds, (time.time() - t0) / 60, os.path.join(args.out, "policy.onnx")))


if __name__ == "__main__":
    main()
