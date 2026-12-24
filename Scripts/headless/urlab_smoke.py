"""Smoke-test one running RAMMS instance through its URLab bridge.

The checks Phase 1 of doc/PARALLEL_SIM_PLAN.md asks of a headless instance, from the outside, the way a training client
sees it:

  1. the handshake (`hello`) answers, from a live manager, with a compiled model this machine's MuJoCo loads (checked
     only when this machine's mujoco is the version the instance reports: pip has no 3.11.1, URLab's);
  2. Direct stepping: after `set_mode direct` and `reset`, each `step` advances `time` by n_steps x timestep, and every
     state number that comes back is finite;
  3. having claimed the robot, the controls it sends are the ones the robot runs with (not with --observe);
  4. after one warm-up episode, two episodes with the same seed and steps end in the same state (Direct mode is
     repeatable). `warmup_max_diff` in the result says how far the warm-up episode was from them;
  5. with --cameras, one more step that renders and waits for every camera returns image bytes from each.

    python Scripts/headless/urlab_smoke.py [--host 127.0.0.1] [--port PORT | --instance N [--port-base 5559]]
        [--steps 200] [--chunk 10] [--seed 0] [--timeout 120] [--keyframe NAME] [--observe] [--save-mjb PATH]
        [--save-state PATH] [--cameras] [--json PATH]

`--instance N` takes the port run_headless.sh gives instance N: port-base + 20 x N. The bridge is retried until
`--timeout` runs out, so this can be started together with the instance. Needs pyzmq, msgpack, numpy and mujoco
(ideally the version the instance reports). Exit status 0 when every check passed.
"""
import argparse
import json
import math
import os
import sys
import tempfile
import time

import msgpack
import numpy as np
import zmq

PORT_STRIDE = 20  # run_headless.sh / run_headless.ps1


class Bridge:
    """A REQ socket to the step server, recreated after a timeout (a REQ socket cannot send twice in a row)."""

    def __init__(self, host, port, timeout_s):
        self.url = "tcp://%s:%d" % (host, port)
        self.timeout_ms = int(timeout_s * 1000)
        self.ctx = zmq.Context.instance()
        self.sock = None
        self.session = None

    def _open(self):
        if self.sock is not None:
            self.sock.close(linger=0)
        self.sock = self.ctx.socket(zmq.REQ)
        self.sock.setsockopt(zmq.LINGER, 0)
        self.sock.connect(self.url)

    def call(self, op, timeout_ms=None, **fields):
        if self.sock is None:
            self._open()
        msg = {"op": op}
        if self.session is not None and op not in ("hello", "meta"):
            msg["session_id"] = self.session
        msg.update(fields)
        self.sock.send(msgpack.packb(msg, use_bin_type=True))
        if not self.sock.poll(timeout_ms if timeout_ms is not None else self.timeout_ms):
            self._open()
            raise TimeoutError("%s: no reply to %s" % (self.url, op))
        reply = msgpack.unpackb(self.sock.recv(), raw=False, strict_map_key=False)
        if reply.get("op") == "error":
            raise RuntimeError("%s: %s (%s)" % (op, reply.get("code"), reply.get("message")))
        return reply

    def hello(self, deadline):
        """Retry hello until a live manager answers or the deadline passes."""
        last = None
        while time.monotonic() < deadline:
            try:
                reply = self.call("hello", timeout_ms=3000, observations="standard")
                # A manager registers before its model is compiled, so wait for the model as well.
                if reply.get("manager_present", True) and ("mjb" in reply or "mjb_base64" in reply):
                    self.session = reply.get("session_id")
                    return reply
                last = ("the simulation is up, but its model is not compiled yet"
                        if reply.get("manager_present", True) else
                        "the bridge answered, but no simulation is running yet")
            except (TimeoutError, RuntimeError) as e:
                last = str(e)
            time.sleep(1.0)
        raise TimeoutError("no live handshake before the timeout (last: %s)" % last)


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


def run(args):
    port = args.port if args.port is not None else args.port_base + PORT_STRIDE * args.instance
    bridge = Bridge(args.host, port, args.rpc_timeout)
    result = {"url": bridge.url, "checks": {}, "ok": False}
    checks = result["checks"]

    t0 = time.monotonic()
    hello = bridge.hello(t0 + args.timeout)
    result["handshake_s"] = round(time.monotonic() - t0, 1)
    result["urlab_version"] = hello.get("urlab_version")
    result["mujoco_version"] = hello.get("mujoco_version")
    result["articulations"] = [a.get("name") if isinstance(a, dict) else a for a in hello.get("articulations", [])]
    checks["handshake"] = True

    mjb = hello.get("mjb")
    if isinstance(mjb, str):  # JSON clients get base64; msgpack ones get bin
        import base64
        mjb = base64.b64decode(hello.get("mjb_base64", mjb))
    result["mjb_bytes"] = len(mjb or b"")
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

    # Take the robot, as a training client does: claim it, then make this client's controls the ones that count.
    # Straight away, while the robot may still be starting up: it has to stay taken. control_mode "raw" gives this
    # client every actuator; without it an arm's controller goes on driving the arm's. (Actuator k is sent
    # 0.01 x (k + 1): small, and told apart from anything the robot's own controllers would command.)
    robots = {}
    if not args.observe:
        first = bridge.call("step", n_steps=1, observations="standard", include_cameras=False)
        for name, state in (first.get("arts") or {}).items():
            bridge.call("claim_control", articulation=name)
            bridge.call("set_control_source", articulation=name, source="zmq")
            robots[name] = {"control_mode": "raw", "ctrl": [0.01 * (k + 1) for k in range(len(state.get("ctrl") or []))]}
    controls = {"per_articulation": robots} if robots else {}
    keyframe = {}

    def episode():
        reply = bridge.call("reset", seed=args.seed, **keyframe)
        start = float(reply.get("time", 0.0))
        steps_ok, finite = True, True
        t = start
        # Each chunk advances the clock by chunk x timestep; with no model to read the timestep from, by as
        # much as the first chunk did.
        expected = args.chunk * timestep if timestep is not None else None
        for _ in range(max(1, args.steps // args.chunk)):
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
                         "steps_per_s": round(args.steps / wall, 1) if wall > 0 else None}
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
        # rather than as a frame that has not arrived yet.
        reply = bridge.call("step", timeout_ms=max(bridge.timeout_ms, 60000), n_steps=1, observations="minimal",
                            include_cameras=True, wait_cameras=True, render="sync", camera_timeout_ms=20000)
        cams = reply.get("cameras") or {}
        sizes = {name: sum(len(v) for v in blobs(frame)) for name, frame in cams.items()}
        result["cameras"] = sizes
        checks["camera_frames"] = bool(sizes) and all(n > 0 for n in sizes.values())

    for name in robots:
        bridge.call("set_control_source", articulation=name, source="ui")
        bridge.call("release_control", articulation=name)

    result["ok"] = all(checks.values())
    return result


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
    p.add_argument("--instance", type=int, default=0)
    p.add_argument("--port-base", type=int, default=int(os.environ.get("RAMMS_PORT_BASE", "5559")))
    p.add_argument("--steps", type=int, default=200)
    p.add_argument("--chunk", type=int, default=10)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--timeout", type=float, default=120.0, help="seconds to wait for the instance's handshake")
    p.add_argument("--rpc-timeout", type=float, default=30.0, help="seconds to wait for each reply")
    p.add_argument("--observe", action="store_true",
                   help="only step and watch: the robot's own controllers keep it. They run on the instance's frames, "
                        "not on physics steps, so an episode need not repeat")
    p.add_argument("--keyframe", default=None,
                   help="reset to this keyframe of the robot (e.g. home). A plain reset gives MuJoCo's default pose: "
                        "every joint at zero and the base where the map placed it")
    p.add_argument("--save-mjb", default=None, help="write the handshake's compiled model here")
    p.add_argument("--save-state", default=None,
                   help="write the first episode's final state (JSON), to compare runs or machines")
    p.add_argument("--cameras", action="store_true", help="also check that every camera renders a frame")
    p.add_argument("--json", default=None, help="write the result here as JSON")
    args = p.parse_args()
    try:
        result = run(args)
    except Exception as e:
        result = {"ok": False, "error": "%s: %s" % (type(e).__name__, e)}
    text = json.dumps(result, indent=2)
    print(text)
    if args.json:
        with open(args.json, "w") as f:
            f.write(text + "\n")
    sys.exit(0 if result.get("ok") else 1)


if __name__ == "__main__":
    main()
