"""A crossing of `--planner simulated` drawn in a running Unreal as it goes. The robot is simulated here; Unreal is sent where its joints are
(URLab's puppet mode) and draws them, with its lights, cameras and materials, at the pace of the clock.

    python Scripts/curb_bench/curb_bench.py show Saved/CurbBench/now 1234 --scene Saved/RobotHost/<robot> --unreal

Unreal is an editor playing the flat curb map (/Game/Maps/Curb/Map_Curb_S0_URL) with the same robot. The sidewalk is drawn as high as
the crossing's curb, and a curb off square is the robot coming at it askew. Sloped surfaces are not drawn so.

Needs pyzmq and msgpack besides.
"""

import math
import os
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.abspath(os.path.join(HERE, ".."))

# In the editor: the sidewalk's box as high as the curb is. (URLab puts the box where the physics has it every frame, but leaves its scale.)
SIDEWALK = """
import unreal
w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_game_world()
for a in unreal.GameplayStatics.get_all_actors_of_class(w, unreal.StaticMeshActor):
    if a.get_actor_label() == "Curb_Sidewalk":
        k = a.get_actor_scale3d()
        a.set_actor_scale3d(unreal.Vector(k.x, k.y, %s))
        print("sidewalk was", k.z)
"""


def play(path, speed=1.0):
    """A recording of many robots (recording.py) played in the running Unreal."""
    import subprocess
    code = """
import unreal
w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_game_world()
if w is None:
    raise RuntimeError("nothing is playing: play a level with this robot first")
replay = unreal.RammsRobotReplay.play_file(w, %r, %r)
print("replay of %%d robots" %% replay.get_robot_count() if replay else "no replay: its log says why (LogRammsRobotReplay)")
""" % (path.replace("\\", "/"), speed)
    done = subprocess.run([sys.executable, os.path.join(SCRIPTS, "editor_remote_exec.py"), "--code", "exec(%r)" % code], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if "replay of" not in done.stdout:
        raise SystemExit("Unreal does not play it: %s" % done.stdout.strip()[-600:])
    print("Unreal plays it (ramms.RobotReplay.Speed, .Time, .Stop)")


class Window:
    """Unreal's view of a scenario: called with (robot, model, data) as watch of simulated.crossing."""

    def __init__(self, s, m, prefix, host="127.0.0.1", port=None, speed=1.0):
        import mujoco
        import numpy as np
        for folder in ("headless", "curb_maps"):
            sys.path.insert(0, os.path.join(SCRIPTS, folder))
        import curb_terrain as ct
        from export_scene import export
        from urlab_client import Bridge, port_of
        if any(s.get(k) for k in ("near_rise", "near_side", "far_rise", "far_side")):
            print("Unreal's curb is a level one: this crossing's slopes are not drawn")
        self.speed, self.began = speed, None
        self.bridge = Bridge(host, port or port_of(0))
        with tempfile.TemporaryDirectory() as there:  # its model as text: a compiled one opens in no other version of MuJoCo
            live = mujoco.MjModel.from_xml_path(export(self.bridge, there))
        hello = self.bridge.hello()
        # Each joint of the robot here, where Unreal's model has it.
        mine = [m.joint(j).name[len(prefix):] for j in range(m.njnt)]
        named = {live.joint(j).name: j for j in range(live.njnt)}
        prefixes = [a["prefix"].rstrip("_") + "_" for a in hello["articulations"]]
        theirs = next((p for p in prefixes if all(p + name in named for name in mine)), None)
        if theirs is None:
            raise SystemExit("Unreal is not playing with this robot: it has %s" % (", ".join(prefixes) or "none"))
        self.q0, self.nv, self.q, self.v = live.qpos0.copy(), live.nv, [], []
        for j in range(m.njnt):
            to = named[theirs + mine[j]]
            nq, nv = {0: (7, 6), 1: (4, 3)}.get(m.jnt_type[j], (1, 1))
            self.q += [(live.jnt_qposadr[to] + k, m.jnt_qposadr[j] + k) for k in range(nq)]
            self.v += [(live.jnt_dofadr[to] + k, m.jnt_dofadr[j] + k) for k in range(nv)]
            if m.jnt_type[j] == mujoco.mjtJoint.mjJNT_FREE:
                self.free = live.jnt_qposadr[to], live.jnt_dofadr[to]
        self.q, self.v = np.array(self.q), np.array(self.v)
        # The scenario's edge, laid on the map's: its near one for a climb, its far one for a descent.
        L, up, high = ct.Layout(ct.BY_ID["S0"]), s["step"] > 0, abs(s["step"])
        at, a = ct.E0 if up else L.e1, math.radians(s.get("approach", 0.0))
        road = L.surface_z(ct.E0[0] - 10, ct.E0[1])
        self.at = np.array([at[0], -at[1], road + (0.0 if up else high)]) / 100
        self.turn = np.array([math.cos(a / 2), 0.0, 0.0, math.sin(a / 2)])       # the edge's normal is turned -a here, and not there
        self.was = self.sidewalk("2.0 * (%f - a.get_actor_location().z) / 100.0" % (road + high))
        self.bridge.call("set_mode", mode="puppet")

    def sidewalk(self, scale):
        """Its box's height set, as a scale: what it was."""
        import re
        import subprocess
        done = subprocess.run([sys.executable, os.path.join(SCRIPTS, "editor_remote_exec.py"), "--code", "exec(%r)" % (SIDEWALK % scale)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        was = re.search(r"sidewalk was ([\d.]+)", done.stdout)
        if not was:
            print("the sidewalk is not as high as the curb: Unreal said %s" % done.stdout.strip()[-300:])
        return was and was.group(1)

    def __call__(self, robot, m, d):
        import mujoco
        import numpy as np
        qpos, qvel = self.q0.copy(), np.zeros(self.nv)
        qpos[self.q[:, 0]], qvel[self.v[:, 0]] = d.qpos[self.q[:, 1]], d.qvel[self.v[:, 1]]
        q, v = self.free
        place, way, moving = np.zeros(3), np.zeros(4), np.zeros(3)
        mujoco.mju_rotVecQuat(place, qpos[q:q + 3], self.turn)
        mujoco.mju_mulQuat(way, self.turn, qpos[q + 3:q + 7])
        mujoco.mju_rotVecQuat(moving, qvel[v:v + 3], self.turn)
        qpos[q:q + 3], qpos[q + 3:q + 7], qvel[v:v + 3] = self.at + place, way, moving
        if self.began is None:
            self.began = time.time() - d.time / self.speed
        time.sleep(max(0.0, self.began + d.time / self.speed - time.time()))
        self.bridge.call("step", n_steps=1, time=float(d.time), qpos=qpos.tolist(), qvel=qvel.tolist(), observations="minimal")

    def close(self):
        """Unreal's robot is its own again, and its sidewalk as it was, however the crossing ended."""
        if self.was:
            self.sidewalk(self.was)
        self.bridge.call("set_mode", mode="live")
        self.bridge.close()
