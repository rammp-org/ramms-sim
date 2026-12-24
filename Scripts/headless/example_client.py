"""Drives RAMMP Gen1 in several headless instances at once, each its own way: the start of a training or data loop.

Start the instances on a RAMMP Gen1 map first (doc/parallel_headless.md), then:

    python Scripts/headless/example_client.py --instances 3

Every instance gets a thread, a Bridge and a wheel torque of its own, and runs the same episode twice: from the robot's
home pose, one second of driving, one of rolling on. The simulation only moves when it is told to, so the two come out
the same, however busy the machine is.
"""
import argparse
import concurrent.futures
import math
import time

from urlab_client import Bridge, port_of

STEPS = 10  # physics steps (2 ms each) per request: the controls change at 50 Hz


def episode(bridge, robot, torque):
    """One episode; where the chair went (m), and its heading (degrees)."""
    bridge.call("reset", seed=0, keyframe_name=robot + "_home")
    for k in range(100):
        # "raw": every actuator is this client's. Those it does not name keep the pose of the keyframe.
        wheels = torque if k < 50 else 0.0
        controls = {"control_mode": "raw", "ctrl_map": {"drive_l": wheels, "drive_r": wheels}}
        state = bridge.call("step", n_steps=STEPS, observations="standard", per_articulation={robot: controls})
    x, y, _, w, qx, qy, qz = state["arts"][robot]["qpos"][:7]
    return x, y, math.degrees(math.atan2(2 * (w * qz + qx * qy), 1 - 2 * (qy * qy + qz * qz)))


def drive(host, port, torque):
    bridge = Bridge(host, port)
    robot = bridge.hello()["articulations"][0]["actor_name"]
    bridge.call("set_mode", mode="direct")
    with bridge.take(robot):
        episode(bridge, robot, torque)  # not counted: the robot may still be starting up
        start = time.monotonic()
        first, second = episode(bridge, robot, torque), episode(bridge, robot, torque)
        rate = 2 * 100 * STEPS / (time.monotonic() - start)
    bridge.call("set_mode", mode="live")  # running by itself again
    bridge.close()
    return first, first == second, rate


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--instances", type=int, default=3, help="how many, from instance 0")
    p.add_argument("--port-base", type=int, default=5559, help="RAMMS_PORT_BASE of the instances")
    args = p.parse_args()
    torques = [10.0 + 5.0 * i for i in range(args.instances)]
    with concurrent.futures.ThreadPoolExecutor(args.instances) as pool:
        runs = [pool.submit(drive, args.host, port_of(i, args.port_base), t) for i, t in enumerate(torques)]
        for i, (run, torque) in enumerate(zip(runs, torques)):
            (x, y, yaw), same, rate = run.result()
            print("instance %d: %4.0f N m a wheel -> x %+.3f m, y %+.3f m, heading %+.1f deg; again: %s; %.0f steps/s"
                  % (i, torque, x, y, yaw, "the same" if same else "DIFFERENT", rate))


if __name__ == "__main__":
    main()
