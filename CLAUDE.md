# RAMMS-Sim - Claude Code guide

Unreal Engine 5.8 C++ simulation for robotic assistive mobility/manipulation: RAMMP Gen1 differential-drive wheelchair base (formerly called the MeBot; the lift-drive holonomic base with the seat mechanism is RAMMP Gen2), 7-DOF Kinova Gen3 arm (DLS/FABRIK/CCD IK), GPU-raytraced ToF/Sonar/IMU sensors, multi-camera EXR capture, and RMSS TCP streaming. Requires exactly UE 5.8.

## Key rules
- **Plugins are git submodules** (`Plugins/RammsCore`, `CameraCapture`, `RammsStreaming`, `RammsAssets`, `RammsHumanPhysics`, `RammsNewtonPhysics`, `RammsMujocoPhysics`, `RammsRtps`). Edit and commit plugin code in the plugin's own repo, then bump the submodule pointer in this superproject; committing plugin changes only here loses them. Run `git submodule update --init --recursive` before any build. `Plugins/RammsPrivateAssets` (`rammp-org/ramms-private-assets`, private: the lift-drive CAD-derived content, mounted at `/RammsPrivateAssets/`) is **optional** — `update = none` makes the recursive init skip it; with access run `git submodule update --init --checkout Plugins/RammsPrivateAssets`. Nothing public may reference `/RammsPrivateAssets/` content.
- **pre-commit clang-format skips `Plugins/`** (`.pre-commit-config.yaml` has `exclude: ^Plugins/`), so only `Source/` is auto-formatted. When you touch plugin C++, run clang-format manually with the repo `.clang-format`.
- **Reflected changes need a full recompile.** Adding/altering any `UPROPERTY/UFUNCTION/UCLASS/USTRUCT/UENUM` regenerates `.generated.h`; rebuild via `Build.bat` rather than trusting Live Coding for header/reflection edits.
- **RTPS topics are the real robots' contract.** `Plugins/RammsRtps` publishes over RTPS with the RAMMP robots' own topic names and types from `rammp-org/rammp-rtps` (pinned in `Plugins/RammsRtps/ThirdParty/versions.txt`), so robot software (espp, ROS 2) runs against the sim unchanged. Match the real driver's names, types, QoS, frames and rates; never invent sim-only variants of robot topics. It is off by default and uses DDS domain 46: domain 0 is the real robots' (`DomainZeroPolicy` decides what happens there).
- **RMSS wire protocol is a cross-process contract.** `FRammsStreamHeader` in `Plugins/RammsStreaming/Source/RammsStreaming/Public/RammsStreamProtocol.h` is a fixed 32-byte little-endian header (magic `RMSS`, `VERSION=1`, `HEADER_SIZE=32`) with `ERammsStreamMessageType` opcodes, consumed by external TCP/Python clients on port 30030. Changing field layout, opcodes, size, or version means bumping `VERSION` and updating source, sink, and external clients together.
- **GPU sensor shaders have a fixed path.** `.usf` compute shaders live in `Plugins/RammsCore/Shaders/Private/` (e.g. `RammsSensorTrace.usf`) and are mapped to virtual path `/RammsCore` in `FRammsCoreModule::StartupModule()`; include them as `/RammsCore/...`. RammsCore pulls engine `Renderer/Private` + `Internal` headers for the RDG TLAS SRV, so the GPU trace path is coupled to UE 5.8 internals and needs Lumen HW RT to populate the TLAS.
- **Never set `r.RayTracing.ForceAllRayTracingEffects=1`** - it breaks the `DrawDebugMesh` used for sensor/camera frustum visualization. Keep `r.RayTracing` and `r.Lumen.HardwareRayTracing` enabled in `Config/DefaultEngine.ini` so the sensor TLAS stays populated.
- **All sensors trace along their local +X axis.** Orient ToF/Sonar/IMU components accordingly.
- **World generation lives in `Plugins/RammsWorldGen`** (not yet a submodule). PCG graphs under `/Game/WorldGen/Graphs` are *built from code* by `Content/Python/ramms_worldgen/graphs.py`; edit the builder, not the graph asset, or your change is overwritten by the next `build_assets.py`. Every custom PCG node property that mirrors a `FRammsWorldGenParams` member must keep the same name — that is how one `Get Actor Property(Self, Params)` node drives the whole graph. Point attributes written by `RammsPCG::WritePiece` must match `ARammsProcPiece` UPROPERTY names and `_graph.PIECE_PROPERTIES`. See `Plugins/RammsWorldGen/README.md`.

## Stack & layout
- C++ (UE 5.8) + Blueprints; HLSL compute shaders; Python for URDF/remote control. IK uses **Eigen** (see `RammsCore.Build.cs`).
- `Source/Ramms/` - main runtime module (game mode, pawn, Chaos vehicle); `Source/*.Target.cs` define the `Ramms` and `RammsEditor` targets.
- `Plugins/RammsCore/Source/RammsCore/` - controllers, sensors, IK (`Public/`+`Private/`); `Shaders/Private/`; `Content/Python/urdf/` conversion scripts.
- `Config/` - `.ini` project/renderer settings; `Content/` - maps, robot/vehicle blueprints.
- `Plugins/RammsWorldGen/` - procedural world generation (PCG nodes, generator actor, procedural pieces, Python builders, MCP toolset); `Content/WorldGen/` its generated assets; `Content/Maps/Gen/` the example levels; `Scripts/worldgen/` the editor runners.

## Build, run, test
- Set `$UE = "C:\Program Files\Epic Games\UE_5.8"` (adjust to your install).
- **Build URLab's native third-party deps once after cloning, and again whenever the `unreal-robotics-lab` submodule pointer moves:** `cd Plugins/unreal-robotics-lab/third_party; ./build_all.ps1` compiles MuJoCo/CoACD/libzmq into `third_party/install/`. Skip it and `RammsEditor` fails at the rules stage with `MuJoCo install is missing '...INSTALLED_SHA.txt'` - the `URLab` module (pulled in via `RammsMujocoSupport`) enforces a SHA drift check against those installs.
- **Then build ProtoSpec separately - `build_all.ps1` does NOT cover it:** `cd Plugins/unreal-robotics-lab/protospec; ./build.ps1` compiles and stages ProtoSpec into `third_party/install/protospec/`. It must run *after* the MuJoCo install exists (it builds `protospec_harness` against `mujoco.h`). Skip it and `URLab.Build.cs` silently sets `URLAB_PROTOSPEC=0`, which does **not** exclude `Source/URLab/Private/MuJoCo/Gen/*.cpp` from the build - they still compile and fail with `C1083: Cannot open include file: 'protospec/profile.h'` and `'types.h'`, and `URLabEditor.cpp`'s `AutoParentSCSNode` collapses to its `#else return false;` branch, turning the rest of the function into `C4702: unreachable code` (an error under `BuildSettingsVersion.V7`).
- **Windows->Linux cross-compile:** `Scripts/build_all_linux_cross.ps1` builds every URLab native library, MjShim and ProtoSpec included, into `third_party/install-linux/` (what `URLab.Build.cs` reads for a Linux target on a Windows host); re-run it after every `unreal-robotics-lab` bump, then `Scripts/build_linux_cross.ps1`. Both take `-Platform LinuxArm64` for aarch64 (installs in `install-linuxarm64/`, package in `Packaged\LinuxArm64`). A Linux `'types.h' file not found` in `MuJoCo/Gen` means ProtoSpec is missing from `install-linux/`.
- **Build RammsRtps' native library once, and again whenever `Plugins/RammsRtps/ThirdParty/versions.txt` or `ThirdParty/ramms_rtps_native/` changes:** `Plugins/RammsRtps/ThirdParty/build.ps1` (MSVC + Ninja; fetches the pinned espp and rammp-rtps into `ThirdParty/src`, installs into `ThirdParty/install/Win64`). Without it the plugin compiles with RTPS left out (a UBT message says so); with a stale install `RammsRtps.Build.cs` stops the build.
- Compile after C++ edits: `& "$UE\Engine\Build\BatchFiles\Build.bat" RammsEditor Win64 Development -Project="$PWD\Ramms.uproject" -WaitMutex`. Standalone target is `Ramms`.
- Package: `RunUAT.bat BuildCookRun -Project=... -Build -Cook -Stage -Pak -Archive`.
- Run: open `Ramms.uproject` in UE 5.8, or launch the built editor/`-game`.
- **No C++ automation-test suite** - a clean UBT compile of `RammsEditor` is the primary gate. URDF Python has `Plugins/RammsCore/Content/Python/urdf/test_urdf.py`; remote-control Python uses UE Remote Execution (port 6776).

## Conventions
- Format C++ with the repo `.clang-format` (Epic C++ Coding Standard: tabs `UseTab: Always`, `ColumnLimit: 0`, `PointerAlignment: Left`, reflection macros treated as statement macros). Run `pre-commit install` once.
- New plugin C++ classes go in the plugin's `Public/` (exported via `*_API`) or `Private/`; add deps to the module `.Build.cs`, then regenerate project files.
- Prefer UE types/logging (`UE_LOG`, `TArray`, `FString`); do not introduce STL where an engine equivalent exists.

## When to ask
- Changing the RMSS protocol, URDF naming/mapping, or any cross-process/wire format.
- Renderer, ray-tracing, or `Config/*.ini` changes that affect sensors or Lumen.
- Bumping the UE engine version or moving a submodule to an incompatible revision.
- Public plugin API changes (`RAMMSCORE_API`/`RAMMSSTREAMING_API` headers) that other modules depend on.
