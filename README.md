<h1 align="center">RAMMS-Sim</h1>

<p align="center">
  <b>Robotic Assistive Mobility and Manipulation Simulation</b><br>
  A physics-based Unreal Engine 5.8 simulator for wheelchair-mounted robots:
  a powered wheelchair base with a lift and articulated casters, a Kinova Gen3
  arm with a Robotiq 2F-85 gripper, and the sidewalks, curb ramps, parks, homes,
  offices and stores they have to work in.
</p>

<p align="center">
  <img alt="Unreal Engine 5.8" src="https://img.shields.io/badge/Unreal%20Engine-5.8-0E1128?logo=unrealengine&logoColor=white">
  <img alt="Platforms" src="https://img.shields.io/badge/platforms-Windows%20%7C%20Linux%20%7C%20macOS-4c8eda">
  <img alt="Physics" src="https://img.shields.io/badge/physics-Chaos%20%7C%20MuJoCo%20%7C%20Newton-7a42f4">
  <img alt="Interfaces" src="https://img.shields.io/badge/drive%20it%20from-Python%20%7C%20browser%20%7C%20BCI%20%7C%20MCP-2ea44f">
</p>

<p align="center">
  <img src="doc/images/readme/hero.webp" width="100%" alt="RAMMP Gen1, with its rider and Kinova arm, climbing a 15 cm curb by itself on a generated downtown street">
</p>

<p align="center">
  <a href="#highlights">Highlights</a> ·
  <a href="#whats-inside">What's inside</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#documentation">Documentation</a> ·
  <a href="#plugins">Plugins</a> ·
  <a href="#whats-next">What's next</a>
</p>

## Highlights

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="doc/images/readme/worldgen_seeds.webp" width="100%" alt="One suburban preset regenerated with eight different seeds"><br>
      <b>Procedural, seed-driven worlds.</b> Streets, curb ramps, crosswalks,
      parks, homes, offices and stores built on PCG from a preset and a seed,
      each with a ground-truth accessibility manifest.
    </td>
    <td width="50%" valign="top">
      <img src="doc/images/readme/camera_views.webp" width="100%" alt="The seat, wrist and Orbbec Gemini cameras, with depth, class segmentation and motion vectors, recorded together while the chair drives"><br>
      <b>Every camera on the robot.</b> The seat view plus the wrist and Orbbec
      Gemini cameras (the LUCI cameras sit alongside), each with its real
      intrinsics and mounting, rendering RGB, depth, class segmentation and
      motion vectors.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="doc/images/readme/base_actuators.webp" width="100%" alt="The wheelchair base swinging its casters, lifting its seat and sliding its drive wheels"><br>
      <b>An articulated base, not a box on wheels.</b> Differential drive,
      front and rear caster swing arms, a lift that raises and tilts the seat
      base, and drive wheels that slide fore and aft, each a motor you can
      command, on a 46-body physics model that holds still on slopes.
    </td>
    <td width="50%" valign="top">
      <img src="doc/images/readme/arm_gripper.webp" width="100%" alt="The Kinova Gen3 arm reaching and the 2F-85 gripper closing"><br>
      <b>A physics-driven arm and gripper.</b> Kinova Gen3 with DLS, FABRIK and
      CCD inverse kinematics, end-effector teleoperation and a Robotiq 2F-85,
      with link masses from the manufacturer's data.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="doc/images/readme/crowd.webp" width="100%" alt="The chair driving across a plaza while pedestrians walk around it"><br>
      <b>People who notice the robot.</b> Mass Entity pedestrians walk lanes
      around the chair, avoid it, turn to look at it and flinch when it comes
      too close, each with their own walk, idle and phone, cup or bag, in test
      plazas and on the generated sidewalks.
    </td>
    <td width="50%" valign="top">
      <img src="doc/images/readme/ui_panels.jpg" width="100%" alt="The in-game control panels: drive joystick, caster and lift sliders, camera capture"><br>
      <b>Drive it from anywhere.</b> In-game panels generated from the
      robot's own control surface, keyboard and gamepad, Python over Remote
      Control, a browser over Pixel Streaming, BCI and switch input, or an AI
      assistant over MCP.
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <img src="doc/images/chaos_backend/simready_showcase_overview.webp" width="100%" alt="The SimReady showcase home from above, its fridge, cabinets, range, microwave, washer, vanity, chest of drawers and bins opening in turn on Chaos"><br>
      <b>Homes whose doors and drawers open.</b> A furnished showcase home with
      20 articulated SimReady appliances and cabinets (fridge, range, washer,
      vanity, drawers, bins), and hinged doors and a ceiling when it is closed
      up for a robot's sensors.
    </td>
    <td width="50%" valign="top">
      <img src="doc/images/chaos_backend/simready_showroom_mujoco_vs_chaos.webp" width="100%" alt="Ten articulated SimReady assets opening and closing their doors, drawers and lids, on MuJoCo (left) and Chaos (right)"><br>
      <b>One asset, MuJoCo or Chaos.</b> Robots and articulated objects are
      authored once as MJCF and run on either engine, chosen per level or per
      run, under the same controllers.
    </td>
  </tr>
</table>

## What's inside

**Robots and physics**
- **RAMMP Gen1 powered wheelchair base**: differential drive with torque and velocity
  modes, odometry, front/rear caster swing arms, a lift that raises and tilts
  the base, and drive wheels that slide fore and aft for front-, mid- and
  rear-wheel drive. A parking brake brings a stopped chair to
  rest and holds it on ramps.
- **Kinova Gen3 arm and Robotiq 2F-85 gripper**: a skeletal arm on per-joint
  physics constraints; joint, end-effector, velocity and torque control; three IK
  solvers with null-space preferred poses; realistic link masses.
- **One robot model, three physics engines**: every controller drives motors by
  id through `RammsRobotBaseComponent`, which resolves a backend once: Chaos
  skeletal bodies, MuJoCo through
  [UnrealRoboticsLab](https://github.com/rammp-org/UnrealRoboticsLab), or the
  experimental [Newton](https://github.com/newton-physics/newton) worker.
- **A seated person and other robots**: an operator seated in the chair,
  the RAMMP Gen2 lift-drive research platforms (holonomic and linkage), an accessible van with an
  articulated ramp, and an ADA door.

**Sensing**
- **Calibrated cameras**: pixel intrinsics (fx, fy, cx, cy) and reusable sensor
  presets (e.g. RealSense D435) on cameras mounted where the real Orbbec Gemini,
  LUCI and wrist cameras sit, writing 32-bit EXR RGB + depth + motion vectors
  with per-frame JSON metadata, and fine and coarse class segmentation masks.
- **GPU ray-traced range sensors**: time-of-flight (single point like the
  VL53L0X or an NxM grid like the VL53L5CX) and sonar cones traced inline on RT cores, plus an IMU with
  noise, bias and filtering.
- **Streaming out**: the RMSS binary protocol streams RGB, depth, RGB-D, motion
  and point clouds over TCP to Python or ROS tooling.

**Worlds and people**
- **RammsWorldGen**: seed-driven downtown, main-street, suburban, park, home,
  office and store levels on UE 5.8 PCG, with curb ramps, entrances (level,
  stepped, ramped), hazards and a `NonCompliance` dial that breaks features on
  purpose. Every world exports a manifest of routes, clear widths and
  accessibility violations.
- **RammsCrowd**: Mass Entity pedestrians on ZoneGraph lanes that avoid the
  robot and react to it in aware, react and startle zones, animated with
  body-type walk and idle variants, carried props, directional walks played at
  the speed their feet need, head look-at and bump reactions.
- **Articulated interiors**: NVIDIA SimReady cabinets, drawers and appliances
  placed as URLab articulations whose doors and drawers open on MuJoCo or
  Chaos, in generated homes and a furnished showcase home, with hinged doors
  and ceilings for closed-up levels.

**Ways in**
- **Control surface**: a robot describes its controls (`drive.forward`,
  `lift.*`, `arm.*`, `gripper.*`, `camera.*`), and every input source drives
  that description, with arbitration between them.
- **In-game UI**: floating panels, joysticks and sliders built from that
  description, plus camera-capture and status panels.
- **RammsAccess**: alternative-access input (BCI, head mice, eye gaze, switches)
  normalized into one intent stream with a watchdog and e-stop.
- **Remote**: [ramms-tools](https://github.com/rammp-org/ramms-tools) CLIs and
  a Python library over the Remote Control API, Pixel Streaming to any browser
  (WASD and touch), and an in-editor MCP server with a RAMMS toolset for AI
  assistants.
- **Robot software over RTPS**: the [RammsRtps](https://github.com/rammp-org/ramms-rtps)
  plugin joins an RTPS (DDS) network with the RAMMP robots' own topic names
  and message types ([rammp-rtps](https://github.com/rammp-org/rammp-rtps)),
  so code built on [espp](https://github.com/esp-cpp/espp), or a ROS 2 node,
  connects to the simulator as it would to the robot, with no bridge. The
  possessed robot publishes its base odometry, TF and IMU; robots and levels
  add publishers, subscribers and services of their own from C++, Blueprint
  or Python. Off by default.

**Scale and testing**
- Headless rendering builds for Linux, cross-compiled from Windows, with a
  container definition for GPU clusters.
- Play-in-Editor suites for the Chaos and MuJoCo bases (drive, turn, lift,
  arm, stopping on a ramp, remote access), camera capture, the seat, teleop and
  Newton, a mini-golf course where a Gen3 putts a free ball under MuJoCo, plus
  C++ automation tests.

Each of these is described in more depth in [Features](doc/features.md).

## Quick start

You need Unreal Engine 5.8 and the C++ toolchain it builds with (Windows:
Visual Studio 2026, or 2022 17.14 kept up to date; macOS 14 or later: Xcode
15.2 or later; Linux: the engine's bundled clang), CMake 3.24+, and a GPU
with ray tracing; see [Prerequisites](doc/getting_started.md#prerequisites).

```bash
git clone --recursive https://github.com/rammp-org/ramms-sim.git
cd ramms-sim
```

Before the first build, compile URLab's native dependencies (MuJoCo, CoACD,
libzmq) and its ProtoSpec. On Windows, from the repository root:

```powershell
.\Plugins\unreal-robotics-lab\third_party\build_all.ps1
.\Plugins\unreal-robotics-lab\protospec\build.ps1
```

For RTPS (robot software talking to the sim), also build the RTPS plugin's
native library; without it the project builds with RTPS left out. On
Windows, from the repository root:

```powershell
powershell -ExecutionPolicy Bypass -File Scripts\build_rtps_native.ps1
```

On macOS or Linux, run the setup script from the repository root instead of
the Windows commands above, with `UE_ROOT` pointing at your engine; it builds
the RTPS library too. It defaults to the macOS install path, so on Linux it has to be
set:

```bash
UE_ROOT="/Users/Shared/Epic Games/UE_5.8" Scripts/setup_urlab.sh   # macOS
UE_ROOT="$HOME/UnrealEngine" Scripts/setup_urlab.sh                # Linux: your UE 5.8 root
```

Then claim the free Fab packs the crowd and example maps use (City Sample
Crowds at least), and open `Ramms.uproject` in UE 5.8.

Step-by-step setup guides for [Windows](doc/setup/windows.md),
[macOS](doc/setup/macos.md) and [Linux](doc/setup/linux.md) start from
installing the engine; on Linux that includes Epic's separate Fab plugin
download. [Getting started](doc/getting_started.md) has each step in full,
plus command-line builds, packaging, Linux cross-compiles, configuration and
[troubleshooting](doc/getting_started.md#troubleshooting) by error message.

## Documentation

The guides, plans and design records in [`doc/`](doc) are also published, with search, on the RAMMP docs site at <https://rammp-org.github.io/ramms/>.

| Guide | What's in it |
|-------|--------------|
| [Setup by platform](doc/setup/index.md) | Step by step on [Windows](doc/setup/windows.md), [macOS](doc/setup/macos.md) and [Linux](doc/setup/linux.md): the engine (on Linux, with its separate Fab plugin), the toolchain, the native libraries, building, and adding the Fab content |
| [Getting started](doc/getting_started.md) | Prerequisites, installation, the URLab fork, the RTPS native library, Fab packs, command-line builds and packaging, Linux cross-compiles, repository layout, renderer, game and RTPS settings, code style, submodule updates, automation tests, troubleshooting |
| [Features](doc/features.md) | The RAMMP Gen1 base (Chaos, and MuJoCo with curb crossings and level assist), Kinova Gen3 arm, physics backends, van, sensors, camera capture and segmentation, streaming, robot software over RTPS, control surface and input, crowds, world generation and SimReady articulations, URDF |
| [Controls and input](doc/controls.md) | What each robot offers, keys and gamepad, the HUD, drive modes, the position pad, curb and level assist, the stops, cameras, every control id |
| [Curb showcase](doc/curb_showcase.md) | A demo map of nine stations (curb heights, angled approaches, a curb ramp, sloped streets, level assist), its cameras and an unattended tour |
| [Robot pawns and game modes](doc/robot_pawn.md) | The kinds of robot pawn, the game modes and their maps, choosing a robot at start, building a robot from parts |
| [Scripting and remote control](doc/remote_and_scripting.md) | Python Remote Execution, recording runs for video, ramms-tools over the Remote Control API, robot software over RTPS, Pixel Streaming, the MCP server and RAMMS toolset |
| [World generation](doc/world_generation.md) | Presets, seeds, the manifest and the example levels |
| [Pixel Streaming](doc/PIXEL_STREAMING.md) | Launch flags per platform, architecture, troubleshooting, multiple viewers, and how RammpUI streams instead |
| [Several headless instances](doc/parallel_headless.md) | A walkthrough: package, start N instances side by side without windows, check, drive and stop them; ports, settings, how many fit, the Jetson, troubleshooting |

Plans and open work in [`doc/`](doc): [open work](doc/open_work.md) (the work
planned or left open, in one list), [MuJoCo simulation](doc/mujoco_sim_roadmap.md) and
[parallel simulation](doc/PARALLEL_SIM_PLAN.md).

Design records of built work (some, such as the Chaos backend, with phases
still open):
[robot base component](doc/base_component_controls.md),
[UI panels and input](doc/ui_input_refactor_plan.md),
[holonomic drive and position pad](doc/holonomic_drive_and_position_pad.md),
[Chaos physics backend](doc/chaos_physics_backend_plan.md),
[camera segmentation](doc/camera_segmentation_plan.md),
[world generation MuJoCo export](doc/worldgen_mujoco_export.md) and
[Dojo articulated furniture](doc/dojo_asset_pipeline.md).

## Plugins

Most of the simulator lives in plugins, each a git submodule with its own
repository and a README that documents it in depth:

| Plugin | What it does | Docs |
|--------|--------------|------|
| **RammsCore** | Differential drive, the RAMMP Gen1 controller, the Kinova Gen3 arm and its IK solvers, gripper, ToF / sonar / IMU sensors, GPU ray tracing, URDF import and export | [README](https://github.com/rammp-org/ramms-core#readme) |
| **RammsMujocoSupport** | MuJoCo support classes and content: Gen3 end-effector teleop, gripper articulation, running URLab articulations on Chaos, choosing the engine per level | [README](https://github.com/rammp-org/ramms-mujoco-support#readme) |
| **unreal-robotics-lab** | URLab, our fork: MuJoCo in Unreal with MJCF import, 40+ sensors, ZMQ networking, debug drawing and record/replay | [README](https://github.com/rammp-org/UnrealRoboticsLab/tree/ramms/v0.6.0-beta#readme) |
| **RammsNewtonPhysics** | Experimental: Newton, in a process of its own, steps a MuJoCo scene in MuJoCo's place. Robots with brakes stay on MuJoCo | [README](https://github.com/rammp-org/ramms-newton-physics#readme) |
| **RammsMujocoPhysics** | A placeholder (a README only) for selective external MuJoCo simulation | [README](https://github.com/rammp-org/ramms-mujoco-physics#readme) |
| **RammsHumanPhysics** | A placeholder (a README only) for human body physics, such as an articulated rider | [README](https://github.com/rammp-org/ramms-human-physics#readme) |
| **CameraCapture** | Calibrated multi-camera capture: intrinsics, RGB + depth + motion vectors as EXR, segmentation, frustum visualization | [README](https://github.com/finger563/unreal-camera-capture#readme) |
| **RammsStreaming** | The RMSS binary protocol over TCP (port 30030): images, depth, motion vectors and point clouds | [README](https://github.com/rammp-org/ramms-streaming#readme) |
| **RammsRtps** | Joins an RTPS (DDS) network with espp's RTPS stack: publishers, subscribers, services and robot interface profiles from C++, Blueprint and Python, with the RAMMP robots' message types. Starts nothing itself: RAMMS starts it and publishes the possessed robot's base topics. Needs its native library built (`Scripts/build_rtps_native`) | [README](https://github.com/rammp-org/ramms-rtps#readme) |
| **RammsControl** | The control-surface model: how a robot describes its controls and how any input source drives them | [README](https://github.com/rammp-org/ramms-control#readme) |
| **RammsUI** | Panels, joysticks, camera widgets, layouts and themes, projection decals | [README](https://github.com/rammp-org/ramms-ui#readme) |
| **RammsAccess** | Alternative-access input (BCI, head mice, eye gaze, switches) as one intent stream | [README](https://github.com/rammp-org/ramms-access#readme) |
| **RammsCrowd** | Mass Entity pedestrians on ZoneGraph lanes that avoid and react to the robot | [README](https://github.com/rammp-org/ramms-crowd#readme) |
| **RammsWorldGen** | Seed-driven streets, parks, homes, offices and stores on PCG, with an accessibility manifest, UrbanVerse and SimReady palettes, hinged doors and ceilings | [README](https://github.com/rammp-org/ramms-worldgen#readme) |
| **RammsAssets** | Meshes and materials: the Gen3 arm, gripper, RAMMP Gen1 base, seat, Orbbec and LUCI cameras | [README](https://github.com/rammp-org/ramms-assets#readme) |
| **RammsPrivateAssets** | Private, optional content (the lift-drive CAD-derived meshes, articulations and test map); skipped by a recursive clone | Private |

The sister repository [ramms-tools](https://github.com/rammp-org/ramms-tools) holds the Python library
and CLIs that drive the sim from outside the editor
([Scripting and remote control](doc/remote_and_scripting.md#ramms-tools-remote-control-api)).


## What's next

The main open work; [Open work](doc/open_work.md) has the full list:

- **Parallel headless simulation** on SLURM GPU clusters for policy training
  and dataset collection. Linux builds (x86_64 and ARM64) cross-compile from
  Windows, and packages run headless, several side by side on one machine
  ([walkthrough](doc/parallel_headless.md)). Next: SLURM templates and dataset
  collection, and watching cluster instances live over Pixel
  Streaming ([plan](doc/PARALLEL_SIM_PLAN.md)).
- **Episodes in generated worlds**: an episode driver with domain
  randomisation over RammsWorldGen scenes, which already export to MuJoCo
  exactly ([MuJoCo simulation](doc/mujoco_sim_roadmap.md#scene-generation-and-episodes)).
- **The arm's gravity compensation** on MuJoCo, so it holds the poses it is
  asked for ([plan](doc/mujoco_sim_roadmap.md#arm-gravity-compensation)).
- **Chaos parity**: RAMMP Gen1 from its MJCF on Chaos, and Chaos versions of
  the backend features curb crossings and the stops use
  ([Chaos physics backend](doc/chaos_physics_backend_plan.md#engine-support)).
- **Instance segmentation** beside the class masks CameraCapture writes and
  RammsStreaming streams over RMSS ([design](doc/camera_segmentation_plan.md)).
- **RammsAccess intents driving the physical robot** as well as the simulated
  one.

Recently landed and covered in [Features](doc/features.md) and
[Controls and input](doc/controls.md): RAMMP Gen1 on its own MJCF with the seat,
its occupant and the arm, curb crossings and level assist on it, the three
stops, generated worlds exported exactly to MuJoCo, robots and articulated
assets on Chaos from the same MJCF, class segmentation streamed over RMSS, the
holonomic drive and the drive modes, and articulated SimReady cabinets, drawers
and appliances in generated and hand-built homes.

## Citation

If you use RAMMS-Sim in your research, please cite it:

```bibtex
@misc{ramms_sim_2026,
  title        = {{RAMMS-Sim}: Robotic Assistive Mobility and Manipulation Simulation},
  author       = {{RAMMS-Sim Contributors}},
  year         = {2026},
  howpublished = {\url{https://github.com/rammp-org/ramms-sim}},
  note         = {Physics-based Unreal Engine 5.8 simulator for wheelchair-mounted robots}
}
```

## License

See LICENSE file for details.

## Contributing

Contributions are welcome! Please fork the repository and submit a pull
request with your changes. [Developing](doc/getting_started.md#developing)
covers code style, submodule updates and adding C++ classes to plugins.

## Contact

For questions or support, please open an issue on GitHub or contact the
maintainers directly.
