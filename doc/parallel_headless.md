# Several headless instances

This walks through running several RAMMS instances side by side on one machine, without windows, each driven by its own
client: package once, start N instances, check them, drive them, stop them. Every instance is a process of its own, with
its own robot, ports, log and settings. Cameras still render.

A client steps an instance through the bridge of [URLab](https://github.com/rammp-org/UnrealRoboticsLab), the MuJoCo plugin: it sends the
actuators' controls, the simulation moves exactly as many physics steps as it is told to, and the state comes back in the
reply. So an episode comes out the same however many instances share the machine and however busy it is.

- [Before you start](#before-you-start)
- [1. Package the project](#1-package-the-project)
- [2. Start the instances](#2-start-the-instances)
- [3. Check them](#3-check-them)
- [4. Drive them](#4-drive-them)
- [5. Stop them](#5-stop-them)
- [What each instance has of its own](#what-each-instance-has-of-its-own)
- [Settings](#settings)
- [How many fit](#how-many-fit)
- [From another machine](#from-another-machine)
- [On a Jetson](#on-a-jetson)
- [Troubleshooting](#troubleshooting)

SLURM jobs, containers and data collection are planned, not built:
[Parallel simulation](PARALLEL_SIM_PLAN.md) has the plan and what has been checked so far.

## Before you start

- The project builds and opens on this machine ([Setup by platform](setup/index.md)). For a Linux target, a Windows
  machine with the [cross-compile toolchain](getting_started.md#cross-compile-for-linux-from-windows) does.
- About 10 GB of disk for a package of the two maps used here, and for each instance about 3 GB of RAM and 4 GB of GPU
  memory ([How many fit](#how-many-fit)).
- Python 3.9 or newer for the clients (`python3` on Linux, where this page says `python`), with:

  ```
  pip install pyzmq msgpack numpy
  ```

  The clients need nothing else from this repository than `Scripts/headless`, and can run on another machine.

Run everything below from the repository's root.

## 1. Package the project

Only the maps you need: a map with a MuJoCo robot in it has a bridge. These two are the smallest one (a Kinova Gen3 arm)
and RAMMP Gen1 in front of its curbs, which the rest of this page uses.

**Windows:**

```powershell
powershell -ExecutionPolicy Bypass -File Scripts\package_windows.ps1 -Maps "/Game/Maps/URL/Map_GraspTestURL+/Game/Maps/Map_RammpGen1Curb_URL"
```

The first time, the cook takes a while (25 minutes on the machine below). The package is then in `Packaged\Windows`. To
leave a package that is already there alone, add `-ArchiveDir "$PWD\Packaged\Headless"`, and tell the launcher in the
terminal you start the instances from:

```powershell
$env:RAMMS_PACKAGED = "$PWD\Packaged\Headless\Windows"
```

**Linux, from Windows** (`-Platform LinuxArm64` in both for a Jetson):

```powershell
powershell -ExecutionPolicy Bypass -File Scripts\build_all_linux_cross.ps1
powershell -ExecutionPolicy Bypass -File Scripts\build_linux_cross.ps1 -Package -Maps "/Game/Maps/URL/Map_GraspTestURL+/Game/Maps/Map_RammpGen1Curb_URL"
```

Then take it to the Linux machine, with the scripts (`LinuxArm64` for `Linux` here too):

```powershell
tar -cf ramms-headless.tar Packaged/Linux Scripts/run_headless.sh Scripts/headless
scp ramms-headless.tar USER@HOST:
ssh USER@HOST "mkdir -p ramms && tar -xf ramms-headless.tar -C ramms && chmod +x ramms/Scripts/run_headless.sh ramms/Packaged/*/*.sh"
```

There, `~/ramms` stands for the repository's root. (On Linux with the engine installed, `Scripts/package_linux.sh` makes
the package; it has not been run yet.)

## 2. Start the instances

Three of them, numbered from 0.

**Windows:**

```powershell
0..2 | ForEach-Object {
  Start-Process powershell -WindowStyle Hidden -ArgumentList "-ExecutionPolicy Bypass -File Scripts\run_headless.ps1 -Map Map_RammpGen1Curb_URL -Instance $_"
}
```

**Linux:**

```bash
for i in 0 1 2; do
  nohup Scripts/run_headless.sh Map_RammpGen1Curb_URL $i > inst$i.log 2>&1 &
done
```

Each answers its first client a few seconds later.

## 3. Check them

```
python Scripts/headless/urlab_smoke.py --instances 3 --cameras
```

It waits for every instance, and then, for all of them at once: takes the robot, runs the same seeded episode twice,
renders a frame from each camera, and reads the state stream. A line for each instance, and exit status 0 when all is
well:

```
instance 0  tcp://127.0.0.1:5559  ok, 1600 steps/s, final state e44bf753f1ca
instance 1  tcp://127.0.0.1:5579  ok, 1600 steps/s, final state e44bf753f1ca
instance 2  tcp://127.0.0.1:5599  ok, 1600 steps/s, final state e44bf753f1ca
3 of 3 ok
```

The final states are the same because the episodes are. The first time after a launch, the check of the cameras takes up
to half a minute: the instances are still compiling their shaders. `--instance 1`, without the s, checks one and prints
everything it found as JSON.

## 4. Drive them

`Scripts/headless/example_client.py` drives the chair in every instance, each with another wheel torque, and runs each
episode twice:

```
python Scripts/headless/example_client.py --instances 3
```

```
instance 0:   10 N m a wheel -> x -0.035 m, y +0.008 m, heading -2.0 deg; again: the same; 2208 steps/s
instance 1:   15 N m a wheel -> x +0.235 m, y +0.004 m, heading -3.8 deg; again: the same; 2247 steps/s
instance 2:   20 N m a wheel -> x +0.517 m, y -0.004 m, heading +2.8 deg; again: the same; 2066 steps/s
```

It is the place to start your own loop from. With the small client beside it, one instance takes this much:

```python
from urlab_client import Bridge, port_of

bridge = Bridge("127.0.0.1", port_of(instance=1))
robot = bridge.hello()["articulations"][0]["actor_name"]   # waits for the instance
bridge.call("set_mode", mode="direct")                     # from here on, it moves only when told to
with bridge.take(robot):                                   # this client's controls, not RAMMS's
    bridge.call("reset", seed=0, keyframe_name=robot + "_home")
    for _ in range(100):
        controls = {"control_mode": "raw", "ctrl_map": {"drive_l": 15.0, "drive_r": 15.0}}
        reply = bridge.call("step", n_steps=10, observations="standard", per_articulation={robot: controls})
        state = reply["arts"][robot]                       # qpos, qvel, ctrl, sensors
```

What to know when you write your own:

- **One `Bridge` for each thread, one client for each instance.** The instances have nothing to do with each other, so
  they can run different episodes, at different speeds.
- **Take the robot.** RAMMS's own controllers run on rendered frames, not on physics steps. While they drive the robot,
  an episode need not repeat. `take` claims it, and hands it back when the block ends, also after an error. The chair's
  emergency stop still works while a client has it.
- **Reset to a pose.** `reset` alone gives MuJoCo's default pose, every joint at zero. RAMMP Gen1's own is the `home`
  keyframe.
- **`"control_mode": "raw"` gives you every actuator.** The ones you do not name keep what they had after the reset. A
  physics step is 2 ms, so `n_steps=10` is a 50 Hz controller.
- **Cameras** come with a step that asks for them. The frame is the one after that step:

  ```python
  reply = bridge.call("step", timeout_ms=60000, n_steps=10, include_cameras=True, wait_cameras=True, render="sync",
                      camera_timeout_ms=50000)
  for name, frame in reply["cameras"].items():
      print(name, int(frame["width"]), int(frame["height"]), frame["dtype"])   # "bgra8", or "float32" for depth
  ```

  Once an instance is warm, a frame takes some 30 ms. The first one after a launch takes as long as the shaders do,
  so give it time, once.
- **The scene as a file.** `python Scripts/headless/export_scene.py Saved/scene` saves instance 0's scene, as it was
  compiled, as one MuJoCo model with its meshes, to open without Unreal (`pip install mujoco==3.11.0`). It ends the
  session of a client that is using the instance. [Batched training](batched_training_plan.md) starts from it.
- **`set_mode` with `mode="live"`** lets the simulation run by itself again, in real time. Only then does it publish its
  state stream (the port after the bridge's): in direct mode, the replies have the state.

[Determinism](PARALLEL_SIM_PLAN.md#determinism) has the details. URLab's own Python client,
[urlab_bridge](https://github.com/URLab-Sim/urlab_bridge), has the full set of requests and a gymnasium environment.

## 5. Stop them

**Windows:**

```powershell
Get-CimInstance Win32_Process -Filter "Name LIKE 'Ramms%.exe'" |
  Where-Object CommandLine -like '*-URLabInstanceIndex=*' |
  ForEach-Object { Stop-Process -Id $_.ProcessId }
```

**Linux:**

```bash
pkill -f -- '[-]URLabInstanceIndex='
```

For one instance, put its number and a space after the `=` (`'*-URLabInstanceIndex=1 *'`, `'[-]URLabInstanceIndex=1 '`).
These find the instances that the launchers started and leave an open editor alone.

## What each instance has of its own

| | Instance 0 | Instance 1 | Instance *i* |
|---|---|---|---|
| Bridge (URLab step server) | 5559 | 5579 | 5559 + 20 *i* |
| State stream | 5560 | 5580 | the bridge's + 1 |
| Remote Control, with `RAMMS_REMOTE_CONTROL=1`: HTTP, WebSocket | 30010, 30020 | 30110, 30120 | + 100 *i* |
| RTPS domain, with `RAMMS_RTPS=1` | 46 | 47 | 46 + *i* |
| Folder, in the package | `Instances/inst0` | `Instances/inst1` | `Instances/inst<i>` |

The folder has the instance's `Saved`: its log (`Saved/Logs/Ramms.log`; a Shipping build writes none), config and shared
memory. [Ports](PARALLEL_SIM_PLAN.md#ports-for-headless-and-packaged-runs) lists every port.

Remote Control is for looking into or adjusting a running instance
([Scripting and remote control](remote_and_scripting.md)). RTPS is for robot software, which then meets a robot of its own
in each domain ([Robot software over RTPS](remote_and_scripting.md#robot-software-over-rtps)).

## Settings

Environment variables, read by both launchers when they start an instance:

| Variable | What it does | Default |
|---|---|---|
| `RAMMS_PACKAGED` | The package to run | `Packaged/Windows`, `Packaged/Linux` or `Packaged/LinuxArm64` |
| `RAMMS_INSTANCE_ROOT` | Where the instances' folders go, say on a scratch disk | `Instances` in the package |
| `RAMMS_PORT_BASE` | Instance 0's bridge port, to keep clear of other software or of a second set of instances. The clients take it as `--port-base` | 5559 |
| `RAMMS_REMOTE_CONTROL`, `RAMMS_RTPS` | `1` turns them on | off |
| `RAMMS_FPS` | Each rendered frame moves the game's own clock (RAMMS's controllers, crowds, vehicles) on by one over this, in seconds | 30 |

Anything after the map and the instance's number goes to the game as it is, for example another robot
(`-RammsRobot=<id>`, on the maps that [let you choose](robot_pawn.md)) or `-URLabBindAddress=127.0.0.1`
([below](#from-another-machine)).

## How many fit

Measured on `Map_RammpGen1Curb_URL` with a Development package, on a 24-core Threadripper 9960X with an RTX 5090 (32 GB),
every instance stepped at once in chunks of 10 steps (2026-12-24):

| Instances | Physics steps/s, each | Together | GPU memory, each | RAM, each | CPU / GPU load |
|---|---|---|---|---|---|
| 1 | 3200 | 3200 | 3.9 GB | 2.3 GB | 39 % / 60 % |
| 4 | 1900 | 7700 | 3.9 GB | 2.5 GB | 96 % / 93 % |
| 8 | 1200 | 9900 | 3.4 GB | 2.9 GB | 100 % / 94 % |

500 steps a second is real time. Two things limit it here: past four instances the processor is full, and GPU memory
allows about eight. Every instance goes on rendering its main view, also when no client asks for a camera. Another map
costs something else, so measure yours: `urlab_smoke.py --instances N` prints the rates.

On a machine with several GPUs, `-graphicsadapter=<number>` after the instance's number picks one (not tried yet).

## From another machine

The clients take `--host`, and `Bridge` a host name. Two things to know:

- **Anyone who can reach the bridge's port can drive the robot.** By default it listens on every network interface, and
  has no password. On a shared network, start the instances with `-URLabBindAddress=127.0.0.1` and reach them through an
  SSH tunnel, or let the firewall admit only the machines that should.
- Windows may ask whether to let the game through its firewall. Clients on the same machine work either way.

## On a Jetson

A LinuxArm64 package runs three instances of the RAMMP Gen1 map at once on an AGX Orin, each at about 1000 steps a
second.
What is different there:

- Ubuntu 22.04's Vulkan loader is too old. Build a newer one, and put it first:
  `export LD_LIBRARY_PATH=~/Vulkan-Loader/build/loader`
  ([ARM64 Linux](getting_started.md#cross-compile-for-linux-from-windows)).
- No Remote Control and no ray tracing. ToF and sonar fall back to CPU traces, and cameras are lit differently than on a
  PC: do not mix the two in one data set.
- A camera's frame takes some 130 ms.
- Its instances agree with each other bit for bit, but not with a PC's: the same episode ends some millimetres apart.

## Troubleshooting

| What you see | Why, and what to do |
|---|---|
| `no simulation within 120 s (last: … no reply to hello)` | Nothing listens on that port. Look at the instance's log for the reason; check `RAMMS_PORT_BASE` against `--port-base`. |
| `… this map has no URLab simulation running` | The map has no MuJoCo robot, or is not in the package (the game then opens its default map). Package it, or check the name. |
| `packaged build not found` | Set `RAMMS_PACKAGED` to the folder that has `Ramms.exe` or `Ramms.sh` in it. |
| `holds more than one build` | A Development and a Shipping package in one folder. Give each its own `-ArchiveDir`. |
| `claim_control: control_claimed (… already owned by …)` | Another client has the robot, or had it and was killed before it could hand it back. Then take it all the same: `bridge.take(robot, force=True)`, or `--force` for the smoke test. |
| `FAILED: camera_frames` just after the launch | The shaders took longer than the client waits. Run it again, or with a longer `--rpc-timeout`. |
| `FAILED: repeatable` with `--observe` | Expected: without the robot taken, RAMMS's controllers drive it, on rendered frames. |
| `"model_check": "skipped…"` | The `mujoco` Python package has another version than the simulator. Nothing else depends on it. |
| The chair settles by 2 cm when a client hands it back | RAMMS commands its legs again, at once. Its wheels may push against their brakes until the next drive command. |
| Colours or lighting differ between machines | Another shader model or no ray tracing. Collect one data set on one kind of machine. |
