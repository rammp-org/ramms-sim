# Setup by platform

Step-by-step setup of RAMMS-Sim on a new machine, from installing Unreal
Engine 5.8 to the project open in the editor with its Fab content:

- [Windows](windows.md)
- [macOS](macos.md)
- [Linux](linux.md)

[Getting started](../getting_started.md) is the reference behind these
guides: what each step does and why, every script's options, command-line
builds and packaging, configuration, and build errors by their text.

## The steps

They are the same on every platform:

1. Install Unreal Engine 5.8, with its Fab plugin.
2. Install the C++ toolchain UE 5.8 builds with, plus CMake and git.
3. Clone the repository with its submodules.
4. Build the native libraries the plugins link: URLab's (MuJoCo, CoACD,
   libzmq and ProtoSpec) and the RTPS plugin's. Without URLab's the project
   does not build; without the RTPS library it builds with RTPS left out.
5. Build `RammsEditor` and open `Ramms.uproject`.
6. Add the Fab packs: City Sample Crowds for the pedestrian crowds, and the
   packs the example maps use.

## What differs

| | Windows | macOS | Linux |
|---|---|---|---|
| Engine | Epic Games Launcher | Epic Games Launcher | A zip from Epic's Linux downloads page |
| Engine folder | `C:\Program Files\Epic Games\UE_5.8` | `/Users/Shared/Epic Games/UE_5.8` | Where you unzip it, named by `UE_ROOT` |
| Fab plugin | Comes with the engine | Comes with the engine | A separate zip, copied into the engine |
| Compiler | Visual Studio's MSVC | Xcode's clang | The engine's bundled clang |
| Native libraries | `build_all.ps1`, `protospec/build.ps1`, `build_rtps_native.ps1` | `Scripts/setup_urlab.sh` | `Scripts/build_linux.sh`, or `Scripts/setup_urlab.sh` |
| Graphics | DirectX 12 | Metal (SM6) | Vulkan (SM6) |

## Hardware

- **A GPU that supports ray tracing.** The ToF and sonar sensors trace their
  rays on the GPU, against the scene that Lumen's hardware ray tracing builds.
- **32 GB of memory or more** for compiling: URLab's generated MuJoCo code is
  heavy to build.
- **Disk:** a checkout is about 2.3 GB. The engine, the built libraries, the
  editor's derived data and the Fab packs add tens of GB more.
