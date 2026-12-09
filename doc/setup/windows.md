# Setup on Windows

From a new Windows 10 or 11 machine to RAMMS-Sim open in the editor. The
commands are PowerShell, run from the repository's root folder unless a step
says otherwise. [Getting started](../getting_started.md) explains each step
in more depth.

## 1. Install Unreal Engine 5.8

1. Install the Epic Games Launcher from <https://www.unrealengine.com/download>
   and sign in with your Epic account.
2. Under **Unreal Engine > Library**, click **+** next to **Engine
   Versions**, choose the newest **5.8** release and click **Install**. It
   installs into `C:\Program Files\Epic Games\UE_5.8` by default, the folder
   the commands below use.
3. The default install options are enough. Add, in the install dialog or
   later from the engine's menu in the Library (**Options**):
   - **Linux** under **Target Platforms**, only to
     [cross-compile Linux builds](../getting_started.md#cross-compile-for-linux-from-windows);
   - **Editor symbols for debugging**, only to debug into the engine's code.

The Fab and Quixel Bridge plugins come with the engine
(`Engine\Plugins\Fab`, `Engine\Plugins\Bridge`) and are on by default.

## 2. Install Visual Studio and git

**Visual Studio 2026**, or **Visual Studio 2022** version 17.14, kept up to
date (the Community edition is fine). In the **Visual Studio Installer**,
select:

- the **Desktop development with C++** and **Game development with C++**
  workloads;
- under **Individual components**: **C++ CMake tools for Windows**,
  **Windows 11 SDK (10.0.22621.0)** and **.NET Framework 4.6.2 targeting
  pack**. **IDE support for Unreal Engine** is optional.

These are the components the engine suggests, in
`Engine\Config\Windows\Windows_SDK.json`. UE 5.8 compiles with MSVC
14.44.35211 or later (Visual Studio 2022) or 14.50.35723 or later (Visual
Studio 2026), and takes 14.50 when both are installed; the build log names
it (`Using Visual Studio 14.xx.xxxxx toolchain`). A library built with a
newer toolset than that one fails to link
([`LNK2019 __std_min_element_8u`](../getting_started.md#lnk2019-unresolved-external-symbol-__std_min_element_8u)),
so the native libraries' build scripts in step 4 pick the same toolset and
build in its environment, with the CMake and Ninja that **C++ CMake tools for
Windows** installs. Nothing has to be on PATH for them: run them from a plain
PowerShell (in a Developer PowerShell they use that prompt's toolset).

**Git for Windows**, from <https://git-scm.com/download/win>.

**Python 3.10 or later** (optional), for the
[remote-control scripts](../remote_and_scripting.md) and pre-commit.

## 3. Clone the repository

A short path, such as `C:\dev\ramms-sim`, keeps clear of Windows' 260-character
path limit, which the deeper submodule and build folders can reach.

```powershell
git clone --recursive https://github.com/rammp-org/ramms-sim.git
cd ramms-sim
```

After a clone without `--recursive`, fetch the submodules with
`git submodule update --init --recursive`. The private assets submodule is
optional and skipped by default:
[Clone with submodules](../getting_started.md#1-clone-with-submodules).

## 4. Build the native libraries

URLab's dependencies (MuJoCo, CoACD and libzmq), then its ProtoSpec, which
`build_all.ps1` does not cover:

```powershell
.\Plugins\unreal-robotics-lab\third_party\build_all.ps1
.\Plugins\unreal-robotics-lab\protospec\build.ps1
```

Both scripts find everything from their own folder, so they run from any
folder. The first to run in a PowerShell session names the toolset they build
with (`MSVC toolset 14.xx.xxxxx (...), as Unreal builds with`); the whole run
takes a few minutes the first time. If PowerShell refuses with "running
scripts is disabled on this system", run each one as
`powershell -ExecutionPolicy Bypass -File <script>`, for example
`powershell -ExecutionPolicy Bypass -File .\Plugins\unreal-robotics-lab\third_party\build_all.ps1`.
A copy of `build_all.ps1` outside a complete checkout stops and says how to run
it.

Then the RTPS plugin's native library, which robot software needs to talk to
the simulator ([Robot software over RTPS](../remote_and_scripting.md#robot-software-over-rtps)).
It fetches the pinned espp and rammp-rtps sources, so it needs network
access. Without it the project builds with RTPS left out.

```powershell
powershell -ExecutionPolicy Bypass -File Scripts\build_rtps_native.ps1
```

Run this step again when a `git pull` moves the `unreal-robotics-lab`
submodule (the build stops with `MuJoCo install is missing
'...INSTALLED_SHA.txt'`) or `Plugins/RammsRtps` (`RammsRtps: the native
install is stale`).

## 5. Build and open the project

```powershell
$UE = "C:\Program Files\Epic Games\UE_5.8"
& "$UE\Engine\Build\BatchFiles\Build.bat" RammsEditor Win64 Development -Project="$PWD\Ramms.uproject" -WaitMutex
```

Then open `Ramms.uproject` (double-click it). Opening it without building
first also works: the editor offers to build the missing modules. The first
start compiles shaders for a while, then opens `Map_Demo`.

For Visual Studio, right-click `Ramms.uproject` and choose **Generate Visual
Studio project files**
([from the command line](../getting_started.md#regenerate-ide-project-files-optional)).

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
Quixel Bridge is under **Window > Get Content > Quixel Bridge**; the project
does not need it.

## 7. Check the setup

Press **Play** in `Map_Demo` to start the simulation; how to drive is in
[Controls and input](../controls.md). With the editor closed,
the automation tests check the build:

```powershell
& "$UE\Engine\Binaries\Win64\UnrealEditor-Cmd.exe" "$PWD\Ramms.uproject" `
  -ExecCmds="Automation RunTests Ramms.RobotPawn;Quit" `
  -unattended -nullrhi -ReportExportPath="$PWD\Saved\AutomationReports"
```

`RunTests Ramms` runs all of them
([Running the automation tests](../getting_started.md#running-the-automation-tests)).

## Keeping up to date

After a `git pull`, check the submodules out at the commits it pins, and
build the native libraries again when the build asks (step 4):

```powershell
git pull
git submodule update --init --recursive
```

## Troubleshooting

- **A build error by its text:**
  [Troubleshooting](../getting_started.md#troubleshooting) in Getting
  started.
- **`Build.bat` fails while another project's editor is open** on the same
  engine: Live Coding in that editor holds the engine's build lock. Close it,
  or add `-NoHotReloadFromIDE` to the build command.
- **`git clone` fails with "Filename too long":** enable long paths
  (`git config --global core.longpaths true`) and clone again, or clone to a
  shorter path.
