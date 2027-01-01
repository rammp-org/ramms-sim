# A robot's own controllers, without Unreal

Runs a RAMMS robot's components (its base, drive modes, linkages, seat, curb controllers and level assist) against its MuJoCo model from Python. They are the plugins' C++ files, unchanged. There is no editor and no renderer, one crossing runs per processor core, and the same run gives the same result every time.

[`Scripts/curb_bench`](../../Scripts/curb_bench/README.md) tries thousands of curb crossings with it (`--planner simulated`).

## Set up

On Windows or Linux, without Unreal:

1. A C++20 compiler and CMake: Visual Studio 2022 or later with "Desktop development with C++" (it brings CMake), GCC 13 or Clang 18.
2. The scripts of this repository and three of its plugins. In a checkout of all of RAMMS they are there already; without its assets it is 50 MB:

   ```bash
   git clone --filter=blob:none --sparse https://github.com/rammp-org/ramms-sim && cd ramms-sim
   git sparse-checkout set Scripts mujoco
   git submodule update --init Plugins/RammsCore Plugins/RammsControl Plugins/RammsMujocoSupport
   ```

   The submodules are fetched over SSH. Without a key for GitHub, first: `git config --global url."https://github.com/".insteadOf git@github.com:`
3. Python 3.10 or later with `pip install "mujoco==3.11.*" numpy pyzmq msgpack` (the last two only to talk to Unreal).
4. The robot's folder (below), made once in the editor, by whoever has it. Then it can be copied.

The library is built the first time it is needed, and whenever something of it has changed.

## Use

```bash
# once: the robot, out of Unreal, into Saved/RobotHost/<robot> (rammp_gen1, or any that ramms.Robot takes)
python mujoco/robot_host/export_robot.py <robot>

# then as often as you like, on any machine
python Scripts/curb_bench/curb_bench.py run --planner simulated --scene Saved/RobotHost/<robot> --n 2000 --out Saved/CurbBench/now
```

`export_robot.py` plays the flat curb map with that robot in the editor, takes its settings (`robot.json`) and its model (`scene.xml`, meshes), and leaves the editor as it was: your level open again, nothing saved. It does not begin while a level has changes that are not saved. With no editor open it opens one, and closes it again; one that is open and does not answer is taken to be busy, and is left alone. Without a robot's name it takes the one of the level that is playing. A robot that was there before is replaced once all of the new one is.

The record is of the robot's settings as they were then: make it again when its Blueprint, its tables or its model change. Its C++ needs no new one: what the robot does not set itself is as the C++ has it, as in Unreal (a record without `own` in it is older, and has every setting as it was then: make it again). Unless a setting has another name: the bench then says that the record has one that is not there any more, and stops. **A private robot's folder has its geometry, masses and settings: keep it out of this repository.**

From your own Python:

```python
import mujoco, robot                                  # mujoco/robot_host/robot.py

mujoco.mj_resetDataKeyframe(model, data, 0)           # how it starts. What none of its motors commands (an arm) stays at data.ctrl
r = robot.Robot(robot.build(), model, data, open("robot.json").read())
r.set("CurbNegotiation.Tuning.LegSpeed", 30)          # any property of a component, or a console variable
r.begin()
while data.time < 5:
    r.control("drive.forward", 0.5)                   # a control of its surface, as a gamepad or a script sets it
    r.tick(1 / 16)                                    # a frame: every component ticks on the state as it is
    r.step(63)                                        # its physics: the motors' own loops run before each step
```

`r.negotiate()` asks for the crossing of the curb ahead, `r.state()`, `r.crossing()` and `r.notes()` say how it is, and `r.measured()` has what MuJoCo knows and the robot does not (after `r.meter()`): how far its center of mass is inside the wheels that stand (and for how long it was not), its tilt, how far its heading turned, how much room the wheels had that it carried over the curb, what else touched the ground, whether a wheel ran into the curb's face, how hard its motors worked, and what the rider felt. A check or an array index that would stop the editor raises `RuntimeError`. (In the code that is rammp-mobility's, an index past the end of a `std::vector` ends the program.)

## What is the robot's and what is not

| | |
|---|---|
| The plugins' own code | RammsCore's components, the levelling law and the curb planner and executor it has from [rammp-mobility](https://github.com/rammp-org/rammp-mobility), RammsMujocoSupport's motor backend (speed loops, motion profiles, torque limits at the physics rate), RammsControl's control surface |
| MuJoCo | The model Unreal compiled, on the `mujoco` package's own library |
| Written for this | `Plugins/RammsCore/Tools/CurbBench/shim`: the part of Unreal's Core and Engine they use. `urlab/`: the part of URLab's. `src/robot.cpp`: the frame, the traces, the measuring |
| Not here | Cameras, sensors, the arm's controllers (its joints are held at `data.ctrl`), network, anything drawn, Chaos |

A frame goes as in Unreal with `urlab.LockedFrameSeconds`: the state is published, every component ticks on it, then the frame's physics steps are taken. Traces find the scene's boxes, meshes and height fields (one that begins inside a solid finds its far side, where Unreal's stops at once; the curb's begin well above the ground). A component set to tick slower than its frame ticks every frame here, and the robot's notes say so. Every clock is the simulation's, so nothing depends on how busy the computer is. Planning takes none of it: a plan is there in the frame it is asked for (`Ramms.Curb.PlanInStep`), as in the curb runner's locked runs, where in a level that runs free the robot waits for it, or rolls on, for a tenth of a second or so.

**Next to the editor.** On 2026-12-25 RAMMP Gen2 crossed the 13 [curb maps](../../Scripts/curb_maps/README.md) up and down in both. All 26 crossings came through in both, their times within 0.7 s of each other and mostly within 0.2 s, and until a crossing began its joints were the same to a thousandth of a radian. During one the two drift apart by up to 2 cm: contact is not the same to the last digit in two builds of MuJoCo. So a crossing that only just holds here may not there. Take what the bench finds to the editor ([`Scripts/curb_runner`](../../Scripts/curb_runner/README.md)) before believing it.

## How it is made

- `recording.py` writes many robots' motion into one file for Unreal to play at once (`ramms.RobotReplay`).
- `Plugins/RammsCore/Tools/CurbBench/tools/reflect.py` reads the headers and writes what Unreal's header tool would, as far as it is needed: `StaticClass`, `Super`, enum names, and a visit of every property. That is how a component takes the properties in `robot.json`. What it has no place for is in `r.notes()`: look there after a change.
- A component's data that Unreal would have loaded from an asset comes from the record too (motor and linkage tables).
- A new Unreal or URLab function in these components may need a line in `shim/` or `urlab/`. The build says which.
- One robot at a time in a process: the components keep static tables, as in Unreal.

## Tests

```bash
python -m unittest discover -s mujoco/robot_host/tests
```

A two-wheeled cart, its motor table and three components: it drives at the speed asked, takes a setting, refuses what is none, says what it does not know, and does the same twice. A trolley whose margin, tilt, turn and jolts are known beforehand, for what is measured. And `export_robot.py` with an editor that is made up: what it leaves behind, whatever goes wrong. And RAMMP Gen1 (`mujoco/rammp_gen1`) up and down curbs with light and heavy riders, by its own controller (`test_gen1.py`).
