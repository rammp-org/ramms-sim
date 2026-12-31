"""The curb planners and their executor, as RammsCore has them, without Unreal: Plugins/RammsCore/Tools/CurbBench.

A crossing is planned, then run by the executor on a kinematic robot: its legs lag their commands and its wheels meet the real
surfaces, but nothing has inertia and nothing slips. So this finds what the planner cannot plan and what its own rules and margins
do not survive. What only physics shows (slip, impacts, a leg that is too weak) is for MuJoCo or Unreal.

The robot comes from a planner input (.planin) that RammsCore wrote (Ramms.Curb.PlanDumpPath), which has its geometry, its masses
and its tuning. Without one it is the made-up robot of RammsCore's tests.
"""

import functools
import hashlib
import itertools
import json
import os
import re
import shutil
import subprocess
import sys

import scenarios as S

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
CORE = os.path.join(ROOT, "Plugins", "RammsCore")
sys.path.insert(0, os.path.join(ROOT, "mujoco", "robot_host"))
import built  # noqa: E402

NAME = "gen2"
RANGES = {"step": (4.0, 20.0), "approach": (-30.0, 30.0), "load": (0.6, 1.4), "ahead": (-5.0, 5.0), "side": (-3.0, 3.0),
          "step_err": (-1.0, 1.0)}
IGNORES = ("grip", "edge_err", "stance", "steer", "pause", "pause_for", "back", "again", "ride", "stick", "think", "hitch", "hitch_at")          # a kinematic robot has no use for them
OWN = ("robot",)                                  # what add_arguments has that a run is of
# The settings most worth a search, and where to look: tuning fields (T.) of FRammsCurbTuning.
SETTINGS = {"T.DriveSpeed": (25.0, 50.0), "T.LegSpeed": (20.0, 45.0), "T.Acceleration": (30.0, 90.0), "T.Deceleration": (30.0, 90.0),
            "T.SwingClearance": (1.5, 4.0), "T.FaceMargin": (2.0, 5.0), "T.LandingOverlap": (4.0, 9.0), "T.BaseHeightSpeed": (10.0, 30.0)}
LOGGED_AT = re.compile(r"^s\s+\S+ cm\s+v\s+\S+\s+")     # where the robot was, in front of a line the executor logged
PLANNER = "planner"                               # the setting that says which of the library's planners plans
TOLD = (0, 3)                                     # what curb_bench ends with when every case was told of: 3, some of them errors
HOLD_TIMEOUT_S = 8.0                              # FRammsCurbTuning::StepTimeout: the controller gives a held crossing up


def add_arguments(parser):
    parser.add_argument("--robot", help="gen2: the planner input (.planin) to take the robot from (default: a made-up one)")
    parser.add_argument("--exe", help="gen2: curb_bench, if it is not to be built from Plugins/RammsCore")


def cmake():
    """CMake from the path, or the one that comes with Visual Studio."""
    found = shutil.which("cmake")
    where = os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Microsoft Visual Studio", "Installer", "vswhere.exe")
    if not found and os.path.exists(where):
        studio = subprocess.run([where, "-latest", "-products", "*", "-property", "installationPath"], stdout=subprocess.PIPE, text=True).stdout.strip()
        found = os.path.join(studio, "Common7", "IDE", "CommonExtensions", "Microsoft", "CMake", "CMake", "bin", "cmake.exe")
    if not found or not os.path.exists(found):
        raise SystemExit("no cmake, to build curb_bench with (Visual Studio's C++ CMake tools have one)")
    return found


@functools.lru_cache(maxsize=None)                # once a command: all of a search is of the same code
def build(core=CORE):
    """curb_bench built from the RammsCore checked out, if anything of it is newer than what is there."""
    out = os.path.join(ROOT, "Saved", "CurbBench", "build")
    source = os.path.join(core, "Tools", "CurbBench")
    if not os.path.isdir(source):
        raise SystemExit("no %s: this RammsCore is from before the bench" % source)
    built.make(out, os.path.realpath(source), [source, os.path.join(core, "Source", "RammsCore")],
               lambda: _call([cmake(), "-S", source, "-B", out, "-DCMAKE_BUILD_TYPE=Release"]),
               lambda: _call([cmake(), "--build", out, "--config", "Release", "--target", "curb_bench", "-j", str(os.cpu_count() or 1)]))
    for name in (os.path.join("Release", "curb_bench.exe"), "curb_bench.exe", "curb_bench"):
        if os.path.exists(os.path.join(out, name)):
            return os.path.join(out, name)
    raise SystemExit("curb_bench was built, but is not in %s" % out)


def _call(command):
    done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    if done.returncode:
        raise SystemExit("%s failed:\n%s" % (" ".join(command), done.stdout[-3000:]))


def a_crossings(setting):
    """Whether a setting is each crossing's own: a field of the tuning, or who plans it."""
    return setting.startswith("T.") or setting == PLANNER


def case(scenario, settings, robot=None, extra=()):
    """A scenario as curb_bench reads it."""
    s = scenario
    words = ["id=%s" % s["id"], "step=%g" % S.told(s)]
    if robot:
        words.append('robot="%s"' % os.path.abspath(robot).replace("\\", "/"))
    for key in ("approach", "near_rise", "near_side", "far_rise", "far_side", "entry", "load", "ahead", "side"):
        if key in s:
            words.append("%s=%g" % (key, s[key]))
    if "step_err" in s:
        words.append("true_far=%g" % s["step_err"])
    words += ["%s=%s" % (k, v) for k, v in settings.items() if a_crossings(k)]
    return " ".join(words + list(extra))


def judge(result):
    """What a crossing came to, in the bench's own terms."""
    row = {"plan": result.get("class"), "plan_ms": result.get("plan_ms")}
    if "error" in result:
        return dict(row, verdict="error", why=result["error"])
    if result["class"] == "refused":
        why = result["summary"].split("refused: ", 1)[-1].split(" (planned in")[0]
        return dict(row, verdict="refused", why=why)
    run = result["exec"]
    row.update(seconds=run["seconds"], margin=run["margin"], clearance=run["clearance"], tilt=result["tilt"], stops=run["stops"],
               plan_margin=result["margin"], holds=run["holds"])
    for bad, why in ((run["faulted"], run["why"]),
                     # (Where the controller ends the crossing; the dry run goes on by the plan it has.)
                     (run.get("replan_refused"), "the terrain looked at again cannot be crossed: " + run.get("replan_refused", "")),
                     (not run["done"], "it never finished: " + LOGGED_AT.sub("", run.get("last", ""))),
                     (run["keep_off"], "a wheel stood too near the edge"), (run["into_terrain"], "a lifted wheel met the curb"),
                     (run["margin"] is not None and run["margin"] <= 0, "its center of mass left its wheels"),
                     (run["max_hold"] > HOLD_TIMEOUT_S, "it was held for longer than the controller waits")):
        if bad:
            return dict(row, verdict="failed", why=why)
    return dict(row, verdict="crossed", why="")


def fit(ranges, args):
    """The ranges that mean something on this robot."""
    rider = {"load", "ahead", "side"} & set(ranges)
    if rider:
        asked = subprocess.run([args.exe or build()], input=case({"id": 0, "step": 10.0, "load": 1.1}, {}, args.robot, ["exec=0"]) + "\n",
                               stdout=subprocess.PIPE, text=True, encoding="utf-8")
        if asked.returncode not in TOLD:
            raise SystemExit(1)                   # it has said why
        if "need a robot with a seat" in asked.stdout:
            print("this robot has no seat, so no rider to vary (%s)" % ", ".join(sorted(rider)))
            return {k: v for k, v in ranges.items() if k not in rider}
    return ranges


def cvars(settings):
    """The console variables among the settings: those are for a whole process."""
    return tuple("%s=%s" % (k, v) for k, v in settings.items() if not a_crossings(k))


def run(work, cores, args):
    """A row for each (scenario, settings), in order, as they are done."""
    exe = args.exe or build()
    for variables, some in itertools.groupby(work, lambda one: cvars(one[1])):
        some = list(some)
        command = [exe, "-j", str(cores)] + [word for v in variables for word in ("--cvar", v)]
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
        # All cases are read before the first is run, so writing them cannot wait on what it writes.
        try:
            process.stdin.write("\n".join(case(s, settings, args.robot) for s, settings in some) + "\n")
            process.stdin.close()
        except OSError:                           # it has ended, and said why
            raise SystemExit("curb_bench failed (%d)" % process.wait()) from None
        for (scenario, _), line in zip(some, process.stdout):
            yield dict(scenario, **judge(json.loads(line)))
        if process.wait() not in TOLD:
            raise SystemExit("curb_bench failed (%d)" % process.returncode)


def show(scenario, settings, args):
    """One crossing in full: its plan, what the executor logged, and a trace."""
    command = [args.exe or build()] + [word for v in cvars(settings) for word in ("--cvar", v)]
    line = case(scenario, settings, args.robot, ("lines=1", "trace=6"))
    done = subprocess.run(command, input=line + "\n", stdout=subprocess.PIPE, text=True, encoding="utf-8")
    if done.returncode not in TOLD or not done.stdout.strip():
        raise SystemExit("curb_bench failed (%d)" % done.returncode)
    result = json.loads(done.stdout)
    out = [line, "", result.get("error") or result["summary"], ""] + result.get("schedule", [])
    if "exec" in result:
        out += ["", "The executor:"] + result["exec"]["log"] + ["", "Every sixth tick:"] + result["exec"]["trace"]
    return judge(result), "\n".join(out)


def commit(path, *of):
    """What of a repository is checked out, with a mark of its own for what is changed in these folders of it."""
    def git(*words):
        return subprocess.run(["git", "-C", path, *words], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout
    try:
        at, changed = git("describe", "--always").decode().strip(), git("diff", "HEAD", "--", *of) + git("status", "--porcelain", "--", *of)
    except OSError:                               # no git here
        return "unknown"
    return at + ("+" + hashlib.sha1(changed).hexdigest()[:8] if changed else "")


def print_of(path):
    """A few letters that a file, with those that a model (.xml) takes, and no other has."""
    whole = hashlib.sha256()
    with open(path, "rb") as f:
        text = f.read()
    whole.update(text)
    if path.endswith(".xml"):
        said = text.decode("utf-8", "replace")
        under = re.search(r'meshdir="([^"]*)"', said)
        for name in sorted(set(re.findall(r'\bfile="([^"]+)"', said))):
            one = os.path.join(os.path.dirname(path), under.group(1) if under else "", name)
            if os.path.isfile(one):
                with open(one, "rb") as f:
                    whole.update(name.encode() + b"\0" + hashlib.sha256(f.read()).digest())
    return whole.hexdigest()[:8]


def about(args):
    """What was tried, for the report."""
    return {"robot": os.path.basename(args.robot) if args.robot else "made up", **({"its model": print_of(args.robot)} if args.robot else {}), "ramms-core": commit(CORE, "Source", "Tools")}


if __name__ == "__main__":
    print(build(), file=sys.stdout)
