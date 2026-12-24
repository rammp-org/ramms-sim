# Setup on Linux

From an x86-64 Linux machine to RAMMS-Sim open in the editor. Epic has no
launcher for Linux: the engine comes as a zip from Epic's Linux downloads
page, and its **Fab plugin is a separate zip on the same page, which you copy
into the engine** before Fab works in the editor. The commands are bash, run
from the repository's root folder unless a step says otherwise.
[Getting started](../getting_started.md) explains each step in more depth.

To build Linux packages on a Windows machine instead, see
[Cross-compile for Linux from Windows](../getting_started.md#cross-compile-for-linux-from-windows).

## Before you start

- **A distribution UE 5.8 supports:** Epic's
  [Linux development requirements](https://dev.epicgames.com/documentation/en-us/unreal-engine/linux-development-requirements-for-unreal-engine).
- **A GPU driver with Vulkan and ray tracing** (for NVIDIA, the proprietary
  driver): the project renders with Vulkan SM6. `vulkaninfo --summary` (in
  the `vulkan-tools` package) lists the GPU and driver Vulkan sees.
- **32 GB of memory or more.** URLab's generated MuJoCo code is heavy to
  compile; see [Out of memory while compiling](#out-of-memory-while-compiling).

## 1. Download and unpack the engine

1. Sign in at <https://www.unrealengine.com/linux> with your Epic account;
   the page needs one.
2. Download the newest **5.8** release of the engine. The zip is tens of GB.
3. Unzip it in a folder your user owns, in your home folder rather than as
   root under `/opt`, so that step 2 needs no `sudo`.

The repository's scripts find the engine through `UE_ROOT`: set it to the
folder that holds the engine's `Engine/` folder (`build_linux.sh` and
`package_linux.sh` fall back to `~/UnrealEngine`, `setup_urlab.sh` to the
macOS folder), and check that the editor is where the scripts expect it:

```bash
export UE_ROOT="$HOME/UnrealEngine"   # the folder with Engine/ in it
ls "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor"
```

Add the `export` line to `~/.bashrc` to keep it for later shells. The engine
brings its own clang and libc++
(`Engine/Extras/ThirdPartyNotUE/SDKs/HostLinux`), which builds the project
and, through the setup scripts, the native libraries.

## 2. Add the Fab plugin to the engine

The Linux engine download does not include the Fab plugin, the editor's
window onto Fab, which adds Fab packs to a project (step 7). It is a
separate download, built for each engine version:

1. On the same page, <https://www.unrealengine.com/linux>, download the
   **Fab** plugin for the engine version you downloaded in step 1 (a zip
   named like `Linux_Fab_5.8.x_<plugin version>.zip`). A plugin built for
   another engine version does not load.
2. The zip holds `Engine/Plugins/Fab`, so unzipping it in the engine's folder
   puts the plugin where the engine looks for it. Then check for the plugin
   and for its Linux downloader, the library **Add to Project** uses:

   ```bash
   unzip -q ~/Downloads/Linux_Fab_5.8*.zip -d "$UE_ROOT"
   ls "$UE_ROOT/Engine/Plugins/Fab/Fab.uplugin" \
      "$UE_ROOT/Engine/Plugins/Fab/ThirdParty/libBuildPatchInstallerLib.so"
   ```

   If the zip unpacks somewhere else, copy the `Fab` folder from its
   `Engine/Plugins` to `$UE_ROOT/Engine/Plugins/Fab`.
3. Nothing to turn on: the plugin is on by default in every project
   (`"EnabledByDefault": true` in `Fab.uplugin`). If the editor shows no Fab
   entries in step 7, look for **Fab** under **Edit > Plugins**, turn it on,
   and restart the editor.

The page has a **Quixel Bridge** plugin for 5.8 as well. It installs the same
way, into `Engine/Plugins/Bridge`, and opens from **Window > Get Content >
Quixel Bridge**. The project does not need it.

## 3. Install the build tools

git, CMake 3.24 or later, make, unzip, and optionally Ninja (the RTPS build
uses it when it is there). On Ubuntu or Debian:

```bash
sudo apt install git cmake make ninja-build unzip vulkan-tools
```

On Fedora, `sudo dnf install` the same packages. Check `cmake --version`:
Ubuntu 22.04's is 3.22, older than 3.24, so take a newer one from
[Kitware's APT repository](https://apt.kitware.com) or with
`pip install --user cmake`.

No system compiler is needed, and none is used: the scripts build the native
libraries with the engine's clang and libc++. Libraries built with the
system's gcc and libstdc++ do not load in the editor
([below](#undefined-std-symbols-when-the-editor-starts)).

**Python 3.10 or later** (optional) runs the
[remote-control scripts](../remote_and_scripting.md).

## 4. Clone the repository

```bash
git clone --recursive https://github.com/rammp-org/ramms-sim.git
cd ramms-sim
```

After a clone without `--recursive`, fetch the submodules with
`git submodule update --init --recursive`. The private assets submodule is
optional and skipped by default:
[Clone with submodules](../getting_started.md#1-clone-with-submodules).

## 5. Build the native libraries and the editor

```bash
Scripts/build_linux.sh --editor-only
```

With `UE_ROOT` set (step 1), the script:

1. runs `Scripts/setup_urlab.sh`, which applies the one patch URLab's nested
   CoACD source needs, builds URLab's dependencies (MuJoCo, CoACD and libzmq)
   and its ProtoSpec with the engine's clang, stages URLab's runtime
   libraries, and generates project files;
2. builds the RTPS plugin's native library (`Scripts/build_rtps_native.sh`),
   which fetches the pinned espp and rammp-rtps sources, so it needs network
   access;
3. builds `RammsEditor`.

Without `--editor-only` it also builds the `Ramms` game target. `--no-rtps`
leaves RTPS out, `--skip-urlab` skips the URLab setup once it is done, and
`CONFIG=Shipping` (or `DebugGame`) picks the configuration. After a change to
C++ only, building the editor is enough:

```bash
"$UE_ROOT/Engine/Build/BatchFiles/Linux/Build.sh" RammsEditor Linux Development -Project="$PWD/Ramms.uproject" -WaitMutex
```

## 6. Open the project

```bash
"$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$PWD/Ramms.uproject"
```

The first start compiles shaders for a long while, then opens `Map_Demo`.
If the editor's menus, tooltips or focus misbehave under Wayland, start it
on X11 (XWayland) instead:

```bash
SDL_VIDEODRIVER=x11 "$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$PWD/Ramms.uproject"
```

## 7. Add the Fab content

Most of the Fab content the project uses is not in the repository: the packs
are large, and Fab's license has each user claim the free packs themselves.
Without them the project still builds and runs, with missing assets in the
example maps and proxy meshes for the crowd.

Open Fab in the editor from **Window > Get Content > Fab**, the **Fab**
button on the Content Browser's toolbar, or the level editor's **Quickly add
to the project** menu, and sign in with your Epic account from the profile
icon in the Fab window.

- **City Sample Crowds**, for the pedestrian crowds. Claim it on
  [Fab](https://www.fab.com/search?q=city%20sample%20crowds) (free; any
  browser works), then click **Add to Project** on it in the Fab window. Fab
  downloads it into the project's `Content/CitySampleCrowd`. Restart the
  editor: on its next start RammsCrowd moves the pack to
  `/Game/Fab/CitySampleCrowd`, where the crowd assets look for it (a few
  minutes, once, with notifications). See
  [RammsCrowd's SETUP.md](https://github.com/rammp-org/ramms-crowd/blob/main/doc/SETUP.md).
- **The example maps' packs** (optional): furniture, supermarket props and
  street environments, added the same way. A map that uses a pack you have
  not added shows placeholders for those actors.

Fab on Linux has rough edges, by Linux users' reports on Epic's forums:

- **Signing in:** with some keyboard layouts the sign-in form does not take
  `@`. Switch to a US English layout while you sign in.
- **The Fab window stays blank or never finishes loading:** check that the
  plugin is the Linux build for your exact engine version (step 2), then
  restart the editor. If it still fails, add the pack on a Windows or Mac
  machine instead: add it to any UE 5.8 project there, copy that project's
  `Content/CitySampleCrowd` folder into this checkout's `Content/`, and start
  the editor, which moves it as above.
- **Code plugins** from Fab do not install from the Fab window on Linux. The
  project uses none.

## 8. Check the setup

Press **Play** in `Map_Demo` to start the simulation; how to drive is in
[Controls and input](../controls.md). With the editor closed,
the automation tests check the build:

```bash
"$UE_ROOT/Engine/Binaries/Linux/UnrealEditor" "$PWD/Ramms.uproject" \
  -ExecCmds="Automation RunTests Ramms.RobotPawn;Quit" \
  -unattended -nullrhi -ReportExportPath="$PWD/Saved/AutomationReports"
```

`RunTests Ramms` runs all of them
([Running the automation tests](../getting_started.md#running-the-automation-tests)).

## Packages and headless runs

- `Scripts/package_linux.sh` cooks and packages the project into
  `Packaged/Linux`, building the RTPS library first when it is missing or
  out of date. `MAPS="Map_GraspTest+Map_CurbTest"` cooks only those maps,
  `CONFIG=Shipping` builds for scale, `NO_RTPS=1` leaves RTPS out, and
  `CLEAN=1` cooks from scratch (after changing C++ classes, plugins or
  submodules).
- `Scripts/run_headless.sh [MAP] [INSTANCE]` starts a packaged build with no
  display but a real Vulkan renderer, so cameras render and the GPU sensors
  trace (`-nullrhi` would turn both off). `INSTANCE` keeps several on one
  machine apart: each has its own folder and ports.
  [Several headless instances](../parallel_headless.md) walks through starting,
  checking and driving them. The plan for cluster runs, with the container definition in
  `containers/ramms.def`, is in
  [Parallel simulation](../PARALLEL_SIM_PLAN.md).
- [Pixel Streaming](../PIXEL_STREAMING.md) streams a packaged build to a
  browser.

## Keeping up to date

After a `git pull`, check the submodules out at the commits it pins. When the
build asks for it (or the pull moved `Plugins/unreal-robotics-lab` or
`Plugins/RammsRtps`), run `Scripts/build_linux.sh --editor-only` again; it
rebuilds URLab's dependencies each time, and the RTPS library only when it is
out of date.

```bash
git pull
git submodule update --init --recursive
```

After a new engine release, download the Fab plugin (and Bridge, if you use
it) for that release too (step 2): a plugin built for the old one does not
load in the new engine.

## Troubleshooting

Build errors that are the same on every platform are in
[Troubleshooting](../getting_started.md#troubleshooting) in Getting started.
These are Linux's own.

### Undefined `std::` symbols when the editor starts

A native library was built with the system's compiler and libstdc++ rather
than the engine's clang and libc++. Run `Scripts/setup_urlab.sh` (with
`UE_ROOT` set) to build URLab's libraries again with the engine's toolchain;
it also drops a ProtoSpec build folder configured with another compiler.

### `no UE clang toolchain found under '...'`

`UE_ROOT` does not name the engine's folder: set it to the folder that holds
`Engine/` (step 1).

### `'protospec/profile.h' file not found`

ProtoSpec is not built: run `Scripts/setup_urlab.sh`, which builds it on
Linux after URLab's dependencies.

### `cp: skipping file ..., as it was replaced while being copied`

The editor build failed copying URLab's versioned `.so` links into
`Binaries/Linux`. `Scripts/setup_urlab.sh` stages them before the build; run
it again, then build.

### Out of memory while compiling

The compiler is killed, or the machine stalls, during the build: each of
URLab's large generated files can take several GB to compile, and the build
runs many at once. Run fewer at a time:

```bash
"$UE_ROOT/Engine/Build/BatchFiles/Linux/Build.sh" RammsEditor Linux Development -Project="$PWD/Ramms.uproject" -WaitMutex -MaxParallelActions=4
```
