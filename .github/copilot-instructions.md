# Copilot Instructions for RAMMS-Sim

RAMMS-Sim (Robotic Assistive Mobility and Manipulation Simulation) is an Unreal Engine 5.8 C++ and Blueprint simulator for wheelchair-mounted robots: the RAMMP Gen1 powered wheelchair base, a Kinova Gen3 arm with a Robotiq 2F-85 gripper, GPU ray-traced ToF / sonar / IMU sensors, calibrated multi-camera EXR capture, RMSS TCP streaming, RTPS (DDS) networking with robot software, crowds and procedural worlds. It requires exactly UE 5.8.

This file is a summary. The maintained guides, which win where they differ:

- [`CLAUDE.md`](../CLAUDE.md): the rules, build and test commands, and when to ask before changing something.
- [`doc/getting_started.md`](../doc/getting_started.md): prerequisites, installation, builds, packaging, configuration, tests and troubleshooting.
- [`doc/features.md`](../doc/features.md): what each part does, with the plugin READMEs that go deeper.

## Layout

- `Source/Ramms/`: the game module (robot pawns, player controller, Pixel Streaming setup, the sim's RTPS in `RammsRobotRtps*`, automation tests in `Tests/`). `Source/*.Target.cs` define the `Ramms` (game) and `RammsEditor` targets.
- `Plugins/`: almost all of the simulator, every plugin a git submodule with its own repository (`.gitmodules`): `RammsCore` (base, arm and gripper controllers, IK, sensors, URDF), `RammsControl` (control surface), `RammsUI`, `RammsAccess`, `RammsCrowd`, `RammsWorldGen`, `RammsMujocoSupport` and `unreal-robotics-lab` (MuJoCo, our URLab fork), `RammsStreaming` (RMSS), `RammsRtps` (RTPS), `CameraCapture`, `RammsAssets`, the experimental `RammsMujocoPhysics` / `RammsNewtonPhysics` / `RammsHumanPhysics`, and the private, optional `RammsPrivateAssets`.
- `Content/`: maps (`Maps/`, default `Maps/Map_Demo`), robot Blueprints (`Robots/`), the default game mode `BP_RammpGen1GameMode`, the RAMMS UI (`UI/`), the van and door, `Python/` (editor startup and the MCP toolset).
- `Config/`: project, renderer and plugin settings. `Scripts/`: build, packaging, remote execution and test scripts. `doc/`: guides and design notes.

## Rules

- **Plugin code is committed in the plugin's own repository**, then the submodule pointer is moved here; a plugin change committed only here is lost. Run `git submodule update --init --recursive` before building.
- **Nothing public may reference `/RammsPrivateAssets/`** content or name the private robot; pre-commit checks it.
- **Wire formats are cross-process contracts:** the RMSS header (`Plugins/RammsStreaming/.../RammsStreamProtocol.h`: 32 bytes, magic `RMSS`, `VERSION=1`, port 30030) and the RTPS topics, which use the real robots' names and types from `rammp-org/rammp-rtps`. Do not change them, or invent sim-only variants of robot topics, without asking.
- **Sensors trace along their local +X axis.** GPU sensor shaders live in `Plugins/RammsCore/Shaders/Private/` and are included as `/RammsCore/...`.
- **Keep `r.RayTracing` and `r.Lumen.HardwareRayTracing` on** (they populate the TLAS the sensors trace), and never set `r.RayTracing.ForceAllRayTracingEffects=1` (it breaks the frustum debug drawing).
- **World-generation PCG graphs are built from code** (`Content/Python/ramms_worldgen/graphs.py` in `RammsWorldGen`): edit the builder, not the graph asset.
- **Reflection changes** (`UPROPERTY`, `UFUNCTION`, `UCLASS`, `USTRUCT`, `UENUM`) need a full build, not Live Coding.

## Build and test

- Native libraries first (once, and after their submodules move): URLab's (`Plugins/unreal-robotics-lab/third_party/build_all.ps1`, then `protospec/build.ps1`; `Scripts/setup_urlab.sh` on macOS and Linux) and the RTPS plugin's (`Scripts/build_rtps_native.ps1` or `.sh`). The Linux build and packaging scripts build what they need.
- Compile: `& "$UE\Engine\Build\BatchFiles\Build.bat" RammsEditor Win64 Development -Project="$PWD\Ramms.uproject" -WaitMutex` (`$UE` is the UE 5.8 root). A clean compile is the first gate.
- Tests: C++ automation tests named `Ramms.*`, run with `UnrealEditor-Cmd.exe Ramms.uproject -ExecCmds="Automation RunTests Ramms;Quit" -unattended -nullrhi`.
- Windows toolchain: Visual Studio 2026 (MSVC 14.50) or 2022 17.14 (MSVC 14.44). A library built with a newer toolset than Unreal's fails with `LNK2019: unresolved external symbol __std_min_element_8u`; see Troubleshooting in `doc/getting_started.md`.

## Conventions

- C++ follows the Epic C++ Coding Standard, formatted with the repository's `.clang-format` (tabs, no column limit, left-aligned pointers). pre-commit formats `Source/` only: format plugin C++ by hand.
- Prefer Unreal types and logging (`TArray`, `FString`, `UE_LOG`) over the STL.
- New plugin classes go in the plugin's `Public/` (exported with its `*_API` macro) or `Private/`; add dependencies to the module's `.Build.cs`.
- Asset names: `BP_` Blueprints, `M_` materials, `DA_` data assets (such as `DA_RammsInput_RammpGen1`).
- Large Marketplace content under `Content/Fab/` is mostly not committed: each user claims the free Fab packs.
- `doc/` is also published on the RAMMP docs site at `/ramms/`. `doc/_meta.js` orders its sidebar. Link pages with relative `.md` links, never by the site's absolute URL. A relative link that resolves to nothing fails the site's link check and stops the whole site from deploying.
