#!/usr/bin/env python3
"""How many physics steps a second a scene gives, with many robots at once on the GPU and on every processor thread.

    python mujoco/training/bench.py SCENE.xml [SCENE.xml ...] [--worlds 4096 8192] [--contacts 48] [--rows 256]

Each world starts in the scene's first keyframe with its own random drive torques. --contacts and --rows are what MuJoCo
Warp sets aside for each world; the line says how much of it was used. Needs mujoco and mujoco-warp of the same version.
"""
import argparse
import os
import sys
import time
import warnings

import mujoco
from mujoco import rollout
import numpy as np


def start(path):
    m = mujoco.MjModel.from_xml_path(path)
    d = mujoco.MjData(m)
    if m.nkey:
        mujoco.mj_resetDataKeyframe(m, d, 0)
    commands = d.ctrl.copy()
    for _ in range(500):                                   # settled on its wheels
        mujoco.mj_step(m, d)
    drives = [a for a in range(m.nu) if m.actuator(a).name.endswith(("drive_l", "drive_r"))]

    def random_commands(n):
        c = np.tile(commands, (n, 1))
        c[:, drives] = np.random.default_rng(0).uniform(-20, 20, (n, len(drives)))
        return c
    return m, d, random_commands


def on_gpu(m, d, commands, worlds, contacts, rows, steps=200):
    import warp as wp
    import mujoco_warp as mjw
    model = mjw.put_model(m)
    data = mjw.put_data(m, d, nworld=worlds, nconmax=contacts, njmax=rows)
    data.ctrl.assign(commands(worlds).astype(np.float32))
    mjw.step(model, data)
    with wp.ScopedCapture() as capture:
        mjw.step(model, data)
    for warm in (True, False):
        wp.synchronize()
        t = time.perf_counter()
        for _ in range(steps):
            wp.capture_launch(capture.graph)
        wp.synchronize()
    speed = worlds * steps / (time.perf_counter() - t)
    fine = int(np.isfinite(data.qpos.numpy()).all(axis=1).sum())
    return "%9.0f steps/s, %d worlds on %s; %.1f contacts of %d and at most %d rows of %d each%s" % (
        speed, worlds, wp.get_device(), data.nacon.numpy()[0] / worlds, contacts, data.nefc.numpy().max(), rows,
        "" if fine == worlds else "; %d WORLDS LOST" % (worlds - fine))


def on_cpu(m, d, commands, steps=500, worlds=96):
    kind = mujoco.mjtState.mjSTATE_FULLPHYSICS
    state = np.empty(mujoco.mj_stateSize(m, kind))
    mujoco.mj_getState(m, d, state, kind)
    threads = os.cpu_count()
    ctrl = np.repeat(commands(worlds)[:, None, :], steps, axis=1)
    data = [mujoco.MjData(m) for _ in range(threads)]
    with rollout.Rollout(nthread=threads) as r:
        r.rollout(m, data, np.tile(state, (worlds, 1)), ctrl[:, :50])
        t = time.perf_counter()
        r.rollout(m, data, np.tile(state, (worlds, 1)), ctrl)
    return "%9.0f steps/s, MuJoCo on %d threads" % (worlds * steps / (time.perf_counter() - t), threads)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("scenes", nargs="+")
    ap.add_argument("--worlds", type=int, nargs="+", default=[4096, 8192])
    ap.add_argument("--contacts", type=int, default=48)
    ap.add_argument("--rows", type=int, default=256)
    args = ap.parse_args()
    warnings.filterwarnings("ignore", message="MULTICCD")
    for path in args.scenes:
        m, d, commands = start(path)
        print("%s: %d degrees of freedom, real time is %.0f steps/s" % (path, m.nv, 1 / m.opt.timestep))
        for n in args.worlds:
            try:
                print("  " + on_gpu(m, d, commands, n, args.contacts, args.rows), flush=True)
            except Exception as e:  # out of memory, or no GPU to capture on: the rest is still worth having
                print("  %d worlds: %s: %s" % (n, type(e).__name__, str(e).split("\n")[0][:200]), flush=True)
        print("  " + on_cpu(m, d, commands), flush=True)


if __name__ == "__main__":
    sys.exit(main())
