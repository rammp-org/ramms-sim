# Features

<sub>[README](../README.md) · [Getting started](getting_started.md) · [Features](features.md) · [Controls and input](controls.md) · [Scripting and remote control](remote_and_scripting.md) · [World generation](world_generation.md)</sub>

What each part of the simulator does, with the components to look for and links to the plugin READMEs that go deeper.

- [Mobile robotic base (RAMMP Gen1)](#mobile-robotic-base-rammp-gen1)
- [Kinova Gen3 manipulator](#kinova-gen-3-manipulator)
- [Physics backends](#physics-backends)
- [Accessible van with ramp](#accessible-van-with-ramp)
- [Sensor simulation](#sensor-simulation)
- [Camera capture system](#camera-capture-system)
- [Real-time streaming](#real-time-streaming)
- [Robot software over RTPS](#robot-software-over-rtps)
- [Control surface, UI and input](#control-surface-ui-and-input)
- [Pedestrian crowds](#pedestrian-crowds)
- [World generation](#world-generation-procedural-randomized-environments)
- [URDF interoperability](#urdf-interoperability)
- [Example environments](#example-environments)

## Mobile Robotic Base (RAMMP Gen1)

Complete simulation of the RAMMP Gen1 powered wheelchair base:
- Differential drive with torque and velocity control modes
- PID feedback, slip modeling, and odometry tracking
- Front and rear caster arm articulation
- A lift (motor swing arms) that raises and tilts the base, and drive wheels
  that slide fore and aft for front-, mid- and rear-wheel drive
- A parking brake that brings a stopped chair to rest and holds it on ramps
- Configurable motor parameters (max RPM, torque curves, braking)

**Components:** `URammsDifferentialDriveController`, `URammpGen1ControllerComponent`,
`URammsDifferentialDriveLibrary`

RAMMP Gen1 also runs on MuJoCo from its own MJCF (`BP_RammpGen1PoweredFront_Ramms`,
`mujoco/rammp_gen1`), with the seat, its occupant and the Gen3 arm. That pawn adds:
- **Curb crossings**: the `curb` drive mode climbs and descends a curb under the
  rider's stick, in the real robot's rolling sequence or stop-and-step, with curb
  assist starting a crossing as the robot drives up to a curb
  (`URammsRammpGen1CurbController`; public maps in `/Game/Maps/Curb`).
- **Level assist**: the lifts keep the rider level on sloping ground
  (`URammsLevelAssistComponent`; maps in `/Game/Maps/Level`).

Both pawns have **the three stops**: the normal stop, the emergency stop and a
simulated power loss, as every robot with a robot base does.

Driving all of this, and the drive modes (differential, curb, and on the RAMMP
Gen2 pawns holonomic and low-level), is in [Controls and input](controls.md); which robot
starts in a level, and how to pick another, in
[Robot pawns and game modes](robot_pawn.md).

## Kinova Gen 3 Manipulator

Physics-based 7-DOF Kinova Gen3 with a Robotiq 2F-85 gripper (the skeletal mesh
asset is named `gen3_6dof`, but the arm is the 7-DOF variant):
- Skeletal mesh with per-joint physics constraints
- Three IK solver algorithms: **DLS** (Damped Least Squares), **FABRIK**
  (per-joint scalar DLS), and **CCD** (Cyclic Coordinate Descent)
- Joint, end-effector, position, velocity, and torque control modes
- Two-finger adaptive gripper with open/close/toggle state machine
- Null-space optimization for preferred poses

**Components:** `UKinovaGen3ControllerComponent`,
`UGripperControllerComponent`, `URammsIKLibrary`

See the [RammsCore README](https://github.com/rammp-org/ramms-core#readme) for detailed IK solver
documentation and tuning guides.

## Physics Backends

Controllers never touch physics directly. A robot carries one
`URammsRobotBaseComponent`, which loads a motor registry (a DataTable of motor
ids, types and ranges) and resolves a backend once; every drive, lift and
linkage controller then commands motors by id. The same controllers run on:

- **Chaos** skeletal bodies (the default `BP_RammpGen1_Ramms`), with async physics
  at a fixed 10 ms step, constraint-motor brakes and slope holding.
- **MuJoCo** through URLab (`BP_RammpGen1PoweredFront_Ramms`, RAMMP Gen1 on its
  own MJCF; `BP_Gen3_Mujoco`; and the Chaos chair with a MuJoCo arm,
  `BP_RammpGen1_Mujoco`), with MJCF import, 40+ sensors and record/replay.
- **Newton** (experimental): URLab's MuJoCo data model stepped by an
  out-of-process [Newton](https://github.com/newton-physics/newton) worker on
  NVIDIA Warp, for loose objects and a plain URLab arm. A robot with brakes,
  stops or torque limits stays on MuJoCo, because Newton would not see them
  ([how it decides](https://github.com/rammp-org/ramms-newton-physics#readme)).

<p align="center"><img src="images/newton_gen3_unreal.gif" width="420" alt="A Kinova Gen3 stepped by the Newton worker inside Unreal"></p>

A URLab articulation (a robot or an articulated SimReady object) is one asset for
MuJoCo and Chaos: RammsMujocoSupport builds Chaos bodies and joints from its
compiled MJCF. A level picks the engine with an `ARammsPhysicsSettings` actor
(**Auto**, **MuJoCo** or **Chaos**), and a run can override it with
`-RammsPhysics=MuJoCo|Chaos` or `ramms.Physics.Engine`, so the same level runs
on either without changing its assets. Below, the same doors and drawers under
the same controller on both engines
(`Scripts/pie_tests/chaos_articulation/simready_open.py`):

<p align="center"><img src="images/chaos_backend/simready_showroom_mujoco_vs_chaos.webp" width="820" alt="Ten articulated SimReady assets opening and closing their doors, drawers and lids, on MuJoCo (left) and Chaos (right)"></p>

Not every robot feature runs on every engine yet: curb crossings, the stops'
physics-rate holds and level assist are checked on MuJoCo only. The
[Engine support](chaos_physics_backend_plan.md#engine-support) table says which run
where.

See [Robot base component: design](base_component_controls.md),
[Robot pawns and game modes](robot_pawn.md),
[Chaos physics backend](chaos_physics_backend_plan.md),
[MuJoCo simulation: open work](mujoco_sim_roadmap.md) and the
[RammsMujocoSupport README](https://github.com/rammp-org/ramms-mujoco-support#readme).

## Accessible Van with Ramp

Articulated accessible van system:
- Controllable van door with keyframe animation
- Articulated van ramp with realistic physics and easing curves

**Components:** `UVanDoorComponent`, `UVanRampComponent`

**Credits:** Custom modification of CC-licensed base model: "Volkswagen ID.
BUZZ" (https://skfb.ly/oTs6B) by Sloftm_Carz, licensed under
[CC-BY 4.0](http://creativecommons.org/licenses/by/4.0/).

## Sensor Simulation

Three sensor types with configurable noise, bias, update rate, and debug
visualization:

| Sensor | Component | Description |
|--------|-----------|-------------|
| **Time-of-Flight** | `URammsToFSensorComponent` | Single-point or NxM grid distance sensor (modeled after VL53L0X / VL53L5CX). GPU or CPU ray tracing. |
| **Sonar / RADAR** | `URammsSonarSensorComponent` | Cone-beam distance sensor with golden-angle spiral ray distribution. GPU or CPU ray tracing. |
| **IMU** | `URammsIMUSensorComponent` | Accelerometer + gyroscope + orientation. Supports gravity, EMA filtering, dead-bands, bias, and noise. |

The ToF and Sonar sensors support **GPU-accelerated ray tracing** via a
compute shader with DXR inline ray tracing (`TraceRayInline`). The GPU path:
- Uses hardware RT cores when available, software ray tracing otherwise
- Falls back automatically to CPU `LineTrace` when GPU is unavailable
- Is controlled per-component via `bUseGPURayTracing` (default: on)
- Shows as `RammsSensorTraceDispatch` in `stat gpu` for profiling

All sensors fire along their local **+X axis** and provide shape
visualization in the editor viewport (frustum for ToF grid, line for ToF
single-point, cone for sonar) with configurable colors and filled planes.

See the [RammsCore README](https://github.com/rammp-org/ramms-core#readme) for detailed sensor
configuration and GPU ray tracing setup.

## Camera Capture System

Production-grade multi-camera capture for simulation and research:

- **Custom camera intrinsics** — Pixel-based parameters (fx, fy, cx, cy)
  for precise real-world camera matching
- **Reusable presets** — Data Assets for sensor profiles (e.g.,
  `DA_RealSense_D435`)
- **Multi-modal output** — RGB, depth (in alpha channel), and motion vectors
  as 32-bit float EXR files with per-frame JSON metadata
- **Semantic segmentation** — a class mask per camera from the custom-depth
  stencil: 8-bit fine and coarse class PNGs per frame, with the class table
  (`segmentation_classes.csv` / `.json`) beside them. Generated worlds come
  labelled (palette slots, surfaces, procedural pieces); pedestrians are
  `Person` and the robot `Robot`. 149 fine classes roll up to 29 coarse ones
  (`Config/DefaultGame.ini`). The camera capture panel's **Classes** button
  turns it on and adds fine and coarse class views, with the class under the
  pointer named below the feed. See
  [Scripts/pie_tests/camera_capture/SEGMENTATION.md](../Scripts/pie_tests/camera_capture/SEGMENTATION.md).
- **Frustum visualization** — Editor viewport shape with filled translucent
  planes

**Components:** `UIntrinsicSceneCaptureComponent2D`, `UCaptureComponent`,
`ACameraCaptureManager`

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="images/readme/segmentation_downtown.webp" width="100%" alt="Walking a generated downtown sidewalk: colour, fine classes and coarse classes"><br>
      <sub>Downtown: colour, fine classes, coarse classes.</sub>
    </td>
    <td width="50%" valign="top">
      <img src="images/readme/segmentation_mainstreet.webp" width="100%" alt="Walking a park path on the generated main street: colour, fine classes and coarse classes"><br>
      <sub>Main street square: foliage is cut out leaf by leaf, pedestrians come out whole.</sub>
    </td>
  </tr>
</table>

<p align="center">
  <img src="images/readme/camera_capture_classes.jpg" width="90%" alt="The camera capture panel showing the fine class view, the coarse class view and colour"><br>
  <sub>The camera capture panel: <b>Classes</b>, <b>Coarse</b> and <b>Colour</b> views of the same camera.</sub>
</p>

## Real-Time Streaming

Binary streaming over TCP for external tools and controllers:

- **RMSS protocol** with 32-byte header + JSON metadata + binary payload
- **Message types:** Image data, depth frames, motion vectors, point clouds,
  subscribe/unsubscribe, ping/ack
- **Compression:** None, LZ4, JPEG, or PNG
- **Default port:** 30030

**Components:** `URammsStreamSourceComponent`, `URammsStreamSinkComponent`,
`URammsStreamingSubsystem`

## Robot Software over RTPS

The [RammsRtps](https://github.com/rammp-org/ramms-rtps#readme) plugin joins
an RTPS (DDS) network with [espp](https://github.com/esp-cpp/espp)'s RTPS
stack, using the RAMMP robots' own topic names and message types from
[rammp-rtps](https://github.com/rammp-org/rammp-rtps). Code built on espp, or
a ROS 2 node, connects to the simulator as it would to the robot, with no
bridge.

- **Base topics:** with RTPS on, the possessed robot publishes `rt/base/odom`
  (`nav_msgs/Odometry`), `rt/tf` and `rt/base/imu` (`sensor_msgs/Imu`) at
  50 Hz, as the real robot's base does, on DDS domain 46 (the real robots use
  domain 0). When possession moves to another robot, the topics move with it.
- **Your own endpoints:** RTPS Publisher, Subscriber and Service Server
  components and the Call RTPS Service node, on any actor, with a RAMMP
  message struct, your own C++ struct or a Blueprint struct (Python can use
  JSON).
- **Interface profiles:** a robot's endpoints as a data asset, each with a
  binding that moves data between the robot and the message, run on the
  robot by an RTPS Interface component.
- **Who starts it:** the plugin starts nothing itself; RAMMS starts it
  (`Source/Ramms/RammsRobotRtps.h`) when **Start RTPS** is on or with
  `-RammsRtps`. Off by default.

It needs its native library built per platform
([Getting started](getting_started.md#3-build-the-rtps-plugins-native-library));
setup, settings and the topics in detail are in
[Robot software over RTPS](remote_and_scripting.md#robot-software-over-rtps).

## Control Surface, UI and Input

A robot **describes** the controls it offers as a control surface (`RammsControl`):
ids such as `drive.forward`, `lift.front_caster_swing_arm`, `arm.up`,
`gripper.close` and `camera.next`, each with a kind, units and a range. Every
input source drives that description through one sink with source
arbitration, so nothing hard-codes a key map or a motor name:

- **In-game panels** (`RammsUI`): floating drive joystick, caster and lift
  sliders, arm pad, camera-capture (colour, depth, motion and class views) and
  status panels, generated from the surface.
  The sim uses the plugin's Sim look (`Look=Sim` under
  `[/Script/RammsUI.RammsControlHUDSettings]` in `Config/DefaultGame.ini`): the
  robot panel in tabs, one-line rows, a status strip, and prompts for what
  the robot wants of the user. Remove the line for the Classic look.
- **Keyboard, gamepad and Enhanced Input** maps bound to control ids.
- **RammsAccess**: BCI (OpenBCI Galea), pointer / HID devices (head mice, eye
  gaze) and assistive switches, sent as a versioned intent stream over UDP with
  a silence watchdog and an e-stop latch.
- **Remote clients**: ramms-tools over the Remote Control API, the MCP toolset,
  and Pixel Streaming.

Keys, gamepad, the HUD, drive modes, curb and level assist, the stops and every
control id: [Controls and input](controls.md). How it was designed:
[UI panels and input](ui_input_refactor_plan.md) and
[Holonomic drive and position pad](holonomic_drive_and_position_pad.md).

## Pedestrian Crowds

`RammsCrowd` spawns Mass Entity pedestrians (City Sample Crowds meshes) on
ZoneGraph lanes and NavMesh. They follow lanes, steer and avoid each other and
the robot, and react to it through a stimulus registry: aware, react and
startle zones with hysteresis and a closing-speed rule, tuned per kind in data
assets. The robot pawn is mirrored into Mass so crowds see it without a
character capsule, and its footprint is a hard boundary they walk around. They
plan a pass a few metres out, keeping right when they meet the chair head-on,
turn gently, leave a comfortable gap and slow down alongside it; a parked chair
startles nobody, one driving at them does.
The generated worlds place crowds on their sidewalks.

Each pedestrian is animated by `URammsCrowdAnimInstance` from
`Content/NPCs/DA_CrowdAnimSet`: a walk and idle for their body type, sometimes
a phone, cup, backpack, briefcase or purse in hand, and forward, brisk and
directional walks blended by travel direction and played at the rate that keeps
their feet planted. They turn their heads toward the chair's user once they
notice it and flinch when startled or bumped. See
the [RammsCrowd README](https://github.com/rammp-org/ramms-crowd#readme) and [CUSTOMIZATION.md](https://github.com/rammp-org/ramms-crowd/blob/main/doc/CUSTOMIZATION.md).

## World Generation (procedural, randomized environments)

The `RammsWorldGen` plugin generates pedestrian / wheelchair environments from
a preset and a seed on UE 5.8 PCG — downtown streets with curb ramps and
crosswalks, building entrances (level, stepped, ramped), street furniture and
hazards, suburban lots and parks, and indoor floor plans with doors and
furniture — and emits a ground-truth manifest of routes, clear widths and
accessibility violations per world. `NonCompliance` dials how often features
are generated broken on purpose.

<table>
  <tr>
    <td width="25%" valign="top"><img src="images/readme/world_downtown.jpg" alt="Generated downtown"><br><sub><b>Downtown</b>: street grid, crosswalks, curb ramps</sub></td>
    <td width="25%" valign="top"><img src="images/readme/world_mainstreet.jpg" alt="Generated main street"><br><sub><b>Main street</b>: street parking, a green square</sub></td>
    <td width="25%" valign="top"><img src="images/readme/world_suburban.jpg" alt="Generated suburb"><br><sub><b>Suburban</b>: lots, lawns, a pocket park</sub></td>
    <td width="25%" valign="top"><img src="images/readme/world_park.jpg" alt="Generated park"><br><sub><b>Park</b>: paths, benches, a pond, hills</sub></td>
  </tr>
  <tr>
    <td width="25%" valign="top"><img src="images/readme/world_home.jpg" alt="Generated home interior"><br><sub><b>Home</b>: rooms, doors, thresholds, furniture</sub></td>
    <td width="25%" valign="top"><img src="images/readme/world_office.jpg" alt="Generated office interior"><br><sub><b>Office</b>: corridors, offices, desks</sub></td>
    <td width="25%" valign="top"><img src="images/readme/world_store.jpg" alt="Generated store interior"><br><sub><b>Store</b>: aisles and shelving</sub></td>
    <td width="25%" valign="top"><img src="images/readme/world_plan.jpg" alt="A generated suburb from above"><br><sub><b>From above</b>: a suburban block plan</sub></td>
  </tr>
</table>

```
python Scripts/editor_remote_exec.py --file Scripts/worldgen/build_assets.py   # palette, profile, presets, graphs from code
python Scripts/editor_remote_exec.py --file Scripts/worldgen/build_levels.py   # the Map_Gen_* example levels
```

Then open a `/Game/Maps/Gen/Map_Gen_*` level, pick a seed on `WorldGenerator`,
**Regenerate**. The MCP server exposes it as the `RammsWorldGenToolset`
(`worldgen_generate`, `worldgen_randomize`, `worldgen_manifest`, ...), and
ramms-tools as `ramms-worldgen` / `ramms_tools.worldgen` (`ramms-worldgen
generate --preset PRE_Downtown --seed 42`, `ramms-worldgen manifest --issues`,
`ramms-worldgen batch --preset PRE_Park --seeds 1-50 --out data/park`).
See [world_generation.md](world_generation.md) and the
[RammsWorldGen README](https://github.com/rammp-org/ramms-worldgen#readme).

A generated world runs on MuJoCo too: on a MuJoCo level its surfaces, curbs, ramps
and props are exported exactly as MuJoCo world geoms (boxes, convex hulls and height
fields), so a curb face stays a vertical step and each surface keeps its friction
([design](worldgen_mujoco_export.md), and the RammsMujocoSupport README's
[Generated worlds in MuJoCo](https://github.com/rammp-org/ramms-mujoco-support#generated-worlds-in-mujoco)).

On the SimReady palette, articulated assets (cabinets, chests of drawers, ranges,
vanities, washers, bins) are placed as URLab articulations whose doors and
drawers open, on MuJoCo or Chaos as the level's `ARammsPhysicsSettings` says
(`Scripts/worldgen/simready_level.py`; see [Articulated SimReady assets in
generated levels](https://github.com/rammp-org/ramms-worldgen#articulated-simready-assets-in-generated-levels) in the RammsWorldGen README):

<p align="center"><img src="images/chaos_backend/simready_home_overview.jpg" width="400" alt="A generated home on the SimReady palette, from above"> <img src="images/chaos_backend/simready_home_mujoco_vs_chaos.webp" width="420" alt="The generated home's kitchen cabinets and range opening and closing, on MuJoCo (left) and Chaos (right)"></p>

A hand-dressed showcase level (`Scripts/pie_tests/chaos_articulation/simready_showcase.py`) furnishes a whole
home around 20 of these articulations: an L-shaped kitchen with an island, a breakfast nook, living room, bedroom,
bath, laundry and a porch. Here it is on Chaos with `simready_open.py`'s camera paths:

<p align="center"><img src="images/chaos_backend/simready_showcase_overview.webp" width="420" alt="The SimReady showcase home from above, its fridge, cabinets, range, microwave, washer, vanity, chest of drawers and bins opening in turn on Chaos"> <img src="images/chaos_backend/simready_showcase_kitchen.webp" width="420" alt="The showcase kitchen: fridge, range, microwave, wall cabinets and the island's drawers and doors opening on Chaos"></p>

For a robot's sensors, `SC_ENCLOSED` closes the showcase up: a front wall with a front door and windows, a ceiling
with lights, and hinged doors that open and close. The doors come from `ramms_worldgen.doors`, door-leaf meshes
turned into URLab articulations. For generated levels, `simready_level.py`'s `SL_DOORS` and `SL_CEILING` do the
same:

<p align="center"><img src="images/chaos_backend/simready_showcase_doors.webp" width="420" alt="Inside the closed-up showcase home: the front, bathroom and bedroom doors opening and closing on Chaos"></p>

## URDF Interoperability

RammsCore ships bidirectional URDF (Unified Robot Description Format)
conversion for interoperability with ROS, MoveIt, PyBullet, MuJoCo and other
robotics tools: export a Physics Asset (e.g. the Kinova Gen3 arm or the RAMMP Gen1
base) to `<ProjectDir>/urdf/<asset>.urdf`, or import a URDF into a Physics
Asset. The scripts run inside the UE Editor Python console. See the
[RammsCore README](https://github.com/rammp-org/ramms-core#urdf-export--import) for
detailed usage.

## Example Environments

This repository does not include all example environments to keep the
repository size manageable. Additional environments and assets can be
downloaded for free using the **Fab plugin** within Unreal Engine — see
[Download content packs from Fab](getting_started.md#4-download-content-packs-from-fab).
