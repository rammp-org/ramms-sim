"""Many robots' motion in one file, for Unreal to play all at once: ramms.RobotReplay <file> (RammsMujocoSupport, ARammsRobotReplay).

    bodies = Bodies(m, "Robot_")                       # of one robot of a model, by what its names begin with
    frames = []
    while ...:                                         # as often as is to be seen: 30 times a second
        frames.append(bodies.now(d))
    write("crossings.rrpl", bodies.names, 30, [{"label": "12", "poses": np.array(frames), "ground": [ground(corners, -0.2)]}, ...])

Each robot is in its own place, as if alone: Unreal lays them out. All are of one kind, and it looks as the one in the level does.
"""

import json
import struct

import numpy as np


MOST = 2 ** 31 - 1                                # bytes that Unreal reads into one array


class Bodies:
    """The bodies of one robot in a model."""

    def __init__(self, m, prefix):
        self.ids = np.array([b for b in range(1, m.nbody) if m.body(b).name.startswith(prefix)])
        self.names = [m.body(int(b)).name[len(prefix):] for b in self.ids]
        if not self.names:
            raise ValueError("no body of the model begins with %s" % prefix)

    def now(self, d):
        """Where they are: x y z (m) and w x y z of each."""
        return np.concatenate([d.xpos[self.ids], d.xquat[self.ids]], axis=1).astype(np.float32)


def ground(top, bottom, color=(0.5, 0.5, 0.5)):
    """A piece of ground to draw under a robot: the corners of its flat top (x y z in m, any convex outline, counterclockwise from above),
    how far down its sides go (z), and its color (0 to 1)."""
    return {"top": [[round(float(x), 5) for x in corner] for corner in top], "bottom": round(float(bottom), 5), "color": list(color)}


def write(path, bodies, fps, robots):
    """robots: a dict each, with poses (frames x bodies x 7), and if it has them a label and its ground."""
    header = {"bodies": list(bodies), "fps": fps, "robots": []}
    for k, robot in enumerate(robots):
        if robot["poses"].ndim != 3 or robot["poses"].shape[1:] != (len(header["bodies"]), 7) or not np.isfinite(robot["poses"]).all():
            raise ValueError("robot %d: poses are frames x %d bodies x 7 numbers" % (k, len(header["bodies"])))
        header["robots"].append(dict({x: robot[x] for x in ("label", "ground") if x in robot}, frames=len(robot["poses"])))
    text = json.dumps(header, ensure_ascii=False).encode()
    size = 12 + len(text) + sum(4 * robot["poses"].size for robot in robots)
    if size > MOST:
        raise ValueError("%.1f GB of motion: Unreal reads no more than 2 at once, which is about %d of these %d robots" % (size / 1e9, len(robots) * MOST // size, len(robots)))
    with open(path, "wb") as f:
        f.write(b"RRPL" + struct.pack("<II", 1, len(text)) + text)
        for robot in robots:
            f.write(np.ascontiguousarray(robot["poses"], "<f4").tobytes())


def read(path):
    """What write() wrote: (bodies, fps, robots)."""
    with open(path, "rb") as f:
        data = f.read()
    version, length = struct.unpack("<II", data[4:12])
    if data[:4] != b"RRPL" or version != 1:
        raise ValueError("%s is not a robot recording" % path)
    header = json.loads(data[12:12 + length])
    numbers, at, robots = np.frombuffer(data, "<f4", offset=12 + length), 0, []
    for robot in header["robots"]:
        n = robot["frames"] * len(header["bodies"]) * 7
        robots.append(dict(robot, poses=numbers[at:at + n].reshape(robot["frames"], -1, 7)))
        at += n
    if at != len(numbers):
        raise ValueError("%s is cut short" % path)
    return header["bodies"], header["fps"], robots
