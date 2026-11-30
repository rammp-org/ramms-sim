"""check_motor_writers.py: no code moves a robot's actuators except through the places that a stop reaches.

A robot's emergency stop and simulated power loss are kept by its robot base (URammsRobotBaseComponent refuses every
motor write while a stop is latched) and, on MuJoCo, by the backend in the physics itself. Code that writes an
actuator, a joint drive or a force some other way is not stopped by the base, so every such file is listed here with
why it is safe AND with how many such writes it has: a file that is not listed fails this check, and so does a listed
file whose count has changed -- a write added to a file that already had some is exactly the change this is here to
have looked at. Run it from the repository's root:

    python Scripts/safety_checks/check_motor_writers.py

It looks, in every plugin's and the game module's C++, for direct writes: a MuJoCo control (ctrl[...], SetControl on
an actuator, StageInternalControl / StageNetworkControl), a Chaos drive target or torque (SetAngular*Target,
SetLinear*Target, SetAngularDriveParams, AddTorque*, AddForce, AddImpulse) and MuJoCo applied forces.

What it cannot do: it reads names, not behaviour. A listed reason is a claim a reviewer made about the code as it
stood at that count; `--explain` prints each listed file's writes so that the claim can be read against them. It does
not see a write made through a call it does not know by name, nor one in a Blueprint.
"""
import os
import re
import sys

WRITES = re.compile(
    r"->ctrl\[|\bctrl\[[^\]]+\]\s*=|UMjActuatorRuntime::SetControl\(|StageInternalControl\(|StageNetworkControl\(|"
    r"AddTorqueInRadians\(|AddTorqueInDegrees\(|AddTorque\(|AddForce\(|AddImpulse\(|SetAngularDriveParams\(|SetAngularOrientationTarget\(|"
    r"SetAngularVelocityTarget\(|SetLinearPositionTarget\(|SetLinearVelocityTarget\(|qfrc_applied\[|xfrc_applied\[")

# Whole trees accounted for as one (by path prefix): why nothing in them needs a stop of its own.
TREES = {
    "Plugins/unreal-robotics-lab/": "the simulator itself (URLab): whatever stages or writes a control there, the MuJoCo backend's stop is "
                                    "written after it in every physics step, and a pinned or switched-off actuator is deaf to its control. "
                                    "(Its puppet and replay modes set joint positions outright: those are a recording being played, not a "
                                    "robot being driven, and no stop holds against them.)",
}

# file (by its path from the repository's root) -> (how many direct writes it has, why a stop still holds what they write)
ALLOWED = {
    "Plugins/RammsCore/Source/RammsCore/Private/RammsChaosActuationBackend.cpp":
        (8, "a backend, written only by the robot base"),
    "Plugins/RammsMujocoSupport/Source/RammsMujocoSupport/Private/RammsMujocoActuationBackend.cpp":
        (8, "a backend, written only by the robot base; it keeps a stop in the model itself"),
    "Plugins/RammsMujocoSupport/Source/RammsMujocoSupport/Private/RammsChaosArticulationComponent.cpp":
        (19, "the Chaos articulation the articulation backend drives, written only by that backend"),
    "Plugins/RammsMujocoSupport/Source/RammsMujocoSupport/Private/RammsMjActuatorHold.h":
        (2, "the stop itself, as the MuJoCo backend keeps it in the model"),
    "Plugins/RammsMujocoSupport/Source/RammsMujocoSupport/Private/RammsMjEndEffectorController.cpp":
        (13, "the arm's physics-rate controller: a stop participant (while stopped, and after it until the arm is asked to move, it "
             "writes the commands the stop pinned the arm and the gripper at, or where one the stop leaves free stands), and the "
             "backend pins or switches off its actuators whatever it writes"),
    "Plugins/RammsMujocoSupport/Source/RammsMujocoSupport/Private/RammsMjSimControlComponent.cpp":
        (1, "the simulation's own controls (a keyframe's controls staged at a reset): not a motor command; a stop latched then holds "
            "each actuator at the control in force, and a reset of the simulation clears the stop -- or, one set at the robot's own "
            "controls, keeps it with every actuator held where it stands at the start"),
    "Plugins/RammsCore/Source/RammsCore/Private/KinovaGen3ControllerComponent.cpp":
        (3, "the Chaos arm: a stop participant (its joints hold where they are while stopped)"),
    "Plugins/RammsCore/Source/RammsCore/Private/GripperControllerComponent.cpp":
        (2, "the Chaos gripper: both writes are its drives' targets, reached only through its tick's ramp, which does not run while "
            "the robot that carries it is stopped (IsStoppedByRobot); Open / Close / SetFingerAngles are ignored meanwhile, whoever calls"),
    "Plugins/RammsCore/Source/RammsCore/Private/RammpGen1ControllerComponent.cpp":
        (4, "the lifts driven directly (bUseRobotBase off, or a robot with no robot base): its tick and its setters do nothing while "
            "the robot that carries them is stopped (IsStoppedByRobot), and each ramp ends where it was"),
    "Plugins/RammsCore/Source/RammsCore/Private/RammsDifferentialDriveController.cpp":
        (2, "the wheels without a robot base (a torque on a bone): a robot without a robot base has no stop"),
    "Plugins/RammsCore/Source/RammsCore/Private/VanDoorComponent.cpp":
        (4, "a van's door: not a robot's actuator"),
}


def roots():
    out = ["Source"]
    if os.path.isdir("Plugins"):
        for name in sorted(os.listdir("Plugins")):
            source = os.path.join("Plugins", name, "Source")
            if os.path.isdir(source):
                out.append(source)
    return out


def scan():
    found = {}
    for root in roots():
        for folder, _dirs, files in os.walk(root):
            parts = folder.replace(os.sep, "/").split("/")
            if "Tests" in parts or "ThirdParty" in parts or "third_party" in parts:
                continue  # test rigs write their own made-up backends
            for name in files:
                if not name.endswith((".cpp", ".h")):
                    continue
                path = os.path.join(folder, name)
                with open(path, encoding="utf-8", errors="replace") as handle:
                    lines = [(i + 1, line.strip()) for i, line in enumerate(handle) if WRITES.search(line) and not line.lstrip().startswith(("//", "*", "/*"))]
                if lines:
                    found[path.replace(os.sep, "/")] = lines
    return found


def judge(found):
    """(lines to print, how many files are not accounted for)."""
    out = []
    bad = 0
    trees = {}
    for path in sorted(found):
        tree = next((t for t in TREES if path.startswith(t)), None)
        if tree:
            trees.setdefault(tree, []).append(path)
            continue
        if path not in ALLOWED:
            bad += 1
            out.append("NEW   %s lines %s: writes an actuator outside the robot base; make it safe under a stop and list it here"
                       % (path, ", ".join(str(n) for n, _ in found[path][:8])))
            continue
        count, why = ALLOWED[path]
        if len(found[path]) != count:
            bad += 1
            out.append("MOVED %s has %d direct writes where %d are listed (lines %s): read the change against its reason, then list the new count"
                       % (path, len(found[path]), count, ", ".join(str(n) for n, _ in found[path])))
        else:
            out.append("ok    %s %d writes: %s" % (path, count, why))
    for tree in sorted(trees):
        out.append("tree  %s %d files, %d writes: %s" % (tree, len(trees[tree]), sum(len(found[p]) for p in trees[tree]), TREES[tree]))
    for path in sorted(p for p in ALLOWED if p not in found):
        if os.path.exists(path):
            bad += 1
            out.append("MOVED %s is listed with %d writes and has none: take it off the list" % (path, ALLOWED[path][0]))
        else:
            out.append("note  %s is listed and is not in this checkout" % path)
    return out, bad


def self_test():
    """The check fails where it should: a write added to a listed file, a file not listed, a listed file with none left."""
    listed = next(iter(ALLOWED))
    count = ALLOWED[listed][0]
    same = {listed: [(n, "x") for n in range(count)]}
    more = {listed: [(n, "x") for n in range(count + 1)]}
    new = {"Plugins/RammsCore/Source/RammsCore/Private/SomethingNew.cpp": [(1, "x")]}
    tree = {next(iter(TREES)) + "Source/Any.cpp": [(1, "x")]}
    cases = [("as listed", same, 0), ("one write more in a listed file", more, 1), ("a file not listed", new, 1), ("inside a listed tree", tree, 0)]
    failed = 0
    for what, found, want in cases:
        # (Listed files with no writes found count too where they exist on disk: only the case's own file is judged.)
        lines, _bad = judge(found)
        got = sum(1 for line in lines if line.startswith(("NEW", "MOVED")) and any(path in line for path in found))
        ok = got == want
        failed += 0 if ok else 1
        print("%s  %s: %d flagged, %d expected" % ("ok  " if ok else "FAIL", what, got, want))
    return 1 if failed else 0


def main(argv):
    if "--self-test" in argv:
        return self_test()
    found = scan()
    lines, bad = judge(found)
    for line in lines:
        print(line)
    if "--explain" in argv:
        for path in sorted(found):
            if path in ALLOWED:
                print("\n%s" % path)
                for number, text in found[path]:
                    print("  %5d  %s" % (number, text[:150]))
    print("%d files write actuators directly, %d not accounted for" % (len(found), bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
