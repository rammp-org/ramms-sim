# Setup on macOS

From a Mac on macOS 14 (Sonoma) or later, UE 5.8's minimum, to RAMMS-Sim
open in the editor. The commands are for the Terminal (zsh or bash), run from
the repository's root folder unless a step says otherwise.
[Getting started](../getting_started.md) explains each step in more depth.

## 1. Install Unreal Engine 5.8

1. Install the Epic Games Launcher from <https://www.unrealengine.com/download>
   and sign in with your Epic account.
2. Under **Unreal Engine > Library**, click **+** next to **Engine
   Versions**, choose the newest **5.8** release and click **Install**. It
   installs into `/Users/Shared/Epic Games/UE_5.8` by default, which is where
   the setup script looks unless `UE_ROOT` says otherwise.

The Fab and Quixel Bridge plugins come with the engine and are on by
default.

## 2. Install Xcode, CMake and git

**Xcode** from the App Store. UE 5.8 accepts Xcode 15.2 to 27.x; Epic builds
with 26.1.1 (`Engine/Config/Apple/Apple_SDK.json`). Open it once, so that it
finishes installing its components, then install the command-line tools:

```bash
xcode-select --install
```

Unreal finds Xcode through `xcode-select`. If `xcode-select -p` prints
`/Library/Developer/CommandLineTools` rather than a folder inside
`Xcode.app`, point it at Xcode:

```bash
sudo xcode-select --switch /Applications/Xcode.app
```

**CMake 3.24 or later**, for the native libraries, for example with
[Homebrew](https://brew.sh):

```bash
brew install cmake ninja
```

Ninja is optional; the RTPS build uses it when it is there. **git** comes
with the command-line tools. **Python 3.10 or later** (optional) runs the
[remote-control scripts](../remote_and_scripting.md).

## 3. Clone the repository

```bash
git clone --recursive https://github.com/rammp-org/ramms-sim.git
cd ramms-sim
```

After a clone without `--recursive`, fetch the submodules with
`git submodule update --init --recursive`. The private assets submodule is
optional and skipped by default:
[Clone with submodules](../getting_started.md#1-clone-with-submodules).

## 4. Build the native libraries

One script does all of it: it applies the one patch URLab's nested CoACD
source needs, builds URLab's dependencies (MuJoCo, CoACD and libzmq), builds
the RTPS plugin's native library, and generates the Xcode project files.

```bash
Scripts/setup_urlab.sh
```

With the engine somewhere other than the launcher's default, give its folder:
`UE_ROOT="/path/to/UE_5.8" Scripts/setup_urlab.sh`. The RTPS build fetches the
pinned espp and rammp-rtps sources, so it needs network access; `--no-rtps`
leaves RTPS out. The script is safe to run again, and has to be after a
`git pull` that moves the `unreal-robotics-lab` submodule, after
`git submodule update --recursive` (which reverts the CoACD patch), and after
a `Plugins/RammsRtps` bump. Its other options:
[step 2 in Getting started](../getting_started.md#2-build-the-unreal-robotics-lab-third-party-dependencies).

## 5. Build and open the project

```bash
UE="/Users/Shared/Epic Games/UE_5.8"
"$UE/Engine/Build/BatchFiles/Mac/Build.sh" RammsEditor Mac Development -Project="$PWD/Ramms.uproject" -WaitMutex
```

Then open `Ramms.uproject` (double-click it), or start the editor on it:

```bash
"$UE/Engine/Binaries/Mac/UnrealEditor.app/Contents/MacOS/UnrealEditor" "$PWD/Ramms.uproject"
```

Start the binary inside `UnrealEditor.app/Contents/MacOS/`: the bare
`Engine/Binaries/Mac/UnrealEditor` stub fails with "Failed to find game
directory". The first start compiles shaders for a while, then opens
`Map_Demo`.

## 6. Add the Fab content

Most of the Fab content the project uses is not in the repository: the packs
are large, and Fab's license has each user claim the free packs themselves.
Without them the project still builds and runs, with missing assets in the
example maps and proxy meshes for the crowd.

- **City Sample Crowds**, for the pedestrian crowds. Claim it on
  [Fab](https://www.fab.com/search?q=city%20sample%20crowds) (free), then add
  it to the project, either from the launcher (**Fab Library > City Sample
  Crowds > Add to Project**, choosing Ramms) or in the editor (**Window > Get
  Content > Fab**, then **Add to Project** on the pack). Restart the editor:
  on its next start RammsCrowd moves the pack from `/Game/CitySampleCrowd`
  to `/Game/Fab/CitySampleCrowd`, where the crowd assets look for it (a few
  minutes, once, with notifications). See
  [RammsCrowd's SETUP.md](https://github.com/rammp-org/ramms-crowd/blob/main/doc/SETUP.md).
- **The example maps' packs** (optional): furniture, supermarket props and
  street environments, added the same way. A map that uses a pack you have
  not added shows placeholders for those actors.

The Fab window also opens from the **Fab** button on the Content Browser's
toolbar, and from the level editor's **Quickly add to the project** menu.

## 7. Check the setup

Press **Play** in `Map_Demo` to start the simulation; how to drive is in
[Controls and input](../controls.md). With the editor closed,
the automation tests check the build:

```bash
"$UE/Engine/Binaries/Mac/UnrealEditor.app/Contents/MacOS/UnrealEditor" "$PWD/Ramms.uproject" \
  -ExecCmds="Automation RunTests Ramms.RobotPawn;Quit" \
  -unattended -nullrhi -ReportExportPath="$PWD/Saved/AutomationReports"
```

`RunTests Ramms` runs all of them
([Running the automation tests](../getting_started.md#running-the-automation-tests)).

## What is different on a Mac

- **RTPS needs Local Network permission.** macOS 15 and later block an
  app's local-network traffic until you allow it, and every RTPS send fails
  with "No route to host": allow the editor (or the packaged app) under
  **System Settings > Privacy & Security > Local Network**.
- **Remote execution** (`Scripts/editor_remote_exec.py`) reaches the editor
  by a unicast to `127.0.0.1:6766`, since macOS often has no route for the
  multicast group the other platforms use.
- **`-game` logs** go to `~/Library/Logs/Ramms/Ramms.log`, not the project's
  `Saved/Logs`.
- **Packaged builds:** the project cooks for Metal SM6 only, which the engine
  turns off on M1 chips, so a packaged build does not run on an M1 Mac (the
  editor does). A Mac package also lacks URLab's libraries, and stops at once
  on `libzmq.5.dylib`; [Pixel Streaming's notes](../PIXEL_STREAMING.md#packaged-build-gotchas-mac-test-campaign-2026-08-19)
  have the workaround.

## Keeping up to date

After a `git pull`, check the submodules out at the commits it pins. When the
build asks for it (or the pull moved `Plugins/unreal-robotics-lab` or
`Plugins/RammsRtps`), run the setup script again; it rebuilds URLab's
dependencies each time, and the RTPS library only when it is out of date:

```bash
git pull
git submodule update --init --recursive
Scripts/setup_urlab.sh
```

## Troubleshooting

A build error by its text:
[Troubleshooting](../getting_started.md#troubleshooting) in Getting started.
