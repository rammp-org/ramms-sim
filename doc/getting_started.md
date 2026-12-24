# Getting started

<sub>[README](../README.md) · [Getting started](getting_started.md) · [Features](features.md) · [Controls and input](controls.md) · [Scripting and remote control](remote_and_scripting.md) · [World generation](world_generation.md)</sub>

Installing, building and configuring RAMMS-Sim, and working on it. For a
step-by-step setup on a new machine, from installing the engine onwards,
follow the guide for your platform: [Windows](setup/windows.md),
[macOS](setup/macos.md) or [Linux](setup/linux.md).

- [Prerequisites](#prerequisites)
- [Installation](#installation)
- [Building from the command line](#building-from-the-command-line)
- [Repository layout](#repository-layout)
- [Configuration](#configuration)
- [Developing](#developing)
- [Troubleshooting](#troubleshooting)

## Prerequisites

- **Unreal Engine 5.8**
- **Windows** with DirectX 12 (recommended), **Linux** with Vulkan SM6, or
  **macOS 14 (Sonoma) or later** with Metal (UE 5.8's minimum: the
  `DeploymentTarget` in the engine's `Engine/Config/Mac/Mac_SDK.json`)
- **The C++ toolchain UE 5.8 builds with**, which also builds the native
  third-party libraries:
  - **Windows:** Visual Studio 2026, or Visual Studio 2022 17.14 kept up to
    date, with the *Game development with C++* workload. UE 5.8 compiles
    with MSVC 14.50 (Visual Studio 2026; 14.50.35723 or later) when it is
    installed, else 14.44 (Visual Studio 2022 17.14; 14.44.35211 or later).
    It refuses 14.39 to 14.43 and the earlier 14.44 and 14.50 builds (the
    engine's `Engine/Config/Windows/Windows_SDK.json`). The build log names
    the toolset it uses, for example
    `Using Visual Studio 14.44.35229 toolchain (...)`. A library built with a
    newer toolset than that one does not link into the project:
    [`LNK2019 __std_min_element_8u`](#lnk2019-unresolved-external-symbol-__std_min_element_8u).
    The native libraries' build scripts (URLab's and the RTPS plugin's)
    therefore pick that same toolset, as UnrealBuildTool does from the
    engine's `Windows_SDK.json`, and build in its environment.
  - **macOS:** Xcode 15.2 or later, with its command-line tools
    (`xcode-select --install`). UE 5.8 accepts Xcode 15.2 to 27.x; Epic's
    main version is 26.1.1 (the engine's `Engine/Config/Apple/Apple_SDK.json`).
  - **Linux:** the clang and libc++ bundled with UE 5.8, which the setup
    scripts use for the native libraries (`UE_ROOT`).
- **CMake 3.24 or later** and **git**, plus **Ninja** on Windows, for the
  native third-party libraries (URLab's and the RTPS plugin's). On Windows,
  Visual Studio's *C++ CMake tools for Windows* component installs CMake and
  Ninja, and the build scripts find them in Visual Studio's environment; run
  the scripts from a plain PowerShell, since in a *Developer PowerShell* they
  build with that prompt's toolset. On macOS and Linux, CMake and git go on
  your `PATH`.
- **GPU with ray tracing support** — Required for GPU-accelerated sensors;
  RT cores used when available, software ray tracing otherwise
- **Python 3.10+** (optional) — For remote execution scripts

## Installation

First-time setup is five steps: clone with submodules, build the
`unreal-robotics-lab` native third-party dependencies, build the RTPS
plugin's native library, download the Fab content packs, and open the
project. Step 2 is required **before** the first build: skipping it makes
the build fail outright. Skipping step 3 builds the simulator without RTPS,
and skipping step 4 leaves example maps and the crowd system without their
assets.

### 1. Clone with submodules

This repository uses git submodules for plugins. Clone recursively:

```bash
git clone --recursive https://github.com/rammp-org/ramms-sim.git
cd ramms-sim
```

If you've already cloned without `--recursive`, initialize the submodules:

```bash
git submodule update --init --recursive
```

`Plugins/RammsPrivateAssets` is private and optional: `update = none` in
`.gitmodules` makes the recursive clone skip it. With access to
`rammp-org/ramms-private-assets`:

```bash
git submodule update --init --checkout Plugins/RammsPrivateAssets
```

### 2. Build the unreal-robotics-lab third-party dependencies

The `URLab` module (pulled in via `unreal-robotics-lab` and
`RammsMujocoSupport`) links against native libraries — **MuJoCo**, **CoACD**,
and **libzmq** — that are compiled from source into
`Plugins/unreal-robotics-lab/third_party/install/`. This must be done once
before the first project build, and again whenever the `unreal-robotics-lab`
submodule pointer moves (each dependency's build script records the installed
SHA, and the build system enforces a drift check against it).

Requires **CMake** and the C++ toolchain UE 5.8 builds with (Visual
Studio's MSVC on Windows, Xcode's command-line tools on macOS) — see
[Prerequisites](#prerequisites).

**Windows (PowerShell), from the repository root:**
```powershell
.\Plugins\unreal-robotics-lab\third_party\build_all.ps1
```

Then ProtoSpec, which `build_all.ps1` does not cover:

```powershell
.\Plugins\unreal-robotics-lab\protospec\build.ps1
```

`build_all.ps1` syncs each dependency's source submodule to the expected
revision, builds it in Release, and installs into `third_party/install/`. Both
scripts find everything from their own folder, so they run from any folder;
where PowerShell's execution policy blocks scripts, run them as
`powershell -ExecutionPolicy Bypass -File <script>`. They build with the MSVC
toolset Unreal uses, through Ninja in its environment, and say which toolset
on the first run in a session.

**macOS / Linux:** do **not** run `build_all.sh` directly. Run the setup
script from the repository root instead; it verifies the submodule, applies the
one nested patch that can't live on our fork, builds the third-party
dependencies and the RTPS plugin's native library (step 3), and regenerates
project files:

```bash
UE_ROOT="/Users/Shared/Epic Games/UE_5.8" Scripts/setup_urlab.sh   # macOS
UE_ROOT="$HOME/UnrealEngine" Scripts/setup_urlab.sh                # Linux: your UE 5.8 root
```

On Linux `UE_ROOT` has to be set: the script builds the dependencies and
ProtoSpec with the engine's bundled clang, found under `UE_ROOT`.

Our fixes to unreal-robotics-lab (the `nil` macro clash between Apple's
`MacTypes.h` and rpclib/msgpack, the Mac dylib link branch in `URLab.Build.cs`,
the `MjBody` world-body render fix, the quick-convert preview refresh, and the
build-script dylib staging) now live on **our fork**, not in a patch file —
see [The unreal-robotics-lab fork](#the-unreal-robotics-lab-fork) below. The
submodule pins the fork branch, so `git submodule update --init` already brings
them. The only thing `setup_urlab` still patches is the **nested** CoACD source
submodule (`Scripts/patches/coacd-src-local-fixes.patch`), which can't live on
our fork because we don't own CoACD's repo — so re-run `setup_urlab` after a
`git submodule update --recursive`, which reverts that nested patch.

The script is idempotent — re-run it any time. Flags: `--no-thirdparty` skips
the dependency builds (the RTPS library's too), `--no-rtps` skips only the
RTPS library, `--no-projectfiles` skips project file generation; `UE_ROOT`
defaults to `/Users/Shared/Epic Games/UE_5.8`.

#### The unreal-robotics-lab fork

The `unreal-robotics-lab` submodule points at **our fork**,
`git@github.com:rammp-org/UnrealRoboticsLab`, pinned to branch
**`ramms/v0.6.0-beta`** — the upstream `v0.6.0-beta` tag plus our committed
fixes (grouped by category in that branch's commit for easy upstreaming). The
fork keeps an `upstream` remote (`urlab-sim/UnrealRoboticsLab`) so each fix can
be split onto a clean branch and PR'd back.

If you cloned **before** the submodule moved to the fork, point your local
checkout at the new URL:

```bash
git submodule sync Plugins/unreal-robotics-lab
git submodule update --init --recursive Plugins/unreal-robotics-lab
```

New recursive clones pick up the fork automatically from `.gitmodules`.

> If you skip this step, compiling `RammsEditor` fails at the build-rules
> stage with an error like `MuJoCo install is missing '...INSTALLED_SHA.txt'`.
> The same error after a `git pull` means the submodule moved — re-run
> `build_all.ps1` (Windows) or `Scripts/setup_urlab.sh` (macOS/Linux) to
> refresh the installs.

### 3. Build the RTPS plugin's native library

The [RammsRtps](https://github.com/rammp-org/ramms-rtps#readme) plugin lets
the simulator join the RAMMP robots' RTPS (DDS) network, so robot software
built on espp, or a ROS 2 node, talks to it as it would to the robot
([Robot software over RTPS](remote_and_scripting.md#robot-software-over-rtps)).
It links a native library, built per platform from espp and the plugin's own
C++ facade into `Plugins/RammsRtps/ThirdParty/install/<Platform>`. Without
it the project still builds and runs, with RTPS compiled out, and the build
log says so:

```
RammsRtps: no native install for Win64 (...); run ThirdParty/build.ps1 -Platform Win64. Building without RTPS.
```

**Windows (PowerShell), from the repository root:**
```powershell
powershell -ExecutionPolicy Bypass -File Scripts\build_rtps_native.ps1
```

**macOS / Linux:** `Scripts/setup_urlab.sh` (step 2) has already built it,
through `Scripts/build_rtps_native.sh`.

Both build only when the install is missing or out of date (`-Force` /
`--force` builds anyway, `-Check` / `--check` only reports). They run the
plugin's own `ThirdParty/build.ps1` or `build.sh`, which fetch the pinned
espp and rammp-rtps sources (network access) and, on Windows, build with
the MSVC toolset Unreal builds with. Run them again after a
`Plugins/RammsRtps` bump: when the plugin's pins (`ThirdParty/versions.txt`)
or its facade (`ThirdParty/ramms_rtps_native/`) change, the build stops with
`RammsRtps: the native install is stale (...)`. After building the library,
rebuild `RammsEditor` and restart the editor. The Linux build and packaging
scripts build it for the platform they build
([Building from the command line](#building-from-the-command-line)).

### 4. Download content packs from Fab

Most marketplace content under `Content/Fab/` is **not committed** to the
repository (`.gitignore` excludes the folder: multi-GB size, and the Fab
license requires each user to claim the free packs themselves; a few small
packs the example maps use are committed). Without it the project still
builds and runs, but example environments show missing assets and the crowd
system falls back to proxy meshes.

- **City Sample Crowds** (required for the crowd system) — claim it, then
  install it via **Epic Games Launcher → Fab Library → City Sample Crowds →
  Add to Project**, or in the editor's Fab window (**Window → Get Content →
  Fab**, then **Add to Project**), and restart the editor. The `RammsCrowd` plugin detects the
  pack on editor startup and automatically migrates it to
  `/Game/Fab/CitySampleCrowd` (one-time, a few minutes, with toast
  notifications). If it is missing, an editor toast links to the Fab listing
  and crowd agents simulate with proxy meshes. See
  [RammsCrowd's SETUP.md](https://github.com/rammp-org/ramms-crowd/blob/main/doc/SETUP.md) §0 for details.
- **Example environment & prop packs** (optional) — the example maps use a
  number of free packs (furniture, grocery/supermarket props, street/urban
  environments, etc.). Claim them on [Fab](https://www.fab.com) and add them
  to the project via the **Fab plugin** inside the Unreal Editor so they land
  under `Content/Fab/`. A map that references a pack you haven't installed
  simply shows missing-asset placeholders for those actors.

The Epic Games Launcher (Windows, macOS) installs the Fab plugin with the
engine. **On Linux it is a separate download** next to the engine's, which
you copy into the engine before the editor has a Fab window:
[Add the Fab plugin to the engine](setup/linux.md#2-add-the-fab-plugin-to-the-engine).

### 5. Open the project

Open `Ramms.uproject` in Unreal Engine 5.8. The plugins are automatically
detected and compiled (or build from the command line — see the next
section). Press **Play**; how to drive is in [Controls and input](controls.md).

## Building from the command line

You can compile the C++ (project module + all plugin modules, including
`RammsCore`) entirely from a terminal without opening the editor. This is the
fastest way to validate C++ changes in CI or after editing controllers/plugins.

These commands invoke **UnrealBuildTool (UBT)** through the engine's batch
scripts. They build directly from `Ramms.uproject` and the `.Target.cs` files —
generating IDE project files is optional (see the last subsection).

> Prerequisites: submodules initialized and the unreal-robotics-lab
> third-party dependencies built (see [Installation](#installation)), plus a
> full UE 5.8 installation. The required .NET toolchain ships with the engine.
> For RTPS in what you build, the RTPS plugin's native library too (step 3).

The project defines two targets:

| Target | Use |
|--------|-----|
| `RammsEditor` | Editor modules — build this to load the project (and your C++) in the editor or to run editor/commandlet/headless-editor sessions. |
| `Ramms` | Standalone game/runtime — build this for packaged or `-game` runs. |

Valid build configurations: `Debug`, `DebugGame`, `Development` (default),
`Test`, `Shipping`. Platform tokens: `Win64`, `Mac`, `Linux`, `LinuxArm64`
(the last two also cross-compiled from Windows, [below](#cross-compile-for-linux-from-windows)).

### Locate your engine installation

Set a variable pointing at your UE 5.8 root, then reuse it below. Adjust the
path to match your install.

**Windows (PowerShell):**
```powershell
$UE = "C:\Program Files\Epic Games\UE_5.8"
```

**Windows (cmd):**
```bat
set "UE=C:\Program Files\Epic Games\UE_5.8"
```

**macOS (zsh/bash):**
```bash
UE="/Users/Shared/Epic Games/UE_5.8"
```

**Linux (bash):**
```bash
UE="$HOME/UnrealEngine"   # your UE 5.8 install/build root (no Epic launcher on Linux)
```

Run the commands below from the repository root (the folder containing
`Ramms.uproject`).

### Compile the editor target

This is the usual command after changing C++ — it rebuilds the project and every
plugin module, so you can launch the editor without triggering a Live Coding /
hot-reload pass.

**Windows (PowerShell):**
```powershell
& "$UE\Engine\Build\BatchFiles\Build.bat" RammsEditor Win64 Development -Project="$PWD\Ramms.uproject" -WaitMutex
```

**macOS:**
```bash
"$UE/Engine/Build/BatchFiles/Mac/Build.sh" RammsEditor Mac Development -Project="$PWD/Ramms.uproject" -WaitMutex
```

**Linux:**
```bash
"$UE/Engine/Build/BatchFiles/Linux/Build.sh" RammsEditor Linux Development -Project="$PWD/Ramms.uproject" -WaitMutex
```

### Compile a standalone game target

Swap the target to `Ramms` (and pick a configuration, e.g. `Shipping`) to build
the runtime game module:

**Windows (PowerShell):**
```powershell
& "$UE\Engine\Build\BatchFiles\Build.bat" Ramms Win64 Development -Project="$PWD\Ramms.uproject" -WaitMutex
```

**macOS / Linux:** use the platform's `Build.sh` (as above) with target `Ramms`
and platform `Mac` / `Linux`.

### Package the project

To cook content and produce a runnable build (not just compile), use the
Unreal Automation Tool (`RunUAT`). The package has RTPS only if the RTPS
plugin's native library is built for its platform (Installation step 3), so
run its script first; it does nothing when the library is current.

**Windows (PowerShell):** `Scripts\package_windows.ps1` does both (it reads
`UE_ROOT`, default `C:\Program Files\Epic Games\UE_5.8`):
```powershell
powershell -ExecutionPolicy Bypass -File Scripts\package_windows.ps1
```
`-Config Shipping` builds for scale, `-Maps "Map_A+Map_B"` cooks only those
maps, and `-ArchiveDir` picks another folder than `Packaged`. A Shipping
package after a Development one can take the same cook (`-SkipCook`), which is
most of the time. Use `-Clean` after changing C++ classes, plugins or
submodules.

**macOS / Linux:**
```bash
UE_ROOT="$UE" Scripts/build_rtps_native.sh
"$UE/Engine/Build/BatchFiles/RunUAT.sh" BuildCookRun \
  -Project="$PWD/Ramms.uproject" -NoP4 \
  -Platform=Mac -ClientConfig=Development \
  -Build -Cook -Stage -Pak -Archive -ArchiveDirectory="$PWD/Packaged"
```
(Use `-Platform=Linux` on Linux.) The packaged output lands in `Packaged/`.

On Linux, `Scripts/build_linux.sh` (URLab setup, RTPS library, `RammsEditor`
and `Ramms`) and `Scripts/package_linux.sh` (RTPS library, then
`BuildCookRun` into `Packaged/Linux`) do this for you; both read `UE_ROOT`
(default `$HOME/UnrealEngine`), and `--no-rtps` / `NO_RTPS=1` leave RTPS out.

The package carries the MuJoCo models' own files (`mujoco/`), so a packaged
scene compiles the same model as the editor. A project that leaves them out
still runs: URLab then compiles each mesh from its imported asset, which is
close but not exact, and logs a warning.

**Run it headless:** `Scripts\run_headless.ps1` (Windows) and
`Scripts/run_headless.sh` (Linux) start a package without a window but with
real rendering, each instance with its own folder and ports, and
`Scripts/headless/urlab_smoke.py` checks one from the outside:
```powershell
powershell -ExecutionPolicy Bypass -File Scripts\run_headless.ps1 -Map Map_RammpGen1Curb_URL -Instance 0
python Scripts\headless\urlab_smoke.py --instance 0
```
[Several headless instances](parallel_headless.md) walks through running a number
of them side by side, each with its own client.

### Cross-compile for Linux from Windows

Linux builds (e.g. for headless simulation on clusters — see
[PARALLEL_SIM_PLAN.md](PARALLEL_SIM_PLAN.md)) can be produced entirely on a Windows machine
using Epic's standard Windows→Linux cross-compilation workflow. This needs a
**one-time toolchain install**:

1. Download the **native toolchain** installer for your engine version from
   Epic's [Linux Development Requirements](https://dev.epicgames.com/documentation/en-us/unreal-engine/linux-development-requirements-for-unreal-engine)
   page — for **UE 5.8** that is **v26 clang-20.1.8 rockylinux8**
   (`v26_clang-20.1.8-rockylinux8.exe`).
2. Run the installer. It is fully automated: it unpacks the clang/lld
   cross-toolchain and sysroot (default: `C:\UnrealToolchains\<version>\`)
   and sets the `LINUX_MULTIARCH_ROOT` environment variable machine-wide.
3. **Open a new terminal** (existing shells don't see the new environment
   variable), and verify:

   ```powershell
   echo $env:LINUX_MULTIARCH_ROOT
   # -> C:\UnrealToolchains\v26_clang-20.1.8-rockylinux8\
   ```

With the toolchain in place, build and package with the repo scripts. They
apply the required URLab patches automatically and cross-compile the
MuJoCo/CoACD/libzmq third-party libraries, plus URLab's own MjShim and
ProtoSpec libraries, into `third_party/install-linux/` before the UBT build.
Both also build the RTPS plugin's native library for the platform, into
`Plugins/RammsRtps/ThirdParty/install/Linux`, when it is missing or out of
date (`Scripts\build_rtps_native.ps1`), so the build and the package have
RTPS; `-NoRtps` leaves it out.

```powershell
# 1. Cross-compile URLab's native libraries and the RTPS library (once, and
#    after any unreal-robotics-lab or RammsRtps submodule bump)
powershell -ExecutionPolicy Bypass -File Scripts\build_all_linux_cross.ps1

# 2. Build the Linux game target; add -Package to cook/stage/pak
powershell -ExecutionPolicy Bypass -File Scripts\build_linux_cross.ps1 -Package
```

The packaged output lands in `Packaged\Linux` — copy it to a Linux machine
(or bundle it with `containers/ramms.def`) and launch via
`Scripts/run_headless.sh` ([walkthrough](parallel_headless.md)). Both scripts check for the toolchain and fail
with install instructions if `LINUX_MULTIARCH_ROOT` is missing.

**ARM64 Linux (`LinuxArm64`, e.g. a Jetson):** pass `-Platform LinuxArm64` to
both scripts. The same toolchain covers it (its installer puts the aarch64
target next to x86_64). The libraries go to `third_party/install-linuxarm64/`
and `Plugins/RammsRtps/ThirdParty/install/LinuxArm64`, and the package to
`Packaged\LinuxArm64`. Pixel Streaming doesn't ship for LinuxArm64, so that
build leaves it out. (On the Jetson, RammpUI streams with its own streamer:
see [RammpUI](PIXEL_STREAMING.md#rammpui-the-operator-interface).)

```powershell
powershell -ExecutionPolicy Bypass -File Scripts\build_all_linux_cross.ps1 -Platform LinuxArm64
powershell -ExecutionPolicy Bypass -File Scripts\build_linux_cross.ps1 -Platform LinuxArm64 -Package
```

A Development package runs headless on a Jetson AGX Orin, three instances at once
([Phase 1](PARALLEL_SIM_PLAN.md#phase-1-one-headless-instance-checked-end-to-end)).
RammpUI's packages, built with the same toolchain, run the chair's screen there, and its
[Jetson guide](https://github.com/rammp-org/rammp-ui/blob/main/doc/jetson.md#one-time-setup)
covers setting the device up. What a UE 5.8 build needs there:
- **A newer Vulkan loader** than Ubuntu 22.04's (1.3.204). Without one the app
  stops at "Unable to load Vulkan library". Put it first on `LD_LIBRARY_PATH`:
  `LD_LIBRARY_PATH=~/Vulkan-Loader/build/loader Scripts/run_headless.sh ...`.
- **Shader Model 5.** The Orin's driver lacks `VK_KHR_compute_shader_derivatives`,
  which UE's Shader Model 6 profile needs. `Config/LinuxArm64/LinuxArm64Engine.ini`
  asks for SM5, and `build_linux_cross.ps1` cooks it for `LinuxArm64`.
- **`r.Vulkan.AllowDynamicRendering=0`.** The driver also lacks
  `VK_KHR_dynamic_rendering_local_read`, so without it UE 5.8 crashes in the
  RHI thread at the first frame. The same ini sets it.
- **`-norelativemousemode`** on a touchscreen. Without it, taps need a long
  press and drags don't arrive.

The package has no Remote Control there: the engine's plugin builds its web
server for x86_64 Linux only.

### Regenerate IDE project files (optional)

Only needed for IDE/IntelliSense (Visual Studio, Rider, VS Code, Xcode) or after
adding modules / editing a `.Build.cs`. It is **not** required for the
command-line builds above.

**Windows (PowerShell):**
```powershell
& "$UE\Engine\Build\BatchFiles\Build.bat" -ProjectFiles -Project="$PWD\Ramms.uproject" -Game -Engine -Progress
```

**macOS:**
```bash
"$UE/Engine/Build/BatchFiles/Mac/GenerateProjectFiles.sh" -Project="$PWD/Ramms.uproject" -Game -Engine
```

**Linux:**
```bash
"$UE/Engine/Build/BatchFiles/Linux/GenerateProjectFiles.sh" -Project="$PWD/Ramms.uproject" -Game -Engine
```

## Repository layout

The plugins are listed, with links to their own READMEs, in the [README](../README.md#plugins).

```
ramms-sim/
├── Config/                    Project configuration (.ini files)
├── Content/                   Blueprints, materials, meshes, levels
│   ├── BP_RammpGen1GameMode     The default game mode (next to BP_RammpGen1MujocoGameMode, BP_Gen3_GameMode, BP_Gen3_Mujoco_GameMode)
│   ├── Blueprints/              Props and helpers (articulated furniture, Newton test bodies)
│   ├── Maps/                    Test and demo levels (Map_Demo, Map_ArmTest, Map_RampTest, ...)
│   │   ├── Curb/                Curb-crossing maps (ARammsRobotGameMode, the robot picker)
│   │   └── Gen/                 Generated example worlds (Map_Gen_Downtown, _Park, _Office, ...)
│   ├── Robots/                  Robot blueprints (BP_RammpGen1_Ramms, BP_RammpGen1_Mujoco, BP_Kinova_Gen3, ...; pawns: robot_pawn.md)
│   ├── UI/                      RAMMS UI widgets and their MAP_UI level
│   ├── Vehicles/                Accessible van with ramp
│   ├── ada_door/                Accessible door system
│   ├── Python/                  init_unreal.py and the RAMMS MCP toolset
│   └── Fab/                     Fab marketplace packs (mostly not committed; see Installation)
├── Plugins/                   Plugin submodules (see the README's plugin table)
│   ├── RammsCore/               Robot base, controllers, IK, sensors, GPU ray tracing, URDF
│   ├── RammsControl/            Control-surface model
│   ├── RammsUI/                 Panels, joysticks, camera widgets
│   ├── RammsWorldGen/           Procedural worlds
│   ├── RammsCrowd/              Pedestrian crowds
│   ├── CameraCapture/           Calibrated cameras and EXR capture
│   ├── RammsStreaming/          RMSS TCP streaming
│   ├── RammsRtps/               RTPS (DDS) networking with espp: robot software talks to the sim
│   ├── RammsAccess/             Alternative-access input
│   ├── unreal-robotics-lab/     URLab (MuJoCo), our fork
│   ├── RammsMujoco*/            MuJoCo integration and support (ARammsRobotGameMode)
│   ├── RammsNewtonPhysics/      Newton worker bridge
│   └── ...
├── Source/Ramms/              Main game module (robot pawns, player controller, Pixel Streaming setup, the sim's RTPS: RammsRobotRtps*)
├── Scripts/                   Build, packaging (build_rtps_native, the Linux scripts), editor remote execution, worldgen and PIE test scripts
├── containers/                Apptainer definition for headless cluster runs
├── doc/                       These guides, plans, design records and images (README media in doc/images/readme/)
└── Ramms.uproject             Project file
```

## Configuration

### Renderer & Ray Tracing

The project is configured for DX12 with hardware ray tracing and Lumen
global illumination. Key settings in `Config/DefaultEngine.ini`:

| Setting | Value | Purpose |
|---------|-------|---------|
| `DefaultGraphicsRHI` | `DefaultGraphicsRHI_DX12` | DirectX 12 rendering |
| `r.RayTracing` | `True` | Enable ray tracing support |
| `r.Lumen.HardwareRayTracing` | `True` | Lumen HW RT (populates TLAS for sensors) |
| `r.DynamicGlobalIlluminationMethod` | `1` | Lumen dynamic GI |
| `r.ReflectionMethod` | `1` | Lumen reflections |
| `r.Shadow.Virtual.Enable` | `1` | Virtual shadow maps |
| `r.Substrate` | `True` | Substrate material system |
| `r.AllowStaticLighting` | `False` | Fully dynamic lighting |

> **⚠ Important:** Avoid `r.RayTracing.ForceAllRayTracingEffects=1` — it
> breaks `DrawDebugMesh` rendering used by sensor and camera frustum
> visualization. Lumen HW RT naturally populates the TLAS for sensor traces.

### Game Settings

- **Default map:** `/Game/Maps/Map_Demo`, both the editor's startup map and
  a game's (`EditorStartupMap` and `GameDefaultMap` in `Config/DefaultEngine.ini`)
- **Default game mode:** `BP_RammpGen1GameMode` (`Content/BP_RammpGen1GameMode`:
  pawn `BP_RammpGen1_Ramms`, controller `ARammsPlayerController`); a level can
  set its own
- **Robot picker:** a level started through `ARammsRobotGameMode` (the curb
  and level maps) spawns the robot named by `?Robot=` on the map URL, `-RammsRobot=` or
  `ramms.Robot`, else the level's default, else `DefaultRobotId`
  (`rammp_gen1`) under `[/Script/RammsCore.RammsRobotSettings]` in
  `Config/DefaultGame.ini`; see
  [Robot pawns and game modes](robot_pawn.md#game-modes-and-robot-selection)
- **Splitscreen:** Enabled (2-player horizontal, 3-player top-favored)

### RTPS

Off by default: the simulator joins no network until asked to. The settings
are on two pages of **Project Settings**, stored in `Config/DefaultGame.ini`;
[Robot software over RTPS](remote_and_scripting.md#robot-software-over-rtps)
covers using them.

| Setting | Where | Default |
|---------|-------|---------|
| Start RTPS | Game > RAMMS Robot RTPS, or `-RammsRtps` / `-NoRammsRtps` | Off |
| Publish Base Topics | Game > RAMMS Robot RTPS | On: the possessed robot publishes `rt/base/odom`, `rt/tf` and `rt/base/imu` |
| Robot Profile | Game > RAMMS Robot RTPS | Empty: the RAMMP base profile |
| Domain Id | Plugins > RAMMS RTPS, or `-RammsRtpsDomain=N` | 46 (the real robots use domain 0) |
| Interface Address, Interface Netmask | Plugins > RAMMS RTPS, or `-RammsRtpsInterface=A.B.C.D` | Empty: the first non-loopback IPv4 interface |
| Domain Zero Policy | Plugins > RAMMS RTPS, or `-RammsRtpsDomainZero=Allow\|Warn\|Refuse` | Warn |

The native library has to be built for RTPS to start at all
([Installation step 3](#3-build-the-rtps-plugins-native-library)).

## Developing

### Code Style

Follow the [Epic C++ Coding Standard](https://dev.epicgames.com/documentation/en-us/unreal-engine/epic-cplusplus-coding-standard-for-unreal-engine).

1. Ensure `clang-format` is installed
2. Ensure [pre-commit](https://pre-commit.com) is installed
3. Set up `pre-commit` for this repository:

```console
pre-commit install
```

Its clang-format hook formats `Source/` only (`.pre-commit-config.yaml`
excludes `^Plugins/`): format plugin C++ by hand with the repository's
`.clang-format`. The RTPS plugin's native facade
(`Plugins/RammsRtps/ThirdParty/ramms_rtps_native`) has its own
`.clang-format`, espp's style. The other hooks keep private content out:
public `Config`, `Content` and `Source` name nothing under
`/RammsPrivateAssets/`, and the public curb and level history names no
private robot.

### Updating Plugin Submodules

Each plugin is its own repository: commit plugin changes there, then move
the pointer here. Committing plugin changes only in this repository loses
them.

Check every plugin out at the commit this repository pins (after a pull):

```bash
git submodule update --init --recursive
```

Move one plugin to the tip of its tracked branch, then commit the new pointer
here (one plugin bump per PR keeps the history readable):

```bash
git submodule update --remote Plugins/RammsCore
git add Plugins/RammsCore
```

Dependabot opens a pull request each Tuesday when `rammp-org/ramms-rtps`'s
main moves past the commit `Plugins/RammsRtps` pins
(`.github/dependabot.yml`); the other plugins are moved by hand. After a
`Plugins/RammsRtps` bump, run `Scripts\build_rtps_native.ps1` (Windows) or
`Scripts/build_rtps_native.sh` again: it rebuilds the native library only
when the bump changed what it is built from.

### Running the Automation Tests

The C++ automation tests are named `Ramms.*` (`Ramms.RobotPawn`,
`Ramms.RobotRtps`, and the plugins' `Ramms.Rtps`, `Ramms.Curb`,
`Ramms.Drive`, ...). Run them from the command line with the editor closed:

```powershell
& "$UE\Engine\Binaries\Win64\UnrealEditor-Cmd.exe" "$PWD\Ramms.uproject" `
  -ExecCmds="Automation RunTests Ramms.Rtps+Ramms.RobotRtps;Quit" `
  -unattended -nullrhi -ReportExportPath="$PWD\Saved\AutomationReports"
```

`Automation RunTests Ramms` runs all of them. The report's `index.json` holds
each test's messages; the console of a running editor (or **Tools > Session
Frontend > Automation**) runs them too, but logs only the result. A clean
compile of `RammsEditor` is the first gate for any C++ change.

### Adding C++ Classes to Plugins

1. Add the class to the appropriate `Public/` or `Private/` directory in the
   plugin's Source folder
2. Update the module's `.Build.cs` if adding new dependencies
3. Regenerate project files via UE Editor or `GenerateProjectFiles.bat`

## Troubleshooting

Build errors by their text, with the fix.

### `LNK2019: unresolved external symbol __std_min_element_8u`

```
espp_pc.lib(rtps_participant.cpp.obj) : error LNK2019: unresolved external symbol __std_min_element_8u
```

The same error with another `__std_*` symbol, or from another prebuilt
`.lib`, has the same cause: the library was built with a newer MSVC toolset
than the one Unreal compiles the project with, and its STL calls helpers the
older toolset's runtime does not have. It happens once Visual Studio has
installed a second, newer toolset next to the one UE 5.8 uses (14.51 next to
14.50): CMake and Developer prompts take the newest, Unreal takes the one
`Engine/Config/Windows/Windows_SDK.json` prefers. The build log names
Unreal's: `Using Visual Studio 14.50.xxxxx toolchain (...)`.

Rebuild the library with Unreal's toolset. For the RTPS library (`-Force`,
because its pins and sources are current; only the toolset was wrong):

```powershell
powershell -ExecutionPolicy Bypass -File Scripts\build_rtps_native.ps1 -Force
```

The plugin's `ThirdParty/build.ps1` picks the toolset as UnrealBuildTool
does and records it in the install's `INSTALLED.txt` as `MSVC_TOOLSET`. To
choose one by hand, run it with `-VcToolsVersion <folder>`, a folder under
Visual Studio's `VC\Tools\MSVC` (for example `14.50.35717`). Then build
`RammsEditor` again.

### `RammsRtps: the native install is stale (...)`

The RTPS plugin moved to other pins or another facade since its native
library was built. Run `Scripts\build_rtps_native.ps1` (Windows; add
`-Platform Linux` or `-Platform LinuxArm64` for those) or
`Scripts/build_rtps_native.sh` (macOS, Linux), then build again.

### `RammsRtps: no native install for <Platform> (...). Building without RTPS.`

Not an error: the build succeeds, without RTPS. Build the library
([Installation step 3](#3-build-the-rtps-plugins-native-library)), then
rebuild and restart the editor.

### `MuJoCo install is missing '...INSTALLED_SHA.txt'`

URLab's native dependencies are not built, or the `unreal-robotics-lab`
submodule moved since: run `build_all.ps1` (Windows) or
`Scripts/setup_urlab.sh` (macOS, Linux) again
([Installation step 2](#2-build-the-unreal-robotics-lab-third-party-dependencies)).

### `C1083: Cannot open include file: 'protospec/profile.h'` (or `'types.h'`)

ProtoSpec is not built: `build_all.ps1` does not cover it. Run
`Plugins/unreal-robotics-lab/protospec/build.ps1` after `build_all.ps1` (it
builds against the MuJoCo install). The same missing ProtoSpec also turns
`URLabEditor.cpp` into `C4702: unreachable code`. For a Linux target built
from Windows, `'types.h' file not found` in `MuJoCo/Gen` means ProtoSpec is
missing from `install-linux/`: run `Scripts\build_all_linux_cross.ps1`.

### macOS: every RTPS send fails with "No route to host"

macOS 15 and later block local-network traffic from an app until it is
allowed: allow the editor (or the packaged app) under **System Settings >
Privacy & Security > Local Network**.
