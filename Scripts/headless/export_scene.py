"""Save a running map's MuJoCo scene as one model file, with the files it needs beside it.

    python Scripts/headless/export_scene.py OUT_DIR [--host 127.0.0.1] [--port 5559 | --instance N]

The map runs in a headless instance (Scripts/run_headless.ps1, run_headless.sh) or in the editor's Play. What is saved is
what URLab compiled for it, robot, props and options, as OUT_DIR/scene.xml, not what RAMMS has changed in it since
(brakes, limits): open it with the mujoco package on any machine, no Unreal needed. mujoco/training/training_model.py
makes a training model of it. An instance has one client at a time: exporting ends another one's session.

Needs mujoco (3.11, RAMMS's own version), pyzmq and msgpack.
"""
import argparse
import os
import shutil
import sys
import tempfile

import mujoco

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from urlab_client import Bridge, port_of  # noqa: E402


def different(m, other, what):
    """Raises if m is not the model other is, by its sizes and its bodies' masses."""
    for size in ("nq", "nv", "nu", "nbody", "ngeom", "neq"):
        if getattr(m, size) != getattr(other, size):
            raise RuntimeError("the scene saved is not %s: %s is %d, not %d" % (what, size, getattr(m, size), getattr(other, size)))
    if abs(m.body_mass - other.body_mass).max() > 1e-4 * other.body_mass.max():
        raise RuntimeError("the scene saved is not %s: its masses differ" % what)


def export(bridge, out):
    """Writes the scene into out and returns the path of its model file."""
    bridge.hello()
    reply = bridge.call("hello", timeout_ms=90000, observations="standard", include_assets=True)
    if "mjcf_compiled" not in reply:
        raise RuntimeError("the instance sent no scene; its log says why (BuildHandshake)")
    with tempfile.TemporaryDirectory() as parts:
        # As the bridge sends it: a scene that attaches the robot's file and each prop's, and the meshes they name.
        for name, data in reply["vfs_assets"].items():
            path = os.path.abspath(os.path.join(parts, name))
            if not path.startswith(os.path.abspath(parts) + os.sep):
                raise ValueError("a file outside the scene's folder: %s" % name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as fh:
                fh.write(data)
        path = os.path.join(parts, "bridge_scene.xml")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(reply["mjcf_compiled"])
        spec = mujoco.MjSpec.from_file(path)
        whole = spec.compile()
        os.makedirs(out, exist_ok=True)
        for name in reply["vfs_assets"]:
            if not name.endswith(".xml"):
                os.makedirs(os.path.dirname(os.path.join(out, name)), exist_ok=True)
                shutil.copyfile(os.path.join(parts, name), os.path.join(out, name))
        scene = os.path.join(out, "scene.xml")
        with open(scene, "w", encoding="utf-8") as fh:
            fh.write(spec.to_xml())
    m = mujoco.MjModel.from_xml_path(scene)
    different(m, whole, "what the instance sent")
    theirs = str(reply.get("mujoco_version") or "")
    if theirs == mujoco.__version__ and "mjb" in reply:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "live.mjb")
            with open(path, "wb") as fh:
                fh.write(reply["mjb"])
            different(m, mujoco.MjModel.from_binary_path(path), "the model the map runs")
    else:
        print("note: RAMMS runs MuJoCo %s and this is %s, so the scene could not be held against the running model" % (theirs or "of an unknown version", mujoco.__version__))
    print("%s: %d degrees of freedom, %d bodies, %d geoms, %d actuators" % (scene, m.nv, m.nbody, m.ngeom, m.nu))
    return scene


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("out")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, help="the instance's step server (default: --instance's)")
    ap.add_argument("--instance", type=int, default=0)
    args = ap.parse_args()
    bridge = Bridge(args.host, args.port or port_of(args.instance))
    try:
        export(bridge, args.out)
    finally:
        bridge.close()


if __name__ == "__main__":
    sys.exit(main())
