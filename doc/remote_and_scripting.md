# Scripting and remote control

<sub>[README](../README.md) · [Getting started](getting_started.md) · [Features](features.md) · [Controls and input](controls.md) · [Scripting and remote control](remote_and_scripting.md) · [World generation](world_generation.md)</sub>

Driving RAMMS-Sim from outside: Python in the editor, the ramms-tools CLIs over Remote Control, robot software over RTPS, a browser over Pixel Streaming, and AI assistants over MCP.

- [Python integration](#python-integration)
- [ramms-tools (Remote Control API)](#ramms-tools-remote-control-api)
- [Robot software over RTPS](#robot-software-over-rtps)
- [Pixel Streaming (remote browser access)](#pixel-streaming-remote-browser-access)
- [MCP server (AI assistants in the editor)](#mcp-server-ai-assistants-in-the-editor)

## Python Integration

`Scripts/editor_remote_exec.py` is a dependency-free client for UE's Python
Remote Execution. It runs a snippet or a script file inside a running editor
and prints the editor-side output:

```bash
python Scripts/editor_remote_exec.py --code "unreal.log('hi')"
python Scripts/editor_remote_exec.py --file path/to/script.py
python Scripts/editor_remote_exec.py --eval "unreal.SystemLibrary.get_project_directory()"
```

Remote Execution is enabled in this project's settings (multicast
239.0.0.1:6766, loopback). For another project, enable it under **Edit >
Project Settings > Plugins > Python > Remote Execution > Enable Remote
Execution**.

The PIE test runners under `Scripts/pie_tests/` drive the editor through it.

### Driving the arm from Python

The arm's IK controller (`RammsMjEndEffectorController`) takes its targets in
MuJoCo's convention: metres, relative to the arm's base frame (or the MuJoCo
world with `track_base_frame` off), with y pointing left (Unreal's −Y), and it
places the gripper's pinch point, not the wrist. The rest of the Python surface
(`MjBody.get_world_position`, actor locations) is in Unreal world centimetres.
The table, the call-by-call details and a world-to-target conversion are in
[RammsMujocoSupport's README](https://github.com/rammp-org/ramms-mujoco-support#the-arms-target-frames-units-and-conversions)
(`Plugins/RammsMujocoSupport/README.md` in a checkout).

### Recording a run for video

The physics backend does not run in real time under the Movie Render Queue, so
to film a simulated behaviour, record it first and play the recording back in a
Level Sequence afterwards. `Scripts/record_transforms.py` records every visible
mesh on an actor each editor tick, keyed on the physics clock
(`RammsRobotBaseComponent.GetSimulationTime`, `mjData.time` on the MuJoCo
backend), plus the rest of the level's static meshes once, as one JSON file.
Run it through `editor_remote_exec.py` while PIE is running, `begin <out.json>
[<actor label>]` before the behaviour and `end` after it (the default actor is
the first Pawn with a `RammsRobotBaseComponent`). The file's header documents
the format. The playback side (clustering the meshes into their rigid bodies,
keying a Level Sequence, rendering) is a consumer's concern; the first one is
the curb negotiation video.

### ramms-tools (Remote Control API)

The sister repository [ramms-tools](https://github.com/rammp-org/ramms-tools)
(`pip install -e ../ramms-tools`) is the supported way for programs and users
to drive RAMMS from outside the editor. It talks to the engine's **Remote
Control API** (HTTP port 30010, in the editor and in `-game` / packaged
builds with the plugin; outside the editor the web server starts only with
`-RCWebControlEnable` on the command line) and ships a library plus CLIs: `ramms-control`,
`ramms-curb`, `ramms-sensors`, `ramms-kinova`, `ramms-rammp-gen1`,
`ramms-gripper`, `ramms-pose`, `ramms-imu`, `ramms-stream`, `ramms-notify`,
`ramms-status`, `ramms-tui`, and `ramms-worldgen` for
[world generation](features.md#world-generation-procedural-randomized-environments).

For any robot with a control surface (the RAMMP Gen1 and Gen2 curb pawns, the
chair, the lift-drive bases; the Gen2 pawn and the lift-drive bases come with
the private assets):

- `ramms-control` lists robots and their controls, sets, triggers and releases
  them, drives (`drive --forward 0.3 --seconds 2`, strafing in holonomic modes)
  and switches drive modes (`mode holonomic`).
- `ramms-curb` reads a crossing's phase and status, toggles curb assist and the
  Gen1 crossing style, shows what Gen2 senses ahead (`detect`: step height,
  edge distance, approach angle, far side) and runs a crossing
  (`go --wait` starts it, holds the stick forward as a rider would while it
  runs and prints the phase log and stats). It also reads and sets the Gen2 seat.
- `ramms-sensors` lists, adds and reads ToF, sonar and IMU sensors and capture
  cameras, and streams a camera's colour, depth, motion vectors and segmentation
  mask over RMSS (`streams start`, `camera front_camera --save shots`).
- The TUI's Robot tab shows the same live.

A Remote or Autonomy command on a Continuous or Velocity control (the drive
axes, the jog, arm and camera rates, a raw `motor.<id>` speed in a robot's
low-level mode) lasts only while its source is heard from. Once nothing has
come from that source on the robot's control surface for the deadman's window
(`DeadmanSeconds`, 0.3 s) plus a grace of the last two frames, the control
springs back to its default: a Continuous one as if released, a Velocity one by
being commanded its default (0, stop). Heard is per source, not per control:
any command the surface applies from that source -- a set, a trigger, a
release, of any control -- keeps all of its held controls, so a client sending
its controls one request at a time is not taken for gone between them, and a
control it set once stays while it keeps sending others. The grace means a long
frame (an editor throttled to 3 frames a second in the background, a hitch) is
not taken for silence.

Remote Control carries no client identity, and `Source` is whatever the caller
passes: any client may send as `Autonomy` (which outranks `Remote` and local
input) or as `Script` (whose commands never lapse). Two clients sending as the
same source keep each other's commands alive.

ramms-tools re-sends held commands at 10 Hz, one batched request per round,
and releases them at the end, so a client that drops off stops the robot within
about 0.3 s plus two frames. Position, Enum and Action controls, keyboard,
gamepad, touch and Script commands, and the robot's own commands (a drive
mode's stance, a curb crossing holding the arm still) stay until they are
changed or released. A drive-mode switch carries held drive commands into the
new mode as of when they were sent, so it gives a client that already went
quiet no fresh lease. Details: the RammsCore README, "The drive deadman".

Robot sensing goes through `URammsSensorRigComponent` (RammsCore). The Gen1
curb pawn ships with one (`SensorRig`: `imu`, `front_tof`, `front_sonar` and an
RGB-D `front_camera` at the front of the chassis), as does the Gen2 curb pawn in
the private assets, and `URammsSensingBridge` adds the same sensors to any robot
at runtime (`ramms-sensors --robot <chair> rig apply chair`; without `--robot` a
preset goes on the first robot found). Sensing changes need a play world (PIE or
a game).

A rig camera streams on RMSS channels C, C+100, C+200 and C+300 as
`camera/<name>/color`, `camera/<name>/depth`, `motion/<name>` and
`mask/<name>`. These use the stream ids and the `group`, `role` and `fmt`
metadata that ramms-tools' `StreamSender` uses, with one difference: colour goes
out as `FrameRGB`, not `StreamSender`'s `ImageData`. Robots carry cameras with
the same name (`front_camera`), so a client picks a robot's camera by the frame
metadata's `actor` (and its channel), never by name alone. RMSS needs no header
or version change for this.

The sim sends frames only to a client that has subscribed (an empty Subscribe
means every channel), so a send-only client such as `StreamSender` is never
queued frames, and a camera role is built only while a subscriber wants it.
Over the bridge, `save_to_disk` is refused, and `StopCameraStreams` stops only
what the bridge started.

IMU data comes from the physics engine that simulates the body, and needs no
IMU component:

- `URammsPhysicsImuSubsystem` samples MuJoCo bodies (the RammsMujocoSupport
  provider, at each MuJoCo step) and Chaos bodies or bones (at each physics
  step) at the sensor's point.
- The acceleration is what an accelerometer reads (+g up at rest).
- `URammsIMUSensorComponent`'s `Source` (Auto by default) uses the same
  samples, averaged over its update interval. It differences its own transform
  (`Kinematic`) for a body no engine simulates, or when `bUsePhysicsVelocity`
  is off.
- Remote callers read the latest sample (`URammsSensingBridge::ReadBodyImuJson`,
  `ramms-sensors imu --body chassis`) or every physics-step sample: in batches
  over Remote Control (`ReadImuSamplesJson`), or as a continuous RMSS stream
  (`StartImuStreamJson`).
- Remote callers share 32 of a world's 64 IMU points (a read point expires
  after 10 s unread) and at most 8 IMU streams; a stream nobody has subscribed
  to for 30 s stops.

UE 5.6+ refuses remote **function calls** unless they are allow-listed.
`Config/DefaultRemoteControl.ini` lists:

- the RAMMS bridges (`RammsCoreBridge`, `RammsRemoteBridge`,
  `RammsWorldGenBridge`, `RammsSensingBridge`), whole: function libraries
  meant for remote use, with their own limits;
- function by function, what ramms-tools calls on the robot control surface,
  the drive-mode selector, the Gen1 and Gen2 curb controllers, the Gen2 seat,
  the Kinova arm, the gripper, the Gen1 lift controller, the skeletal pose
  component, the world generator, and the traffic spawner and signal clock;
- the few engine getters the tools use.

The list is checked against every function call: `/remote/object/call`, each
call inside `/remote/batch`, and the WebSocket server's calls. A call matches an
entry when the object's own class is the entry's class (or a subclass of it,
with `bAllowChildClasses`) and the function's UFUNCTION name equals
`FunctionName` (case ignored), wherever that function is declared -- an
inherited function is listed under the class it is called on. A class listed
whole exposes every Blueprint-callable function it has and inherits (a
component's `K2_DestroyComponent`, an actor's `K2_DestroyActor`), so add a new
call by `FunctionName` unless the class is a bridge meant for remote use.

`FunctionName` is optional in UE, so its value goes in parentheses:
`FunctionName=("SetControl")`. A bare `FunctionName="SetControl"` does not
parse; the entry is then left without a function and allows every function of
the class (and, with `bAllowChildClasses`, of every subclass).

The list does **not** cover property access. `/remote/object/property` reads
and writes any public property that is instance-editable in the editor, or
Blueprint-visible (and not read-only) in a game -- on any object a client can
name. Safety settings therefore are not instance-editable Blueprint-writable
properties: the control surface's deadman window (`DeadmanSeconds`) is a class
default, and the hold window that is writable (`ExternalHoldSeconds`) is used
within 0.1 to 2 s whatever it is set to.

Remote Control is reachable from the network: the HTTP server (:30010) binds
localhost by default, but the WebSocket server (:30020) listens on every
interface and carries the same calls and property access.

## Robot software over RTPS

The [RammsRtps](https://github.com/rammp-org/ramms-rtps#readme) plugin (`Plugins/RammsRtps`)
lets the simulator join an RTPS (DDS) network. The plugin itself starts nothing; RAMMS starts it
when asked to, and the possessed robot then publishes the same base topics the real robot does:

| Topic | Type | From |
| --- | --- | --- |
| `rt/base/odom` | `nav_msgs/Odometry` (frame `odom`, child `base_link`) | the robot's base body (Gen1: `chassis`) |
| `rt/tf` | `tf2_msgs/TFMessage` (`odom` -> `base_link`) | the same |
| `rt/base/imu` | `sensor_msgs/Imu` (frame `base_imu_link`) | the robot's IMU sensor component |

They match what the real robot's base publishes: reliable, 50 Hz (capped by the frame rate), REP-103/105 units and
frames, wall-clock UTC stamps. When possession moves to another robot (the robot picker), the
base topics move with it. Known gaps: odometry is the base body's true motion (no slip or drift
model), and `base_link` is that body's origin (on Gen1 the MuJoCo chassis, not the wheel-axle
centre, so turning in place shows a sideways velocity).

The names and types come from [rammp-rtps](https://github.com/rammp-org/rammp-rtps), so code built on espp, or a ROS 2 node, connects to the simulator as it would to the robot. There is no bridge.

### Driving the chair over RTPS: the motor boards

A robot with **motor boards** (`URammsMotorBoardsDriveMode`, `Source/Ramms/RammsMotorBoards.h`; the RAMMP Gen1 MuJoCo
pawn has them) also takes the commands the real chair's drive boards take, so the MIB's drive logic, or a host app
standing in for the MIB, drives the simulated chair through the same topics as the real one:

| Topic | Type | Direction |
| --- | --- | --- |
| `rammp/mib/motor_command/drive_left`, `.../drive_right` | `rammp/msg/MotorCommand` | to the robot (best effort) |
| `rammp/drive_left/motor_state`, `rammp/drive_right/motor_state` | `rammp/msg/MotorState` | from the robot, 20 Hz (best effort) |

Each board is [rammp-drive](https://github.com/rammp-org/rammp-drive)'s PACE RACER board emulator (`pace_racer_sim`,
from the `ThirdParty/rammp-drive` submodule; the behaviour in
rammp-rtps's `docs/RACER-MOTOR-API.md`): arming, the control modes, limits clamped to the board's ceilings, the setpoint
ramped at the command's `accel_limit`, the 200 ms command watchdog (a safe stop, then the wheel held under
`FAULT(WATCHDOG)`), latched faults cleared by a new `clear_fault_req_id`, and `ESTOP`. Its speed loop is the robot
base's velocity servo at the physics rate; a hold is a position loop on it; Hi-Z lets the wheel go. Signs are the
board's (counter-clockwise looking at the wheel face from outside), so forward is left positive, right negative.

The boards are a drive mode (`motor_boards`): the first command that asks a board to arm selects it, as the MIB taking
the chair, and from then the boards have the wheels. Selecting another mode (the mode button steps through them all)
takes the wheels back until the boards are next asked to arm, and RTPS stopping hands the robot back to its initial
mode. A board that is given the wheels back holds them where they are then, not where it last held them. The boards run
on the robot's simulated clock, so a paused simulation trips no watchdog, and resetting the simulation starts them
again (`DISARMED`, uptime from zero). Differences from the
chair: the torque ceiling defaults to none (the motor's own 60 N*m), because the MuJoCo Gen1 needs about 50 N*m to
break into a turn in place and the real hub20 profile's 34 N*m leaves it standing (set `TorqueCeilingNm` to 34 to see
it); and the sim's drive wheel is 18.4 cm in radius, the chair's 17.75 cm.

[rammp-drive](https://github.com/rammp-org/rammp-drive)'s `drive_node` is such a host app: the MIB's drive logic on
espp, from a PC gamepad (`--input gamepad`) or the HMI's topics (`--input hmi`), with `hmi_stub` to script the HMI.
`Scripts/rammp_gen1_mujoco/run_rammp_gen1_boards.sh` checks the loop: PIE with RTPS on, `drive_node` and `hmi_stub`
drive the chair forward and through a turn, and `drive_node` stopping mid-drive leaves the wheels held.

To use it:
1. Build its native library for each platform you run or package: `Scripts\build_rtps_native.ps1` on Windows (Win64; `-Platform Linux` or `-Platform LinuxArm64` for those), `Scripts/build_rtps_native.sh` on macOS and Linux (`Scripts/setup_urlab.sh` runs it). Each builds with the plugin's own `ThirdParty/build.ps1` or `build.sh`, only when the install is missing or out of date, so run it again after a `Plugins/RammsRtps` bump. The Linux build and packaging scripts (`build_linux_cross.ps1`, `build_all_linux_cross.ps1`, `build_linux.sh`, `package_linux.sh`) build it for the platform they build. `ramms_rtps_selftest` in the install's `bin` folder checks it without Unreal. On macOS 15 and later, allow the editor **Local Network** access. Build errors (`LNK2019 __std_min_element_8u`, a stale install) are in [Troubleshooting](getting_started.md#troubleshooting).
2. Rebuild RammsEditor (or whichever target you run) and restart the editor. The plugin compiles RTPS out while the native install is missing; the rebuild after step 1 compiles it back in, and the restart loads it. A simulator already built before step 1 has no RTPS until then.
3. Turn it on, in **Project Settings > Game > RAMMS Robot RTPS > Start RTPS** or with `-RammsRtps` (`-NoRammsRtps` keeps it off).
4. Point the robot software at domain 46 (`ROS_DOMAIN_ID=46`, or espp's `Config.domain_id`). The domain and network interface are the plugin's settings (**Project Settings > Plugins > RAMMS RTPS**, or `-RammsRtpsDomain=N`, `-RammsRtpsInterface=A.B.C.D`).

What RAMMS does with it is in `Source/Ramms/RammsRobotRtps.h`:
- `URammsRobotRtpsSubsystem` starts the participant when play begins, if asked to;
- `URammsRobotRtpsWorldSubsystem` gives the possessed robot an **RTPS Interface** running the **Robot Profile** setting (empty: the RAMMP base profile, the bindings in `RammsRobotRtpsBindings.h`). **Publish Base Topics** off gives it none. A Robot Profile that is set but does not load (missing, or not cooked into a package: add its folder to **Additional Asset Directories to Cook**) gives the robot no interface, with an error in the log.

Python, a level or a Blueprint can also stop and start it during play, and add endpoints of their own: the plugin's README shows how (`unreal.RammsRtpsSubsystem.get(world)`, `.stop()`, `.start(...)`).

Beyond the base topics, robots and levels can have topics and services of their own:
- **RTPS Publisher / Subscriber / Service Server** components and the **Call RTPS Service** node, on any actor, with a RAMMP message struct, your own C++ struct or a Blueprint struct (Python can use JSON);
- **interface profiles**: a robot's endpoints as a data asset, each with a binding that moves data between the robot and the message, run on the robot by an **RTPS Interface** component (the base topics are RAMMS's base profile).

The real robots use domain 0, which the plugin warns about by default (`DomainZeroPolicy`). On domain 0 nothing is filtered: the simulator's publishers and calls reach a real robot's command topics too, which is what a hardware-in-the-loop bench is for, so keep such a bench on an isolated network. The plugin's README covers joining from C++, Blueprint and Python, its settings, the components and profiles, and the `ramms_rtps_echo` check.

## Pixel Streaming (Remote Browser Access)

View and drive the sim from any web browser — desktop, tablet, or phone —
with no client install. Built on Unreal's Pixel Streaming 2 plugin (WebRTC):
the sim hardware-encodes its viewport and streams it out; browser
mouse/keyboard/touch input streams back in. It works for local dev sessions;
Pixel Streaming can serve several viewers of one stream, which has not been
tried with RAMMS. Watching headless cluster instances with it is planned
([Parallel simulation](PARALLEL_SIM_PLAN.md#live-viewing-of-cluster-instances)).

This is for the simulator. RammpUI, the operator interface on the chair's
Jetson, streams too, and that works on the Jetson. It does not use Pixel
Streaming, which has no LinuxArm64 build: it streams its own screen to
browsers with GStreamer and the Jetson's hardware encoder
([RammpUI: the operator interface](PIXEL_STREAMING.md#rammpui-the-operator-interface)).

Quick start (two processes + a browser):

```bash
# 1. Signalling server (one-time setup: clone Epic's PixelStreamingInfrastructure
#    at the UE5.8 branch, `npm install && npm run build`)
cd PixelStreamingInfrastructure/SignallingWebServer
node ./dist/index.js --serve --http_root ./www --player_port 8080 --streamer_port 8888
```

```powershell
# 2. Any -game or packaged launch, plus the connection URL flag
& "$UE\Engine\Binaries\Win64\UnrealEditor.exe" "$PWD\Ramms.uproject" Map_Demo `
  -game -windowed -resx=1280 -resy=720 `
  -PixelStreamingConnectionURL=ws://127.0.0.1:8888 -log
```

Then open **http://127.0.0.1:8080** and click into the page — WASD drives
the chair. Other devices on the LAN use the host's IP; extra viewers are
just extra tabs.

RAMMS automatically hardens the video path at startup (it swaps the default
streamer to a viewport-only capture producer — stock UE 5.8 captures every
window and goes silently black if e.g. a notification toast is open).

See **[PIXEL_STREAMING.md](PIXEL_STREAMING.md)** for macOS/Linux
launch commands, flags, architecture, troubleshooting, and multiple viewers
and demos.

## MCP Server (AI assistants in the editor)

UE 5.8 ships Epic's **Model Context Protocol** plugin, an MCP server that runs
inside the editor so an AI assistant can query and drive it. The plugin is
enabled in `Ramms.uproject`; it does not exist in 5.7.

The project ships the server settings in
`Config/DefaultEditorPerProjectUserSettings.ini`, so a fresh clone starts the
server automatically on `http://127.0.0.1:8000/mcp`:

```ini
[/Script/ModelContextProtocolEngine.ModelContextProtocolSettings]
ServerUrlPath=/mcp
ServerPortNumber=8000
bAutoStartServer=True
bEnableToolSearch=True
```

Those are defaults, not locks. **Edit > Editor Preferences > General > Model
Context Protocol** overrides them per user, and your choice is written to
`Saved/Config/<Platform>/EditorPerProjectUserSettings.ini`, which is not
tracked. To start the server for one session without changing any setting,
launch the editor with `-ModelContextProtocolStartServer` (add
`-ModelContextProtocolPort=N` to move the port).

**Connecting a client.** `.mcp.json` at the repo root is committed and points
at the endpoint above, so Claude Code picks it up on startup and asks once
whether to trust it. Other clients can generate their own config from the
editor console:

```
ModelContextProtocol.GenerateClientConfig <ClaudeCode|Cursor|VSCode|Gemini|Codex|All>
```

Check it is up with `lsof -nP -iTCP:8000 -sTCP:LISTEN`, or look for
`LogModelContextProtocol: Starting MCP server on port 8000` in the editor log.
The server only runs while the editor is open.

**If you override the port or path**, the committed `.mcp.json` still points at
the old endpoint, and the client fails to connect even though the server is
running. Regenerate it from the editor console after changing either setting:

```
ModelContextProtocol.GenerateClientConfig ClaudeCode
```

That rewrites `.mcp.json` from the values actually in effect. Keep the change
local unless the new endpoint is meant for everyone — the committed file is the
default the rest of the team gets.

**What it exposes.** Tool search is on, so `tools/list` returns three
meta-tools — `list_toolsets`, `describe_toolset`, `call_tool` — that front the
registered toolsets rather than registering every tool natively. Stock 5.8
contributes two (agent skills, editor context), and this project adds a third.

### The RAMMS toolset

`Content/Python/ramms_toolset/` registers `RammsToolset`, which exposes the
same surface the PIE runners in `Scripts/pie_tests/base_component/` drive, so an
assistant can inspect and command a running sim directly:

| Tool | Purpose |
|------|---------|
| `sim_status` | Is PIE running, which map, which robots are present |
| `begin_pie` / `end_pie` | Start play (optionally loading a map first) and stop it |
| `describe_controls` | A robot's control axes: ids, kinds, units, ranges |
| `read_control` | Live value, commanded target and arbitration owner, per axis |
| `set_control` / `release_control` | Command and release an axis as the Script source |
| `physics_status` | Active backend plus every motor's type, value and velocity |
| `newton_probe` | Whether Newton can run here (versions, solvers, why a GPU is not used) and the interpreter it would use |
| `newton_status` | Whether Newton is stepping the scene, and if not, why |

`Content/Python/init_unreal.py` registers it at startup, wired up through
`StartupScripts` in `Config/DefaultEngine.ini` — the engine only auto-runs
`init_unreal.py` from *plugin* content directories, not from the project's own,
so the entry is what makes it load.

Two things to know when calling the tools:

- **Every parameter is required**, even ones with Python defaults; the
  generated schema marks them all required. Pass `""` for `robot` to mean
  "the only robot present".
- **Iterate without restarting the editor.** After editing the module:

  ```python
  import toolset_registry, ramms_toolset
  toolset_registry.reload_module(ramms_toolset)
  ```

  which unregisters, reloads every submodule, and registers again.

For heavier scripting the Python Remote Execution route above is still there,
and the two agree by construction: the toolset wraps the same calls.

> **Note:** Epic's plugin warns that data sent through it to an LLM service is
> Licensed Technology under the UE EULA, and that you are responsible for
> ensuring your provider does not train on it. See EULA section 6(e).
