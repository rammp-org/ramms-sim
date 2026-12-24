"""A small client for one RAMMS instance's URLab bridge: the step server's requests, over ZMQ and msgpack.

    from urlab_client import Bridge, port_of

    bridge = Bridge("127.0.0.1", port_of(instance=1))
    hello = bridge.hello(timeout_s=120)              # waits for the instance and its compiled model
    robot = hello["articulations"][0]["actor_name"]
    bridge.call("set_mode", mode="direct")           # from here on, the simulation moves only when told to
    with bridge.take(robot):                         # this client's controls, not RAMMS's, until the block ends
        bridge.call("reset", seed=0, keyframe_name=robot + "_home")
        state = bridge.call("step", n_steps=10, observations="standard",
                            per_articulation={robot: {"control_mode": "raw", "ctrl_map": {"drive_l": 10.0}}})

One Bridge per thread: a ZMQ socket is not shared between them. example_client.py drives several instances with it,
and urlab_smoke.py checks them. URLab-Sim/urlab_bridge is the full client, with a gymnasium environment.

Needs pyzmq and msgpack.
"""
import contextlib
import time

import msgpack
import zmq

PORT_BASE = 5559  # RAMMS_PORT_BASE
PORT_STRIDE = 20  # run_headless.sh, run_headless.ps1


def port_of(instance, port_base=PORT_BASE):
    """The step server's port of an instance started by run_headless.sh or run_headless.ps1."""
    return port_base + PORT_STRIDE * instance


class Bridge:
    """Requests to one instance's step server. An error reply raises RuntimeError, a missing one TimeoutError."""

    def __init__(self, host, port, timeout_s=30.0):
        self.url = "tcp://%s:%d" % (host, port)
        self.timeout_ms = int(timeout_s * 1000)
        self.sock = None
        self.session = None

    def _open(self):
        self.close()
        self.sock = zmq.Context.instance().socket(zmq.REQ)
        self.sock.setsockopt(zmq.LINGER, 0)
        self.sock.connect(self.url)

    def close(self):
        if self.sock is not None:
            self.sock.close(linger=0)
            self.sock = None

    def call(self, op, timeout_ms=None, **fields):
        """Send one request and return its reply."""
        if self.sock is None:
            self._open()
        msg = {"op": op}
        if self.session is not None and op not in ("hello", "meta"):
            msg["session_id"] = self.session
        msg.update(fields)
        self.sock.send(msgpack.packb(msg, use_bin_type=True))
        if not self.sock.poll(timeout_ms if timeout_ms is not None else self.timeout_ms):
            self._open()  # a REQ socket cannot send again until it is answered
            raise TimeoutError("%s: no reply to %s" % (self.url, op))
        reply = msgpack.unpackb(self.sock.recv(), raw=False, strict_map_key=False)
        if reply.get("op") == "error":
            raise RuntimeError("%s: %s (%s)" % (op, reply.get("code"), reply.get("message")))
        return reply

    def hello(self, timeout_s=120.0):
        """The handshake, retried until the instance answers with a compiled model or the time is up."""
        deadline = time.monotonic() + timeout_s
        last = "nothing answered"
        while time.monotonic() < deadline:
            try:
                reply = self.call("hello", timeout_ms=3000, observations="standard")
                # A manager registers before its model is compiled, so wait for the model as well.
                if reply.get("manager_present", True) and ("mjb" in reply or "mjb_base64" in reply):
                    self.session = reply.get("session_id")
                    return reply
                last = ("the simulation is up, but its model is not compiled yet"
                        if reply.get("manager_present", True) else
                        "the bridge answered, but this map has no URLab simulation running")
            except (TimeoutError, RuntimeError) as e:
                last = str(e)
            time.sleep(1.0)
        raise TimeoutError("%s: no simulation within %.0f s (last: %s)" % (self.url, timeout_s, last))

    @contextlib.contextmanager
    def take(self, robot, force=False):
        """This client's controls drive the robot inside the block. RAMMS's own controllers get it back at the end,
        also when the block fails: a robot left claimed refuses the next client. `force` takes it all the same, from
        a client that died before it could hand the robot back (or from one that is still there)."""
        self.call("claim_control", articulation=robot, force=force)
        try:
            self.call("set_control_source", articulation=robot, source="zmq")
            yield
        finally:
            with contextlib.suppress(TimeoutError, RuntimeError):  # (the instance may be what failed)
                self.call("set_control_source", articulation=robot, source="ui")
                self.call("release_control", articulation=robot)
