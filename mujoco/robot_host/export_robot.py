#!/usr/bin/env python3
"""A robot out of Unreal, for the scripts here: its controllers' settings (robot.json) and its MuJoCo model (scene.xml, meshes), in one
folder, with one command:

    python mujoco/robot_host/export_robot.py rammp_gen1          # by its id: goes to Saved/RobotHost/rammp_gen1
    python mujoco/robot_host/export_robot.py                     # the robot of the level that is playing in the editor

With a robot named, the editor plays the flat curb map with it for as long as it takes, and is then as it was: its level open, nothing
saved. With no editor open, one is opened and closed again (a minute or two).

Run it from a Python with mujoco (3.11), pyzmq and msgpack, on the computer with the editor. What it writes needs neither Unreal nor this
computer. A private robot's folder has its geometry, masses and settings: keep it out of this repository.
"""

import argparse
import json
import os
import re
import subprocess
import sys
import time
import warnings

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
MAP = "/Game/Maps/Curb/Map_Curb_S0_URL"
TAG = "EXPORT_ROBOT "

# Each is run in the editor, and says what it found as one line of JSON.
STATE = """
import json, unreal
ues, les = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem), unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
w, e = ues.get_game_world(), ues.get_editor_world()
robots = [p.get_name() for p in unreal.GameplayStatics.get_all_actors_of_class(w, unreal.Pawn) if p.get_component_by_class(unreal.RammsRobotBaseComponent)] if w else []
print("%s" + json.dumps({"playing": w is not None, "seconds": unreal.GameplayStatics.get_time_seconds(w) if w else 0, "robots": robots,
    "level": e.get_path_name().split(".")[0] if e else "", "unsaved": [p.get_name() for p in unreal.EditorLoadingAndSavingUtils.get_dirty_map_packages()],
    "chosen": unreal.RammsRobotCatalog.get_console_robot(), "known": sorted(str(d.get_editor_property("robot_id")) for d in unreal.RammsRobotCatalog.get_definitions(True))}))
""" % TAG
PLAY = """
import unreal
les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
if not les.load_level(%r):
    raise RuntimeError("no level %%s" %% %r)
unreal.RammsRobotCatalog.set_console_robot(%r)
les.editor_request_begin_play()
"""
STOP = """
import unreal
unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).editor_request_end_play()
unreal.RammsRobotCatalog.set_console_robot(%r)
"""
BACK = "import unreal; unreal.get_editor_subsystem(unreal.LevelEditorSubsystem).load_level(%r)"
QUIT = "import unreal; unreal.EditorLoadingAndSavingUtils.new_blank_map(False); unreal.SystemLibrary.quit_editor()"


def editor(code=None, file=None, timeout=180):
    """Python run in the editor (editor_remote_exec.py): whether it did it, and what it said."""
    what = ["--file", file] if file else ["--code", "exec(%r)" % code]             # (it takes one statement)
    done = subprocess.run([sys.executable, os.path.join(ROOT, "Scripts", "editor_remote_exec.py"), *what], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                          errors="replace", timeout=timeout)
    return done.returncode == 0, done.stdout


def state(tries=1, starting=False):
    """What the editor has open and what plays in it; None where none answers, or it is not ready to yet."""
    for k in range(tries):
        done, said = editor(STATE)
        if done and TAG in said:
            return json.loads(said.split(TAG, 1)[1].splitlines()[0])
        if "no Ramms editor responded" not in said and k == tries - 1 and not starting:
            raise SystemExit("the editor could not be asked: %s" % said.strip()[-800:])
        time.sleep(2 if k + 1 < tries else 0)
    return None


def engines(of):
    """Where an engine of this version (or, one built from source, this id) may be."""
    yield os.environ.get("UE_ROOT", "")
    if os.name != "nt":
        return
    import winreg
    for hive, key, value in ((winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\EpicGames\Unreal Engine" + "\\" + of, "InstalledDirectory"),
                             (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Epic Games\Unreal Engine\Builds", of)):
        try:
            with winreg.OpenKey(hive, key) as found:
                yield winreg.QueryValueEx(found, value)[0]
        except OSError:
            pass
    try:                                          # what Epic's launcher has installed
        with open(os.path.join(os.environ.get("ProgramData", ""), "Epic", "UnrealEngineLauncher", "LauncherInstalled.dat"), encoding="utf-8-sig") as f:
            yield from (x["InstallLocation"] for x in json.load(f)["InstallationList"] if x.get("AppName") == "UE_" + of)
    except (OSError, ValueError, KeyError):
        pass
    yield os.path.join(os.environ.get("ProgramFiles", ""), "Epic Games", "UE_" + of)


def program(project):
    """The editor of the engine a project is of: $UE_ROOT's, or the one that is installed."""
    with open(project, encoding="utf-8-sig") as f:
        of = json.load(f)["EngineAssociation"]
    for root in engines(of):
        path = os.path.join(root, "Engine", "Binaries", *(("Win64", "UnrealEditor.exe") if os.name == "nt" else ("Linux", "UnrealEditor")))
        if root and os.path.exists(path):
            return path
    raise SystemExit("no editor of this project is open, and no engine %s was found to open one with: open it, or set UE_ROOT to the engine's folder" % of)


def open_editor(project):
    path = program(project)
    print("no editor is open: opening one (%s)" % path, flush=True)
    return subprocess.Popen([path, project, "-nosplash"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def opened_state(process):
    """state() of an editor that is still opening."""
    until = time.time() + 600
    while time.time() < until:
        found = state(starting=True)
        if found:
            return found
        if process.poll() is not None:
            raise SystemExit("the editor ended while it opened: its log, Saved/Logs/Ramms.log, says why")
        time.sleep(1)
    raise SystemExit("the editor did not answer in ten minutes")


def record(out):
    """robot.json of the robot that plays, into out, or into a folder of its own name."""
    if out:
        editor("import unreal; unreal._ramms_record_to = %r" % out)
    done, said = editor(file=os.path.join(HERE, "record_robot.py"))
    found = re.findall(r"\[record_robot\] (.+robot\.json):", said)
    if not done or not found:
        raise SystemExit("the robot's settings could not be recorded: %s" % said.strip()[-800:])
    return [os.path.dirname(f) for f in found]


def model(folder, host, port):
    """scene.xml of the level that plays, beside it, and a look at whether the two are of one robot."""
    sys.path.insert(0, os.path.join(ROOT, "Scripts", "headless"))
    import mujoco
    from export_scene import export
    from urlab_client import Bridge, port_of
    mujoco.set_mju_user_warning(lambda said: None)          # (that a robot's own timestep and solver are taken: as it is meant)
    bridge = Bridge(host, port or port_of(0))
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            scene = export(bridge, folder)
    finally:
        bridge.close()
    m = mujoco.MjModel.from_xml_path(scene)
    with open(os.path.join(folder, "robot.json"), encoding="utf-8") as f:
        name = json.load(f)["pawns"][0]["name"]
    mine = [b for b in range(m.nbody) if m.body(b).name.startswith(name + "_")]
    if not mine:
        raise SystemExit("the model has no body of %s: is another level playing, or a packaged one on the same port?" % name)
    return "%d bodies, %.1f kg" % (len(mine), float(m.body_subtreemass[mine[0]]))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("robot", nargs="?", help="its id, or an alias (default: the robot of the level that is playing)")
    ap.add_argument("--out", help="the folder (default: Saved/RobotHost/<the robot's id, or its name in the level>)")
    ap.add_argument("--project", default=os.path.join(ROOT, "Ramms.uproject"), help="the project to open where no editor is (default: this checkout's)")
    ap.add_argument("--map", default=MAP, help="the level to play it in (default %(default)s)")
    ap.add_argument("--host", default="127.0.0.1", help="URLab's bridge (default %(default)s)")
    ap.add_argument("--port", type=int, help="and its port (default: the first instance's)")
    args = ap.parse_args()
    try:
        import mujoco, msgpack, zmq  # noqa: E401,F401
    except ImportError as why:
        raise SystemExit('%s: pip install "mujoco==3.11.*" pyzmq msgpack, for this Python (%s)' % (why, sys.executable))

    opened, was = None, state()
    if was is None:
        if not args.robot:
            raise SystemExit("no editor of this project is open: name the robot, and one is opened for it")
        opened = open_editor(os.path.abspath(args.project))
    try:
        was = was or opened_state(opened)
        out = os.path.abspath(args.out) if args.out else None
        if was["playing"]:
            if args.robot:
                raise SystemExit("a level is playing in the editor: stop it, or leave the robot's name out to export the one in it")
        else:
            if not args.robot:
                raise SystemExit("nothing is playing in the editor: name a robot (%s), or play a level with it" % ", ".join(was["known"]))
            if was["unsaved"]:
                raise SystemExit("the editor has a level with changes that are not saved (%s): save it or undo them first, since another level is opened" % ", ".join(was["unsaved"]))
            out = out or os.path.join(ROOT, "Saved", "RobotHost", args.robot)
            print("playing %s with %s" % (args.map.split("/")[-1], args.robot), flush=True)
            done, said = editor(PLAY % (args.map, args.map, args.robot))
            if not done:
                raise SystemExit("the level could not be played: %s" % said.strip()[-800:])
        try:
            until = time.time() + 180
            now = state(5)
            while not (now and now["robots"] and now["seconds"] > 1.0):         # there, and its model compiled
                if time.time() > until:
                    raise SystemExit("no robot came to be in the level%s" % ("" if not args.robot or args.robot in was["known"] else ": there is none called %s (%s)" % (args.robot, ", ".join(was["known"]))))
                time.sleep(1)
                now = state(5)
            if len(now["robots"]) > 1:
                print("%d robots are in the level: %s" % (len(now["robots"]), ", ".join(now["robots"])))
            for folder in record(out):
                print("%s: %s" % (folder, model(folder, args.host, args.port)), flush=True)
        finally:
            if not was["playing"]:
                editor(STOP % was["chosen"])
                for _ in range(20):
                    time.sleep(1)
                    left = state(5)
                    if left and not left["playing"]:
                        break
                if was["level"].startswith("/Game/") and not opened:
                    editor(BACK % was["level"])
    finally:
        if opened:
            if opened.poll() is None:
                editor(QUIT)
            try:
                opened.wait(120)
            except subprocess.TimeoutExpired:
                print("the editor that was opened for this is still open")
    print("Now:  python Scripts/curb_bench/curb_bench.py run --planner simulated --scene %s --n 200 --out Saved/CurbBench/now" % os.path.relpath(folder, os.getcwd()).replace("\\", "/"))


if __name__ == "__main__":
    main()
