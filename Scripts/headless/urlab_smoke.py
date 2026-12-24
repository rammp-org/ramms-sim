"""Checks running RAMMS instances through their URLab bridges, from the outside, the way a training client sees them.

  1. the handshake (`hello`) answers, from a live manager, with a compiled model that this machine's MuJoCo loads
     (checked only when its version is the instance's: pip has no 3.11.1, URLab's);
  2. Direct stepping: after `set_mode direct` and `reset`, each `step` advances `time` by n_steps x timestep, and every
     state number that comes back is finite;
  3. having claimed the robots, the controls it sends are the ones they run with (not with --observe);
  4. after one warm-up episode, two episodes with the same seed and steps end in the same state (Direct mode is
     repeatable). `warmup_max_diff` in the result says how far the warm-up episode was from them;
  5. with --cameras, one more step that renders and waits for every camera returns image bytes from each;
  6. running by itself again (`set_mode live`), it publishes its state stream, on the port after the step server's.
     (Not in Direct mode: there the state is in the replies.)

Afterwards each instance is as it was found: in the same mode, its robots its own again.

    python Scripts/headless/urlab_smoke.py                    instance 0: the whole result, as JSON
    python Scripts/headless/urlab_smoke.py --instance 2       the third one
    python Scripts/headless/urlab_smoke.py --instances 3      0, 1 and 2 at once: a line for each

An instance is retried until `--timeout` runs out, so this can be started together with it. Exit status 0 when every
check of every instance passed. Needs pyzmq, msgpack and numpy, and mujoco for the model check.
"""
import argparse
import base64
import concurrent.futures
import contextlib
import hashlib
import json
import math
import os
import sys
import tempfile
import time

import numpy as np
import zmq

from urlab_client import PORT_BASE, Bridge, port_of


def numbers(value):
    """Every number in a reply's state blocks, flattened."""
    if isinstance(value, bool):
        return
    if isinstance(value, (int, float)):
        yield float(value)
    elif isinstance(value, dict):
        for v in value.values():
            yield from numbers(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from numbers(v)


def labelled(reply):
    """The state a step reply reports, as (label, number) pairs: every articulation and scene body, in key order."""
    for block in ("arts", "scene"):
        for name in sorted(reply.get(block) or {}):
            for key in sorted(reply[block][name]):
                for index, number in enumerate(numbers(reply[block][name][key])):
                    yield "%s/%s/%s[%d]" % (block, name, key, index), number


def signature(reply):
    """The same numbers as an array."""
    return np.array([number for _, number in labelled(reply)], dtype=np.float64)


def worst_differences(a, b, count=5):
    """The state values that differ most between two replies, largest first."""
    second = dict(labelled(b))
    rows = [(abs(x - second[k]), k, x, second[k]) for k, x in labelled(a) if k in second and x != second[k]]
    rows.sort(reverse=True)
    return {"differing": len(rows), "worst": [{"value": k, "first": x, "second": y} for _, k, x, y in rows[:count]]}


def check(args, port):
    """Every check of one instance, as a result to print; what went wrong, if it could not be checked at all."""
    bridge = Bridge(args.host, port, args.rpc_timeout)
    result = {"url": bridge.url, "checks": {}, "ok": False}
    try:
        with contextlib.ExitStack() as cleanup:  # (the robots handed back, whatever happens)
            cleanup.callback(bridge.close)
            run_checks(args, port, bridge, result, cleanup)
        result["ok"] = all(result["checks"].values())
    except Exception as e:
        result["error"] = "%s: %s" % (type(e).__name__, e)
    return result


def run_checks(args, port, bridge, result, cleanup):
    checks = result["checks"]

    t0 = time.monotonic()
    hello = bridge.hello(args.timeout)
    result["handshake_s"] = round(time.monotonic() - t0, 1)
    result["urlab_version"] = hello.get("urlab_version")
    result["mujoco_version"] = hello.get("mujoco_version")
    result["articulations"] = [a.get("actor_name") for a in hello.get("articulations", [])]
    checks["handshake"] = True

    mjb = hello["mjb"] if isinstance(hello.get("mjb"), bytes) else base64.b64decode(hello["mjb_base64"])
    result["mjb_bytes"] = len(mjb)
    if args.save_mjb:
        with open(args.save_mjb, "wb") as f:
            f.write(mjb)
    try:
        import mujoco
        with tempfile.NamedTemporaryFile(suffix=".mjb", delete=False) as f:
            f.write(mjb)
        try:
            model = mujoco.MjModel.from_binary_path(f.name)
        finally:
            os.unlink(f.name)
        result["model"] = {"nq": model.nq, "nv": model.nv, "nu": model.nu, "nbody": model.nbody,
                           "ngeom": model.ngeom, "nmesh": model.nmesh, "timestep": model.opt.timestep}
        result["local_mujoco"] = mujoco.__version__
        timestep = model.opt.timestep
        checks["model_loads"] = True
    except ImportError:
        result["model_check"] = "skipped: no mujoco Python package here"
        timestep = None
    except Exception as e:
        # A local mujoco that is not the simulator's own version cannot read its model at all, which says
        # nothing about the model: the check counts only when the versions match.
        local = getattr(sys.modules.get("mujoco"), "__version__", None)
        result["model_error"] = str(e)
        result["local_mujoco"] = local
        if local is not None and local != hello.get("mujoco_version"):
            result["model_check"] = "skipped: local mujoco %s, simulator %s" % (local, hello.get("mujoco_version"))
        else:
            checks["model_loads"] = False
        timestep = None

    mode = bridge.call("set_mode", mode="direct")
    checks["direct_mode"] = mode.get("current_mode") == "direct"
    cleanup.callback(set_mode_back, bridge, mode.get("previous_mode") or "live")

    # Take the robots, as a training client does: claim each, then make this client's controls the ones that count.
    # Straight away, while the robot may still be starting up: it has to stay taken. control_mode "raw" gives this
    # client every actuator; without it an arm's controller goes on driving the arm's. (Actuator k is sent
    # 0.01 x (k + 1): small, and told apart from anything the robot's own controllers would command.)
    robots = {}
    if not args.observe:
        first = bridge.call("step", n_steps=1, observations="standard", include_cameras=False)
        for name, state in (first.get("arts") or {}).items():
            cleanup.enter_context(bridge.take(name, force=args.force))
            robots[name] = {"control_mode": "raw", "ctrl": [0.01 * (k + 1) for k in range(len(state.get("ctrl") or []))]}
    controls = {"per_articulation": robots} if robots else {}
    chunks = max(1, args.steps // args.chunk)
    keyframe = {}

    def episode():
        reply = bridge.call("reset", seed=args.seed, **keyframe)
        start = float(reply.get("time", 0.0))
        steps_ok, finite = True, True
        t = start
        # Each chunk advances the clock by chunk x timestep; with no model to read the timestep from, by as
        # much as the first chunk did.
        expected = args.chunk * timestep if timestep is not None else None
        for _ in range(chunks):
            reply = bridge.call("step", n_steps=args.chunk, observations="standard", include_cameras=False, **controls)
            now = float(reply.get("time", float("nan")))
            if expected is None:
                expected = now - t
            if not (expected > 0 and math.isclose(now - t, expected, rel_tol=1e-6, abs_tol=1e-9)):
                steps_ok = False
            t = now
            sig = signature(reply)
            if sig.size and not np.all(np.isfinite(sig)):
                finite = False
        return start, t, steps_ok, finite, signature(reply), reply

    # One episode that does not count: the bridge answers as soon as the scene has compiled, while the robot is
    # still being set up on the game thread, so the first one can have another history than the rest.
    *_, warmup = episode()
    if args.keyframe:
        # Named in the compiled scene with its articulation's prefix.
        keyframe["keyframe_name"] = "%s_%s" % (sorted(warmup["arts"])[0], args.keyframe)
        *_, warmup = episode()
        result["keyframe"] = keyframe["keyframe_name"]

    t_wall = time.monotonic()
    start, end, steps_ok, finite, sig1, last = episode()
    wall = time.monotonic() - t_wall
    result["episode"] = {"start_time": start, "end_time": end, "state_numbers": int(sig1.size),
                         "steps_per_s": round(chunks * args.chunk / wall, 1) if wall > 0 else None}
    result["final_state"] = hashlib.sha256(sig1.tobytes()).hexdigest()[:12]
    checks["time_advances"] = steps_ok and end > start
    checks["state_finite"] = finite and sig1.size > 0

    if args.save_state:
        with open(args.save_state, "w") as f:
            json.dump({"time": end, "arts": last.get("arts"), "scene": last.get("scene")}, f, default=float)

    _, _, _, _, sig2, last2 = episode()
    same = sig1.shape == sig2.shape and np.array_equal(sig1, sig2)
    sig0 = signature(warmup)
    result["warmup_max_diff"] = float(np.max(np.abs(sig0 - sig1))) if sig0.shape == sig1.shape and sig0.size else None
    result["repeat_max_diff"] = float(np.max(np.abs(sig1 - sig2))) if sig1.shape == sig2.shape and sig1.size else None
    checks["repeatable"] = bool(same)
    if robots:
        wrong = {"%s[%d]" % (name, k): got for reply in (last, last2) for name, sent in robots.items()
                 for k, (got, want) in enumerate(zip(reply["arts"][name]["ctrl"], sent["ctrl"]))
                 if not math.isclose(got, want, rel_tol=1e-6)}
        checks["controls_arrive"] = not wrong
        if wrong:
            result["controls_not_as_sent"] = wrong
    if not same:
        result["repeat_differences"] = worst_differences(last, last2)

    if args.cameras:
        # Rendered for this step and waited for on the instance, so a camera that renders nothing shows up here
        # rather than as a frame that has not arrived yet. (The first frame after a launch waits for the shaders.)
        wait_ms = max(bridge.timeout_ms, 60000)
        reply = bridge.call("step", timeout_ms=wait_ms + 10000, n_steps=1, observations="minimal",
                            include_cameras=True, wait_cameras=True, render="sync", camera_timeout_ms=wait_ms)
        cams = reply.get("cameras") or {}
        sizes = {name: sum(len(v) for v in blobs(frame)) for name, frame in cams.items()}
        result["cameras"] = sizes
        checks["camera_frames"] = bool(sizes) and all(n > 0 for n in sizes.values())

    bridge.call("set_mode", mode="live")
    stream = zmq.Context.instance().socket(zmq.SUB)
    cleanup.callback(stream.close, linger=0)
    stream.setsockopt(zmq.SUBSCRIBE, b"state/")
    stream.connect("tcp://%s:%d" % (args.host, port + 1))
    checks["state_stream"] = bool(stream.poll(bridge.timeout_ms))


def set_mode_back(bridge, mode):
    with contextlib.suppress(TimeoutError, RuntimeError):  # (the instance may be what failed)
        bridge.call("set_mode", mode=mode)


def blobs(value):
    """Every bytes value in a reply block: the image data, however the frame lays it out."""
    if isinstance(value, (bytes, bytearray)):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from blobs(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from blobs(v)


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=None, help="the step server's port (default: from --instance)")
    p.add_argument("--instance", type=int, default=0, help="the one to check, or with --instances the first")
    p.add_argument("--instances", type=int, default=None, metavar="N", help="check N at once, a line for each")
    p.add_argument("--port-base", type=int, default=int(os.environ.get("RAMMS_PORT_BASE", PORT_BASE)))
    p.add_argument("--steps", type=int, default=200)
    p.add_argument("--chunk", type=int, default=10)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--timeout", type=float, default=120.0, help="seconds to wait for an instance's handshake")
    p.add_argument("--rpc-timeout", type=float, default=30.0, help="seconds to wait for each reply")
    p.add_argument("--observe", action="store_true",
                   help="only step and watch: the robot's own controllers keep it. They run on the instance's frames, "
                        "not on physics steps, so an episode need not repeat")
    p.add_argument("--force", action="store_true",
                   help="take the robots even from another client: one that died, say, and left them claimed")
    p.add_argument("--keyframe", default=None,
                   help="reset to this keyframe of the robot (e.g. home). A plain reset gives MuJoCo's default pose: "
                        "every joint at zero and the base where the map placed it")
    p.add_argument("--save-mjb", default=None, help="write the handshake's compiled model here (one instance)")
    p.add_argument("--save-state", default=None,
                   help="write the first episode's final state here as JSON (one instance)")
    p.add_argument("--cameras", action="store_true", help="also check that every camera renders a frame")
    p.add_argument("--json", default=None, help="write the result here as JSON")
    args = p.parse_args()

    if args.instances is None:
        result = check(args, args.port if args.port is not None else port_of(args.instance, args.port_base))
        print(json.dumps(result, indent=2))
    else:
        if args.port is not None or args.save_mjb or args.save_state or args.instances < 1:
            p.error("--instances takes N of 1 or more, and not --port, --save-mjb or --save-state")
        numbers_ = range(args.instance, args.instance + args.instances)
        with concurrent.futures.ThreadPoolExecutor(args.instances) as pool:
            results = list(pool.map(lambda i: check(args, port_of(i, args.port_base)), numbers_))
        for i, r in zip(numbers_, results):
            failed = [name for name, passed in r["checks"].items() if not passed]
            print("instance %d  %s  %s" % (i, r["url"], "ok, %.0f steps/s, final state %s" % (
                r["episode"]["steps_per_s"], r["final_state"]) if r["ok"] else
                "FAILED: " + (r.get("error") or ", ".join(failed))))
        passed = sum(r["ok"] for r in results)
        print("%d of %d ok" % (passed, len(results)))
        result = {"ok": passed == len(results), "instances": results}
    if args.json:
        with open(args.json, "w") as f:
            f.write(json.dumps(result, indent=2) + "\n")
    sys.exit(0 if result["ok"] else 1)


if __name__ == "__main__":
    main()
