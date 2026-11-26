"""check_motor_writers.py: no code moves a robot's actuators except through the places that a stop reaches.

A robot's emergency stop and simulated power loss are kept by its robot base (URammsRobotBaseComponent refuses every
motor write while a stop is latched) and, on MuJoCo, by the backend in the physics itself. Code that writes an
actuator, a joint drive or a force some other way is not stopped by the base, so every such file is listed here with
why it is safe; a file that is not listed fails this check. Run it from the repository's root:

    python Scripts/safety_checks/check_motor_writers.py

It looks, in the plugins' and the game module's C++, for direct writes: a MuJoCo control (ctrl[...], SetControl on an
actuator, StageInternalControl / StageNetworkControl), a Chaos drive target or torque (SetAngular*Target,
SetLinear*Target, SetAngularDriveParams, AddTorque*, AddForce, AddImpulse) and MuJoCo applied forces.
"""
import os
import re
import sys

ROOTS = ["Plugins/RammsCore/Source", "Plugins/RammsMujocoSupport/Source", "Source"]
WRITES = re.compile(
    r"->ctrl\[|\bctrl\[[^\]]+\]\s*=|UMjActuatorRuntime::SetControl\(|StageInternalControl\(|StageNetworkControl\(|"
    r"AddTorqueInRadians\(|AddTorqueInDegrees\(|AddTorque\(|AddForce\(|AddImpulse\(|SetAngularDriveParams\(|SetAngularOrientationTarget\(|"
    r"SetAngularVelocityTarget\(|SetLinearPositionTarget\(|SetLinearVelocityTarget\(|qfrc_applied\[|xfrc_applied\[")

# file (by its name) -> why a stop still holds what it writes
ALLOWED = {
    "RammsRobotBaseComponent.cpp": "the robot base: the one place controllers' motor commands pass, gated while a stop is latched",
    "RammsChaosActuationBackend.cpp": "a backend, written only by the robot base",
    "RammsMujocoActuationBackend.cpp": "a backend, written only by the robot base; it keeps a stop in the model itself",
    "RammsArticulationActuationBackend.cpp": "a backend, written only by the robot base",
    "RammsChaosArticulationComponent.cpp": "the Chaos articulation the backend above drives",
    "RammsChaosArticulationComponent.h": "the Chaos articulation the backend above drives",
    "RammsMjActuatorHold.h": "the stop itself, as the MuJoCo backend keeps it in the model",
    "RammsMjEndEffectorController.cpp": "the arm's physics-rate controller: a stop participant (it writes its last commands unchanged while "
                                        "stopped), and the backend pins or switches off its actuators whatever it writes",
    "RammsMjSimControlComponent.cpp": "the simulation's own controls (reset, pause): not a motor",
    "KinovaGen3ControllerComponent.cpp": "the Chaos arm: a stop participant (its joints hold where they are while stopped)",
    "GripperControllerComponent.cpp": "the Chaos gripper: driven only through the control surface, which a stop closes; it keeps its grip",
    "RammpGen1ControllerComponent.cpp": "the lifts without a robot base (constraints driven directly): a robot without a robot base has no stop",
    "RammsDifferentialDriveController.cpp": "the wheels without a robot base (a torque on a bone): a robot without a robot base has no stop",
    "VanDoorComponent.cpp": "a van's door: not a robot's actuator",
}


def main():
    found = {}
    for root in ROOTS:
        for folder, _dirs, files in os.walk(root):
            if os.sep + "Tests" in folder or folder.endswith("Tests"):
                continue  # test rigs write their own made-up backends
            for name in files:
                if not name.endswith((".cpp", ".h")):
                    continue
                path = os.path.join(folder, name)
                with open(path, encoding="utf-8", errors="replace") as handle:
                    lines = [i + 1 for i, line in enumerate(handle) if WRITES.search(line) and not line.lstrip().startswith(("//", "*", "/*"))]
                if lines:
                    found[path.replace(os.sep, "/")] = lines
    bad = 0
    for path in sorted(found):
        name = path.rsplit("/", 1)[-1]
        if name in ALLOWED:
            print("ok    %-70s %d writes: %s" % (path, len(found[path]), ALLOWED[name]))
        else:
            bad += 1
            print("NEW   %-70s lines %s: writes an actuator outside the robot base; make it safe under a stop and list it here"
                  % (path, ", ".join(str(n) for n in found[path][:8])))
    stale = sorted(n for n in ALLOWED if not any(p.endswith("/" + n) for p in found))
    for name in stale:
        print("note  %s is listed and no longer writes anything" % name)
    print("%d files write actuators directly, %d not accounted for" % (len(found), bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
