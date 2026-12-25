#!/usr/bin/env python3
"""Trains a policy for RAMMP Gen1 on the GPU, with mjlab.

    python mujoco/training/train.py arm --out Saved/train/arm [--worlds 8192] [--iterations 3000]
    python mujoco/training/train.py arm --out Saved/train/arm --resume Saved/train/arm/model_2999.pt --iterations 4000

What it writes in OUT, every 100 iterations and at the end: policy.onnx, which runs anywhere, the observations in, the
actions out; and model_N.pt, with all it takes to go on. params/ and git/ say how they were made: the commands, the settings, the
commit and what was changed since. Its progress is there for TensorBoard. A file called stop in OUT ends it at the next save.

The tasks are the modules named after them here: arm_task.py, curb_task.py, drive_task.py. README.md says how to add one.
"""
import argparse
import glob
import importlib
import os
import pathlib
import sys
import time
from dataclasses import asdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
TASKS = sorted(os.path.basename(f)[:-len("_task.py")] for f in glob.glob(os.path.join(HERE, "*_task.py")))


def make(name, worlds, device):
    """The task's environment with that many robots, as the runner takes it, and its learning settings."""
    from mjlab.envs import ManagerBasedRlEnv
    from mjlab.rl import RslRlVecEnvWrapper
    task = importlib.import_module(name + "_task")
    cfg, rl = task.env_cfg(), task.rl_cfg()
    cfg.scene.num_envs, cfg.seed = worlds, rl.seed
    return task, RslRlVecEnvWrapper(ManagerBasedRlEnv(cfg, device=device)), rl


def label(name, env):
    """What goes into a policy's file, so that check_policy knows whose it is: its task, and what it sees in what order."""
    seen = env.observation_manager
    return {"task": name, "sees": ["%s %d" % (t, d[0]) for t, d in zip(seen.active_terms["actor"], seen.group_obs_term_dim["actor"])]}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("task", choices=TASKS)
    ap.add_argument("--out", required=True)
    ap.add_argument("--worlds", type=int, default=8192, help="how many robots at once")
    ap.add_argument("--iterations", type=int, help="how many in all, those before --resume too (default: the task's own)")
    ap.add_argument("--resume", metavar="MODEL.pt", help="go on from this policy")
    ap.add_argument("--device", default="cuda:0")
    args = ap.parse_args()
    if args.resume and not os.path.exists(args.resume):
        ap.error("there is no %s" % args.resume)
    if os.path.exists(os.path.join(args.out, "policy.onnx")) and not args.resume:
        ap.error("%s has a policy already: take another folder, or --resume it" % args.out)
    from mjlab.rl import MjlabOnPolicyRunner
    from mjlab.rl.exporter_utils import attach_metadata_to_onnx
    from mjlab.utils.os import dump_yaml
    from mjlab.utils.torch import configure_torch_backends
    configure_torch_backends()

    class Runner(MjlabOnPolicyRunner):
        """Keeps what the task has to go on with (the curbs its robots have come to) with the policy, and with each save
        pays less for trying things out: nothing at the end, when the policy is to do its best."""

        def save(self, path, infos=None):
            self.alg.entropy_coef = rl.algorithm.entropy_coef * max(0.0, 1 - self.current_learning_iteration / n)
            super().save(path, {**(infos or {}), "task": task.keep(env.unwrapped) if hasattr(task, "keep") else None})
            self.export_policy_to_onnx(args.out)
            attach_metadata_to_onnx(os.path.join(args.out, "policy.onnx"), label(args.task, env.unwrapped))
            if os.path.exists(stop):
                print("stopped at iteration %d" % self.current_learning_iteration)
                raise SystemExit
    stop, made = os.path.join(args.out, "stop"), pathlib.Path(args.out, "params")
    os.makedirs(made, exist_ok=True)
    if os.path.exists(stop):                    # from last time
        os.remove(stop)
    task, env, rl = make(args.task, args.worlds, args.device)
    n = args.iterations or rl.max_iterations
    runner = Runner(env, asdict(rl), args.out, args.device)
    runner.add_git_repo_to_log(__file__)
    dump_yaml(made / "env.yaml", asdict(env.unwrapped.cfg))
    dump_yaml(made / "learning.yaml", asdict(rl))
    with open(made / "commands.txt", "a") as f:
        f.write("%s  %s\n" % (time.strftime("%Y-%m-%d %H:%M"), " ".join(sys.argv)))
    if args.resume:
        infos = runner.load(args.resume)
        if hasattr(task, "keep"):
            task.go_on(env.unwrapped, infos.get("task"))
        runner.current_learning_iteration += 1  # the one it was saved after is done
        if runner.current_learning_iteration >= n:
            ap.error("%s has had %d iterations: give --iterations more than that" % (args.resume, runner.current_learning_iteration))
        print("goes on from iteration %d to %d" % (runner.current_learning_iteration, n))
    t0, first = time.time(), runner.current_learning_iteration
    runner.learn(num_learning_iterations=n - first, init_at_random_ep_len=True)
    print("%d iterations of %d robots in %.0f min; %s" % (n - first, args.worlds, (time.time() - t0) / 60, os.path.join(args.out, "policy.onnx")))


if __name__ == "__main__":
    main()
