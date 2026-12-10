"""Export RAMMP Gen1 for Unreal Editor for Fortnite (UEFN): meshes, a skeleton, the curb crossings, and Verse data.

    python Scripts/uefn_export/uefn_export.py record     # in a running editor: drive a crossing and record it
    python Scripts/uefn_export/uefn_export.py export     # in a running editor: export the recorded meshes as glTF
    python Scripts/uefn_export/uefn_export.py build      # Blender: assemble, simplify, rig, animate, write FBX
    python Scripts/uefn_export/uefn_export.py verse      # write verse/rammp_gen1_curb_data.verse
    python Scripts/uefn_export/uefn_export.py preview    # Blender: preview images to check by eye
    python Scripts/uefn_export/uefn_export.py check      # in a running editor: import the FBX files, print sizes, delete
    python Scripts/uefn_export/uefn_export.py all        # export, build, verse, preview, check (not record)

The editor steps talk to an editor of this project started with the glTF exporter on and Live Coding off:

    UnrealEditor Ramms.uproject -EnablePlugins=GLTFExporter -NoLiveCoding

`record` also needs ramms-tools on PYTHONPATH (it holds the stick through the robot's controls). Keep the editor's
window in front while it records: an editor in the background runs at a few frames a second, and the held stick
then lapses. Everything is written under Saved/UEFN/ (--work to change it). See README.md.
"""
import argparse
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
REMOTE = os.path.join(REPO, "Scripts", "editor_remote_exec.py")
RECORDER = os.path.join(REPO, "Scripts", "record_transforms.py")
BLENDERS = [r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe", "/Applications/Blender.app/Contents/MacOS/Blender",
            "/usr/bin/blender"]


def log(msg):
    print("[uefn] " + msg, flush=True)


def editor(code):
    """Run Python statements in the editor (one line); returns its output, raises on failure."""
    r = subprocess.run([sys.executable, REMOTE, "--code", code], capture_output=True, text=True)
    out = r.stdout + r.stderr
    if r.returncode != 0 or "command failed in the editor" in out:
        raise SystemExit("the editor step failed:\n" + out)
    return out


def editor_file(script, **args):
    path = os.path.join(HERE, "ue", script).replace("\\", "/")
    return editor("import unreal; unreal._uefn = %r; exec(open(%r, encoding='utf-8').read())" % (args, path))


def recorder(*op):
    """One record_transforms.py operation, its arguments passed apart (the work path may hold spaces)."""
    path = RECORDER.replace("\\", "/")
    return editor("import unreal; unreal._record_op = %r; exec(open(%r, encoding='utf-8').read())" % (op, path))


def blender(args, blend, script, *extra):
    exe = args.blender or os.environ.get("BLENDER") or next((b for b in BLENDERS if os.path.exists(b)), None)
    if not exe:
        raise SystemExit("no Blender found: pass --blender or set BLENDER")
    cmd = [exe, "-b"] + ([blend] if blend else ["--factory-startup"]) + ["-P", os.path.join(HERE, "blender", script), "--"] + list(extra)
    r = subprocess.run(cmd, capture_output=True, text=True)
    lines = [l for l in (r.stdout + r.stderr).splitlines() if l.startswith("UEFN") or "Error" in l or "Traceback" in l or l.startswith("  File")]
    for l in lines:
        print("  " + l)
    if r.returncode != 0 or any("Traceback" in l for l in lines):
        raise SystemExit("Blender failed: %s" % script)


def paths(args):
    w = args.work
    return {"recording": os.path.join(w, "recording.json"), "meshes": os.path.join(w, "meshes"),
            "blend": os.path.join(w, "assembled.blend"), "out": os.path.join(w, "out")}


def record(args):
    sys.path.insert(0, os.path.join(REPO, "Scripts", "curb_showcase"))
    try:
        from ramms_tools.robot import Robot
    except ImportError:
        raise SystemExit("record needs ramms-tools: put ramms-tools/src on PYTHONPATH")
    import showcase_course
    station = next((s for s in showcase_course.STATIONS if s.id == args.station), None)
    if station is None:
        raise SystemExit("no station %s" % args.station)
    p = paths(args)
    os.makedirs(args.work, exist_ok=True)
    log("playing the showcase with %s at %s" % (args.robot, args.station))
    editor_file("start_pie.py", map=args.map, robot=args.robot, station=args.station)
    recording = False
    try:
        deadline = time.time() + 120
        robot = None
        while robot is None and time.time() < deadline:
            time.sleep(3)
            try:
                robot = Robot.find()
                if abs(robot.surface.get("showcase.progress")) >= 50:   # not at the station's start (yet)
                    robot = None
            except Exception:
                robot = None
        if robot is None:
            raise SystemExit("the robot never came up at the start of %s" % args.station)
        time.sleep(2)
        log("recording %s; driving to %.0f cm along the station" % (robot.name, station.run_length()))
        recorder("begin", p["recording"].replace("\\", "/"))
        recording = True
        cs = robot.surface
        cs.set_enum("curb.assist", "On")
        time.sleep(1)
        t0 = time.time()
        best, t_best, last = -1e9, t0, None
        with cs.keep_alive({"drive.forward": args.speed}):
            while time.time() - t0 < args.timeout:
                time.sleep(0.25)
                pos = cs.get("showcase.progress")
                status = cs.text("curb.status")
                if status != last:
                    log("  %5.1f s %4.0f cm  %s" % (time.time() - t0, pos, status))
                    last = status
                if pos > best + 3:
                    best, t_best = pos, time.time()
                if pos >= station.run_length():
                    break
                if time.time() - t_best > 20:
                    raise SystemExit("no progress for 20 s at %.0f cm: %s" % (pos, status))
        time.sleep(1)
    finally:
        try:
            if recording:
                log(recorder("end").strip().splitlines()[-1])
        finally:
            editor_file("stop_pie.py")


def export(args):
    p = paths(args)
    if "True" not in editor("print(hasattr(unreal, 'GLTFExporter'))"):
        raise SystemExit("the editor has no glTF exporter: start it with -EnablePlugins=GLTFExporter")
    out = editor_file("export_meshes.py", recording=p["recording"].replace("\\", "/"), out=p["meshes"].replace("\\", "/"))
    log(next((l for l in out.splitlines() if "UEFN exported" in l), out.strip()))


def build(args):
    p = paths(args)
    log("assembling")
    blender(args, None, "assemble.py", p["recording"], p["meshes"], p["blend"])
    log("building")
    extra = ["--curb-cm", str(args.curb_cm)]
    if args.up:
        extra += ["--up"] + [str(v) for v in args.up]
    if args.down:
        extra += ["--down"] + [str(v) for v in args.down]
    blender(args, p["blend"], "build.py", p["out"], *extra)


def verse(args):
    r = subprocess.run([sys.executable, os.path.join(HERE, "gen_verse_data.py"), paths(args)["out"]], capture_output=True, text=True)
    print(r.stdout + r.stderr, end="")
    if r.returncode:
        raise SystemExit("gen_verse_data.py failed")


def preview(args):
    p = paths(args)
    blender(args, os.path.join(p["out"], "built.blend"), "preview.py", p["out"])


def check(args):
    out = editor_file("check_import.py", out=paths(args)["out"].replace("\\", "/"))
    for l in out.splitlines():
        if "UEFN" in l:
            print("  " + l.split("UEFN ", 1)[-1])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["record", "export", "build", "verse", "preview", "check", "all"])
    ap.add_argument("--work", default=os.path.join(REPO, "Saved", "UEFN"), help="where everything is written")
    ap.add_argument("--map", default="/Game/Maps/Showcase/Map_CurbShowcase")
    ap.add_argument("--robot", default="rammp_gen1", help="a robot id (ramms.Robot): on the showcase, rammp_gen1 is the MuJoCo RAMMP Gen1")
    ap.add_argument("--station", default="S0", help="the showcase station to cross (S0: a 15.2 cm curb, straight on)")
    ap.add_argument("--curb-cm", type=float, default=15.2, help="the station's curb height")
    ap.add_argument("--speed", type=float, default=1.0, help="stick forward while recording")
    ap.add_argument("--timeout", type=float, default=150.0)
    ap.add_argument("--up", type=float, nargs=2, help="the climb's window in the recording (s), instead of finding it")
    ap.add_argument("--down", type=float, nargs=2, help="the descent's window (s)")
    ap.add_argument("--blender", help="Blender's executable (5.x)")
    args = ap.parse_args()
    steps = {"record": [record], "export": [export], "build": [build], "verse": [verse], "preview": [preview],
             "check": [check], "all": [export, build, verse, preview, check]}[args.step]
    for s in steps:
        log(s.__name__)
        s(args)
    log("done: %s" % paths(args)["out"])


if __name__ == "__main__":
    main()
