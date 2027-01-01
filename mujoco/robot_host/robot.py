"""A RAMMS robot's own controllers on a MuJoCo model, without Unreal: robot_host, built and called from Python (README.md)."""
import ctypes as C
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
OVER = ("Idle", "Done", "Aborted", "Faulted")     # the curb controller's phases (state()["phase"]) with no crossing under way

_library = None


def cmake():
    """CMake from the path, or the one that comes with Visual Studio."""
    found = shutil.which("cmake")
    where = os.path.join(os.environ.get("ProgramFiles(x86)", ""), "Microsoft Visual Studio", "Installer", "vswhere.exe")
    if not found and os.path.exists(where):
        studio = subprocess.run([where, "-latest", "-products", "*", "-property", "installationPath"], stdout=subprocess.PIPE, text=True).stdout.strip()
        found = os.path.join(studio, "Common7", "IDE", "CommonExtensions", "Microsoft", "CMake", "CMake", "bin", "cmake.exe")
    if not found or not os.path.exists(found):
        raise SystemExit("no cmake, to build robot_host with (Visual Studio's C++ CMake tools have one)")
    return found


def build(out=os.path.join(ROOT, "Saved", "RobotHost", "build")):
    """robot_host built from the plugins checked out, if anything of it is newer than what is there: its path."""
    def call(command):
        done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
        if done.returncode:
            raise SystemExit("%s failed:\n%s" % (" ".join(command), done.stdout[-4000:]))
    import mujoco
    import built
    plugins = [os.path.join(ROOT, "Plugins", name) for name in ("RammsCore", "RammsControl", "RammsMujocoSupport")]
    built.make(out, "%s %s %s" % (sys.executable, mujoco.__version__, HERE),
               [os.path.join(HERE, "CMakeLists.txt"), os.path.join(HERE, "src"), os.path.join(HERE, "standins"), os.path.join(HERE, "urlab"), os.path.join(plugins[0], "Tools", "CurbBench")]
               + [os.path.join(p, "Source") for p in plugins],
               lambda: call([cmake(), "-S", HERE, "-B", out, "-DCMAKE_BUILD_TYPE=Release", "-DPython3_EXECUTABLE=" + sys.executable.replace("\\", "/")]),
               lambda: call([cmake(), "--build", out, "--config", "Release", "-j", str(os.cpu_count() or 1)]))
    for name in (os.path.join("Release", "robot_host.dll"), "robot_host.dll", "librobot_host.so", "librobot_host.dylib"):
        if os.path.exists(os.path.join(out, name)):
            return os.path.join(out, name)
    raise SystemExit("robot_host was built, but is not in %s" % out)


def load(path):
    global _library
    if _library is None:
        import mujoco  # noqa: F401  (its library first: robot_host takes the one that is loaded)
        lib = C.CDLL(path)
        lib.robot_error.restype, lib.robot_error.argtypes = C.c_char_p, []

        def said(result, function, arguments):    # what Unreal would have stopped on ends the call here
            wrong = lib.robot_error()
            if wrong:
                raise RuntimeError(wrong.decode())
            return result
        text, handle = C.c_char_p, C.c_void_p
        for name, result, arguments in (
                ("robot_new", handle, [handle, handle, text, text, C.c_int]), ("robot_begin", None, [handle]), ("robot_free", None, [handle]),
                ("robot_tick", None, [handle, C.c_double]), ("robot_step", None, [handle, C.c_int, handle, handle]),
                ("robot_hold", C.c_int, [handle, text, C.c_double]), ("robot_negotiate", C.c_int, [handle, text, C.c_int]),
                ("robot_control", C.c_int, [handle, text, C.c_double, C.c_int]), ("robot_trigger", C.c_int, [handle, text]),
                ("robot_set", C.c_int, [handle, text, text]),
                ("robot_seen", None, [handle] + [C.c_double] * 7), ("robot_meter", C.c_int, [handle]), ("robot_gap", C.c_double, [handle, C.c_int]), ("robot_measured", text, [handle]),
                ("robot_state", text, [handle, C.c_int]), ("robot_crossing", text, [handle, C.c_int]), ("robot_notes", text, [handle]),
                ("robot_log", None, [C.c_int]), ("robot_think", None, [C.c_double])):
            function = getattr(lib, name)
            function.restype, function.argtypes = result, arguments
            function.errcheck = said
        _library = lib
    return _library


class Robot:
    """The robot of a record (record_robot.py) in a model it is in, its data as it stands. One at a time in a process."""

    def __init__(self, library, m, d, record):
        self.lib, self.m, self.d = load(library), m, d
        why = C.create_string_buffer(400)
        self._handle = self.lib.robot_new(m._address, d._address, record.encode(), why, len(why))
        if not self._handle:
            raise RuntimeError(why.value.decode())

    @property
    def handle(self):
        if self._handle is None:
            raise RuntimeError("this robot has been freed")
        return self._handle

    def begin(self):
        """The components' play begins, the model where it is to start."""
        self.lib.robot_begin(self.handle)

    def tick(self, seconds):
        """A frame's ticks, on the state as it is now."""
        self.lib.robot_tick(self.handle, seconds)

    def step(self, steps):
        """Physics steps, with what runs at the physics rate before each."""
        self.lib.robot_step(self.handle, steps, None, None)

    def hold(self, actuator, control):
        """An actuator none of the robot's motors command (an arm's joint), held at a control."""
        if not self.lib.robot_hold(self.handle, actuator.encode(), control):
            raise KeyError(actuator)

    def control(self, name, value=None):
        """A control of its surface ("drive.forward"), as a script sets one; None lets go of it."""
        return bool(self.lib.robot_control(self.handle, name.encode(), value or 0.0, value is None))

    def press(self, name):
        """A control that is pressed ("safety.estop", "safety.reset"): whether it did anything."""
        return bool(self.lib.robot_trigger(self.handle, name.encode()))

    def set(self, name, text):
        """"Component.Property" or "Component.Property.Field" from text as Unreal writes it, or a console variable."""
        if not self.lib.robot_set(self.handle, name.encode(), str(text).encode()):
            raise KeyError("%s=%s" % (name, text))

    def negotiate(self):
        """Asks for the crossing of the curb ahead: whether it is begun, and what was said."""
        why = C.create_string_buffer(2000)
        return bool(self.lib.robot_negotiate(self.handle, why, len(why))), why.value.decode()

    def seen(self, edge, normal, nearer=0.0, near=0.0, far=0.0):
        """What its traces see of the ground, off from what is there (cm): the edge nearer, the surfaces higher."""
        self.lib.robot_seen(self.handle, *edge, *normal, nearer, near, far)

    def think(self, seconds):
        """How long a plan takes that is asked for ahead of time (s of the simulation's), where Ramms.Curb.PlanInStep is 0."""
        self.lib.robot_think(seconds)

    def meter(self):
        if not self.lib.robot_meter(self.handle):
            raise RuntimeError("nothing to measure: the robot has no curb controller, or not the wheels it names")

    def gap(self, wheel):
        """How far a wheel is over the ground now (cm), its rim along the way it rolls: what the clearance is the least of. After meter()."""
        return self.lib.robot_gap(self.handle, wheel)

    def measured(self):
        """What the physics said since meter(): see README.md."""
        return json.loads(self.lib.robot_measured(self.handle))

    def state(self, motors=False):
        """Its drive mode, the curb controller's phase, status, status line (line), margin (cm) and speed; whether the stick can
        steer a crossing now (can_steer), whether the robot is on its way back out of one (backing_out), and whether the last one ended so (backed_out);
        with motors, each one's value, rate and commands."""
        return dict({"phase": "Idle"}, **json.loads(self.lib.robot_state(self.handle, motors)))

    def crossing(self, lines=False):
        """The last crossing's figures; with lines, its plan and what was logged too."""
        return json.loads(self.lib.robot_crossing(self.handle, lines))

    def notes(self):
        """What the record has that the components here did not take."""
        return self.lib.robot_notes(self.handle).decode().split("\n")[:-1]

    def free(self):
        self._handle, handle = None, self._handle
        if handle is not None:
            self.lib.robot_free(handle)


if __name__ == "__main__":
    print(build())
