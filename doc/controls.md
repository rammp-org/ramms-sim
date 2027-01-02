# Controls and input

<sub>[README](../README.md) · [Getting started](getting_started.md) · [Features](features.md) · [Controls and input](controls.md) · [Scripting and remote control](remote_and_scripting.md) · [World generation](world_generation.md)</sub>

How to drive the simulated robots: what each public robot offers, the keys and gamepad buttons,
the HUD, the drive modes, curb and level assist, the stops, the cameras, and every control id.

Every robot describes what it can do as a **control surface**
(`URammsRobotControlSurfaceComponent`, "ControlSurface" on the pawn): a list of controls with an id,
a kind, units and a range. On a robot with a surface, every input reaches the robot through it,
never through a controller class or a motor name: the keyboard and gamepad (Enhanced Input), the
HUD, RammsAccess devices, Remote Control clients such as ramms-tools, Python in the editor and the
MCP toolset. For
scripted control see [Scripting and remote control](remote_and_scripting.md); for how the motors
behind the surface work see [Robot base component: design](base_component_controls.md).

- [The robots and what they offer](#the-robots-and-what-they-offer)
- [The control surface](#the-control-surface)
- [Keys and gamepad](#keys-and-gamepad)
- [The HUD](#the-hud)
- [Drive modes](#drive-modes)
- [Linkages, the seat and the position pad](#linkages-the-seat-and-the-position-pad)
- [Curb assist](#curb-assist)
- [Level assist](#level-assist)
- [The stops](#the-stops)
- [Cameras](#cameras)
- [Other ways in](#other-ways-in)
- [Control ids](#control-ids)
- [Tests](#tests)

## The robots and what they offer

| Pawn | Where it runs | Physics | What you drive |
|---|---|---|---|
| `/Game/Robots/BP_RammpGen1_Ramms`, the RAMMP Gen1 chair with the Kinova arm | `Map_Demo` and every map on the default game mode | Chaos | the differential drive, the lifts and caster arms (`lift.*`), the arm and gripper, the cameras, the stops; RammsAccess devices |
| `/Game/Robots/RammpGen1/BP_RammpGen1PoweredFront_Ramms`, RAMMP Gen1 on its own MJCF, with the seat, its occupant and the Gen3 arm | `Map_RammpGen1Curb_URL`, and the public curb and level maps (`/Game/Maps/Curb`, `/Game/Maps/Level`) as robot `rammp_gen1` | MuJoCo | the differential drive, the curb crossing (the `curb` drive mode), level assist, the lifts, the arm (`arm.*`, `arm.stow`) and gripper, the simulation (`sim.*`), the cameras, the stops |
| `/Game/Robots/BP_RammpGen1_Mujoco`, the Chaos chair carrying a MuJoCo arm | `Map_RammpTest_URL` | Chaos (arm: MuJoCo) | the drive and lifts through its surface; it has no `ControlInput`, so its keys come from the legacy polled `RammsKeyboardTeleopComponent` (W / S, A / D). By a reading of the code its base most likely drives the arm's articulation instead of the chair ([to check](base_component_controls.md#the-three-backends)) |
| `BP_Kinova_Gen3_Pawn` and `BP_Gen3_Mujoco`, the arm alone | `Map_ArmTest`, `Map_GraspTest`; `Map_GraspTestURL` | Chaos; MuJoCo | no control surface, so no HUD. The Chaos one polls the arm keys of the table below itself (`URammsEndEffectorTeleopComponent`); the MuJoCo one has no RAMMS input at all (its teleop's key polling is off), only URLab's own simulate widget and hotkeys |
| The RAMMP Gen2 lift-drive pawns, in the private `RammsPrivateAssets` plugin | the curb and level maps, when the plugin is mounted | MuJoCo | differential and holonomic drive modes, the curb crossing, level assist, the seat mechanism, the arm, the stops |

Which robot a level starts with, and how to choose another, is in
[Robot pawns and game modes](robot_pawn.md#game-modes-and-robot-selection).

## The control surface

On BeginPlay the surface gathers every component on the robot that implements
`IRammsControlContributor` (drive modes, lifts, linkages, the seat, curb and level assist, arm
teleop, cameras, the simulation, the robot choice) and adds two groups of its own:

- **Motors**: a raw `motor.<id>` control for every registry motor no contributor claims, so a
  freshly imported robot with only a `RobotBase` can already be moved
  (`bExposeUnclaimedMotors`). On a robot with a `low_level` drive mode they appear only while that
  mode is active.
- **Safety**: the robot's stops (`safety.*`), on every robot with a robot base
  (`bExposeSafetyControls`).

Nothing is wired by name: add a contributor to the actor and its controls appear. Every surface
registers with `URammsControlSurfaceRegistry` (a world subsystem in the RammsControl plugin), where
panels, input components and remote clients find it.

**Sources.** Every command names its source. Autonomy outranks Remote, which outranks the local
sources (Keyboard, Gamepad, Touch), which outrank Script. A Remote or Autonomy command holds its
control over lower sources for `ExternalHoldSeconds` (0.3 s) after it was last sent. A
Continuous or Velocity control held by a Remote or Autonomy source springs back once that source
has gone quiet for `DeadmanSeconds` (0.3 s): the **drive deadman**. A client re-sends what it
holds at 10 Hz or more (ramms-tools does). The rules in full: the RammsCore README,
[Sources and holds](https://github.com/rammp-org/ramms-core#sources-and-holds) and
[The drive deadman](https://github.com/rammp-org/ramms-core#the-drive-deadman).

Values are clamped to the control's range and unknown ids are refused. Releasing a Continuous
control springs it to its default; releasing a Position control stops holding its target.

The calls, on the component (Blueprint, Python, Remote Control): `DescribeControlSurface()`,
`SetControl(Id, Value, Source)`, `TriggerControl(Id, Source)`, `ReleaseControl(Id, Source)`,
`GetControlValue(Id)` (the live reading), `GetControlTarget(Id)` (the target held),
`GetControlText(Id)` (a Text control's words) and `GetControlSurfaceJson()`. In the editor:

```python
import unreal
w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_game_world()
cs = unreal.RammsRobotControlSurfaceComponent.find_control_surfaces(w)[0]
for a in cs.describe_control_surface().get_editor_property("axes"): print(a.get_editor_property("id"))
cs.set_control("drive.forward", 0.5, unreal.RammsControlSource.SCRIPT)
cs.release_control("drive.forward", unreal.RammsControlSource.SCRIPT)
```

Set values through these calls, not by writing properties of live components
(`set_editor_property` or Remote Control's property route on a playing robot).

## Keys and gamepad

Keys and gamepad buttons reach the robot through `URammsControlInputComponent` ("ControlInput" on
the pawn) and a `URammsControlInputMap` asset per robot family
(`/Game/Input/Ramms/DA_RammsInput_*`). The map names the mapping context to add and binds each
`UInputAction` to control ids. `Scripts/pie_tests/base_component/make_input_assets.py` writes all
of it and is the place to change a key.

| Map | Used by | Binds |
|---|---|---|
| `DA_RammsInput_RammpGen1` | both RAMMP Gen1 pawns with a `ControlInput` | drive, modes, curb, cameras, arm, gripper, stops, and motor groups A to C for the lifts (also the seat bindings of the shared set, which no Gen1 pawn has). No `sim.*`: on the Gen1 MuJoCo pawn pause, reset, step and the debug toggles are on the HUD only |
| `DA_RammsInput_Rider` | the RAMMP Gen2 pawns in the private plugin, which carry a rider | drive, modes, curb, seat, cameras, arm, gripper, stops and the simulation; no motor groups |
| `DA_RammsInput_LiftDriveLinkage`, `DA_RammsInput_LiftDriveHolonomic` | the lift-drive base pawns in the private plugin | the rider's set plus the legs as motor groups |

Binding modes: **Axis** (the action's value times Scale sets the control; Completed releases it;
2-D and 3-D actions feed `ControlId`, `ControlIdY`, `ControlIdZ`), **Stick** (as Axis, but X feeds
whatever the surface pairs with the Y control: `drive.turn` in a differential or curb mode,
`drive.strafe` in a holonomic one; Z feeds only what X and Y do not, so a twist turns a holonomic
base and does nothing on a differential one; in a RAMMP Gen2 curb crossing X keeps the pairing of
the mode the crossing came from; a stick held off centre while a mode switch changes what it drives
sends nothing until it is back at centre), **Action** (fires once per press; a Hold
trigger makes a button need holding; on an Enum control such as `drive.mode` it steps to the next
choice) and **Increment at rate** (a held key moves a Position target at `RatePerSecond`, clamped
to the range; the motor holds where you let go). Ids may be wildcards (`linkage.*.height`), so one
map serves a robot family. Each press is reported with the source of the device whose key is down:
`Gamepad` for a gamepad's, otherwise `Keyboard`.

`IMC_RammsRobot`, the one mapping context every map uses:

| Keys | Action | Binds to |
|---|---|---|
| W / S, A / D, Q / E; left stick, pad RB + right stick X | `IA_Ramms_DriveStick` (3-D, Stick) | `drive.forward` (W / S, stick Y); X (A / D, stick X) the mode's pair: `drive.turn` in a differential mode, `drive.strafe` in a holonomic one; Z (Q / E, RB + right stick X: a twist) `drive.turn` where X does not turn |
| pad right stick (no shoulder button held) | `IA_Ramms_CameraLook` (2-D) | `camera.orbit_yaw` / `camera.orbit_pitch`: orbits the active camera, or looks around with a first-person one |
| pad LB, pad RB | `IA_Ramms_PadLift` / `IA_Ramms_PadTwist` | nothing themselves: held, they move the right stick off the camera onto the lifts (LB) or the twist (RB) |
| Tab; pad View | `IA_Ramms_DriveMode` | `drive.mode` (the next mode in the selector's `CycleModeIds`) |
| Enter; pad A | `IA_Ramms_CurbCross` | `curb.assist` (on / off) |
| End held; pad B held (0.5 s) | `IA_Ramms_CurbStop` | `curb.abort` |
| pad d-pad | `IA_Ramms_SeatJog` (2-D) | `seat.jog_fore_aft` / `seat.jog_up` |
| pad X held (0.5 s) | `IA_Ramms_SeatReset` | `seat.reset` |
| E / Q | `IA_Ramms_LinkageHeight` | `linkage.*.height` (6 cm/s), only in a map that binds it; Q / E's twist turns nothing on a differential drive |
| Y / H, T / B, Z / X, C / V; pad LB + right stick Y (A), pad RT / LT (B), pad LB + right stick X (C) | `IA_Ramms_MotorGroupA..D` | per family: on RAMMP Gen1 the drive-wheel elevators (A, 30 deg/s), the translators (B, 10 cm/s) and the caster arms (C, 30 deg/s) |
| N; pad Y / Home; pad right stick click | `IA_Ramms_CameraNext` / `CameraReset` | `camera.next` / `camera.reset` |
| I / K, J / L, U / O | `IA_Ramms_ArmMove` (3-D) | `arm.forward` / `arm.strafe` / `arm.up` |
| Left / Right, Up / Down, M / . | `IA_Ramms_ArmRotate` (3-D) | `arm.yaw` / `arm.pitch` / `arm.roll` |
| R | `IA_Ramms_ArmResync` | `arm.resync` |
| [ , ] , G | `IA_Ramms_Gripper*` | `gripper.open` / `close` / `toggle` |
| P or pad Menu; Backspace; / (slash) | `IA_Ramms_SimPause` / `SimReset` / `SimStep` | `sim.pause` / `sim.reset` / `sim.step` |
| 1 to 7 | `IA_Ramms_SimDebug1..7` | `sim.debug.*` |
| F; pad left stick click | `IA_Ramms_EStop` | `safety.estop` |
| = held (1 s) | `IA_Ramms_EStopReset` | `safety.reset` |
| Page Down | `IA_Ramms_PowerLoss` | `safety.power_loss` (Cut power) |
| Page Up held (1 s) | `IA_Ramms_PowerRestore` | `safety.power_restore` |

"pad" marks a gamepad button; gamepad buttons use their Xbox names (PlayStation: A Cross, B Circle, X Square, Y Triangle, View
Create, Menu Options, LB L1, RB R1). The shoulder buttons are chords: Enhanced Input's
`ChordAction` trigger on the lift and twist mappings and a `ChordBlocker` on the camera's, so while
one is held the right stick moves what it names and not the camera. The sticks carry their own dead
zones in the context (radial 0.15 on the left stick and on the right one as the camera's, axial on
a right-stick axis alone, full at 0.95), because Enhanced Input ignores `DefaultInput.ini`'s legacy
`AxisConfig` dead zones. The drive stick is one 3-D action so that a 3-axis joystick or a space
mouse can map onto the same action.

**Gamepads.** Xbox-style (XInput) pads work as they are. Other HID gamepads come in through the
GameInput plugin (Win64 only), which on Windows reads only the devices `Config/DefaultInput.ini`
lists, each with its button and axis mapping; the Backbone Pro (VID 358A, PID 0402) is listed. A
new pad needs its own entry, its axis and button numbers measured first. Every device drives
player 0 (`input.DeviceMappingPolicy=3`). The game module turns on GameInput's background input
(`Source/Ramms/Ramms.cpp`); without it an unfocused editor read such a pad's sticks as pushed fully
over and the camera spun.

Since UE 5.7 a mapping context keeps its keys in `DefaultKeyMappings`; one saved since then with
keys only in the deprecated `Mappings` array has none. `make_input_assets.py` writes the former.

In the game modes built on `ARammsMujocoTestGameMode` (`BP_RammpGen1PoweredFrontGameMode` and
`ARammsRobotGameMode`: `Map_RammpGen1Curb_URL` and the curb and level maps), URLab's hotkeys are
off: `bDisableUrlabHotkeys` turns off its `UMjInputHandler` and the simulate widget's Tab toggle,
and `bHideSimulateWidget` hides the widget once the simulation runs. So R, P, O, F, Tab and 1 to 7
are the project's, and the simulation's functions come back as the `sim.*` controls.
`BP_RammpGen1MujocoGameMode` (`Map_RammpTest_URL`) and `BP_Gen3_Mujoco_GameMode`
(`Map_GraspTestURL`) are plain game modes, so there URLab's hotkeys and simulate widget stay on. The
robot pawn classes bind no input of their own ([Robot pawns and game modes](robot_pawn.md)).

## The HUD

`URammsControlHUDSubsystem` (a local-player subsystem in RammsUI) builds the HUD as soon as a
robot registers a control surface, for any player controller: a `URammsLayoutHost` with
`URammsSimLayout`, a `URammsControlSurfacePanel` for the robot and a `URammsSurfaceJoystick`. The
project uses the plugin's **Sim look** (`Look=Sim` under `[/Script/RammsUI.RammsControlHUDSettings]`
in `Config/DefaultGame.ini`; remove the line for the Classic look):

- **Floating panels** the user moves, minimises, hides or pops out into a window; a **panel tray**
  at the top centre with a button per panel, the robot's stops and the simulation's pause.
  Placement is remembered per user. `ramms.UI.ResetLayout` resets it.
- **The robot panel in tabs** (Drive, Safety, Curb, Chassis, Arm, View, Sim by default; a group no
  tab names gets a tab of its own). A slider row is the **target** (it tracks the live pose until
  first commanded, then holds the target); an amber tick marks the live reading. An Off / On
  control is a switch, a short Enum a segmented control, an Action a button. Paired Continuous
  controls are a joystick (drive, arm move and rotate, camera orbit), a lone rate control a pair of
  hold buttons (`arm.up`, `camera.zoom`), a paired Position control with a reachable region a
  [position pad](#linkages-the-seat-and-the-position-pad), a read-only control a plain value.
- **A status strip** (top left) with chips for `safety.state`, `drive.mode`, `curb.phase` and
  `sim.running`, and **prompts** (bottom centre) for a Text control above Info severity, such as a
  crossing paused for the rider.
- Panels from components (`IRammsHUDPanelProvider`), such as the curb controllers' "Curb view"
  graphs.

The panel drives the surface with `Source = Touch`, so it arbitrates like any other input. Project
Settings > Plugins > Ramms Control HUD (`URammsControlHUDSettings`) turns the HUD off, swaps the
layout, picks the theme, lists the tabs and tray controls, and controls two things that make it
reachable in PIE: it removes the engine's `DefaultTouchInterface` virtual joystick and puts the
player in Game-and-UI input mode with the cursor shown. The RammsUI README has the details:
[The Sim look](https://github.com/rammp-org/ramms-ui#the-sim-look--erammshudlook) and
[Floating panels](https://github.com/rammp-org/ramms-ui#floating-panels--urammssimlayout-with-bfloatingpanels).

The HUD's theme (colours, type sizes, spacing, control sizes) is the asset
`/Game/UI/Themes/UI_RammsSimTheme`, named as `Style` in the same settings. Edit it with **Tools >
RAMMS Theme Editor**. The editor shows the robot panel drawn in the theme and every value with the
C++ that reads it, and it points a value out in magenta, in its preview and on the HUD in PIE. An
edit shows on the HUD in PIE as you make it.
[Scripts/ui_theme/README.md](../Scripts/ui_theme/README.md) says how the asset was made, and
[The theme editor](https://github.com/rammp-org/ramms-ui#the-theme-editor--rammsuieditor) in the
RammsUI README says how the editor works.

From Python (`Scripts/pie_tests/base_component/hud_check.py` does this):

```python
hud = unreal.RammsControlHUDSubsystem.get(pawn)
panel, joy = hud.get_surface_panel(), hud.get_joystick()
joy.simulate_input(unreal.Vector2D(0.0, -1.0))          # thumb up = forward
panel.find_row("lift.motor_swing_arm_l").simulate_value(10.0)
panel.find_row("camera.next").simulate_action()
```

## Drive modes

A robot may carry several ways of driving the same chassis, each a component implementing
`IRammsDriveMode`; exactly one is live. `URammsDriveModeSelector` ("DriveModeSelector") finds them
without naming their classes, publishes `drive.mode` (an Enum) and rebuilds the surface around the
active one, so the inactive modes' drive controls disappear rather than sit there inert.

| Mode id | Component | What the stick does |
|---|---|---|
| `differential` | `URammsDifferentialDriveController` | Y forward, X turns |
| `holonomic` | `URammsHolonomicDriveController` | Y forward, X strafes (`drive.strafe`), the twist turns |
| `curb` | `URammsRammpGen1CurbController` (RAMMP Gen1) or `URammsCurbNegotiationController` (RAMMP Gen2) | drives the crossing: see [Curb assist](#curb-assist) |
| `low_level` | `URammsLowLevelDriveMode` | nothing: every motor is offered raw (`motor.<id>`) for bring-up and diagnosis |

The holonomic drive solves a body twist (forward, strafe, yaw) into omni-wheel rates; its
kinematics and how it was built are in
[Holonomic drive and position pad](holonomic_drive_and_position_pad.md).

**Switching.** The mode button (Tab, pad View) steps through the selector's `CycleModeIds` in
order; empty means every mode. A mode left out of the list is never cycled into, and while it is
active the button refuses: that is how a mode button stays clear of a curb crossing and of the
low-level mode. With an empty list the button also steps out of the curb mode, which aborts a
crossing. Setting `drive.mode` to a choice (the HUD's segmented control, a script) selects that mode,
in the cycle or not.
Selecting another mode aborts a curb crossing wherever its wheels are.

A switch is physical as well as logical. Each drive mode names a **stance** (where the legs and
the seat stand for it), and the selector moves the linkages there on an S-curve, at least
`StanceRampSeconds` (1 s) per stage. Between two drive modes' stances it goes in two stages,
wheels down before wheels up. A switch may happen on the move: the selector measures how the
chassis moves, the outgoing mode first brings to zero what the incoming one cannot carry (a
differential drive cannot move sideways), and the switch is refused if that takes longer than
`HandOverTimeoutSeconds` (3 s). At the hand-over the incoming mode takes the measured speed and the
drive commands held on the surface, so the robot keeps moving. At rest the incoming mode takes over
at once but drives nothing until its wheels are down. `GetSwitchStatus()` says what a switch is
waiting for.

On the public pawns: the Chaos chair has one drive and no selector. The Gen1 MuJoCo pawn has
`differential` (the initial mode) and `curb`, with no `CycleModeIds`, so the mode button steps into
the curb mode, which starts the crossing ahead, or says why it cannot and hands straight back.

## Linkages, the seat and the position pad

A 5-bar linkage (`URamms5BarLinkageController`) puts its endpoint anywhere in a plane, so it
offers both coordinates: `linkage.<name>.height` and `linkage.<name>.translation` (cm), paired,
with the outline of the region the mechanism can reach. `<name>` is the controller component's
name. It also offers a rate stick (`linkage.<name>.jog_up` / `jog_forward`) and, where its rest
pose is reachable, `linkage.<name>.reset`. A seat on a 5-bar (`URammsSeatMechanismController`,
on the RAMMP Gen2 pawns) offers the same shape: `seat.height` / `seat.fore_aft` (the platform's
pivot, cm), `seat.jog_up` / `seat.jog_fore_aft`, `seat.reset`, `seat.tilt` (deg) and
`seat.status`. A drive mode may keep the seat back (the pad's outline is cut at the limit, and
`seat.status` says why a move was kept back).

The HUD draws a paired Position control that carries a region as a **position pad**
(`URammsSurfacePositionPad`): the reachable region as a polygon, a dot for the live reading and,
while it differs, a ring for the target held. Point inside it to move the mechanism there. Without
a published region it falls back to the rectangle of the two ranges. The design is in
[Holonomic drive and position pad](holonomic_drive_and_position_pad.md).

The RAMMP Gen1 lifts (`URammpGen1ControllerComponent`) are plain Position controls,
`lift.<constraint>` in degrees or cm, in the groups Lift and Casters, rate-limited by the controller.

## Curb assist

Both curb controllers are drive modes (`curb`) with the same operator controls:

- **`curb.assist`** (Enter, pad A; "Curb assist" on the HUD), Off / On. On, driving forward at a curb
  the controller can cross (square enough, within its height range) starts the crossing once the
  edge is within the trigger distance (80 cm by default, sooner at speed), on the move. It does not
  steer.
- **At a curb it does not cross** (too high, too far off square, nothing to land on) curb assist stops
  the robot, its front tyres 15 cm short of it or somewhat more, and keeps it from going forward. The
  status says what it stopped for and why. From there:
  - turn to face the curb, or back away. Brought on again from a little further back, the robot goes up
    to it slowly.
  - **to drive on all the same**, let go of the stick, then hold it forward (within 30° of straight
    ahead) for a second, or press "Drive on over the curb" (`curb.override`). The robot goes on at about
    40 cm/s at the most, until all of it is past the curb, it has turned away or is driven back, or the
    stick has been let go for 3 s. Until then nothing holds it, from turning over an edge beside it
    either; and nothing has looked at whether it stays upright: over a drop deeper than 10 cm, the status
    says that it may tip over.
  - what does not count as asking for that: the push that brought it there, however long it is held; a
    stick that drops out for less than 0.3 s; a push straight from a stick pulled back, which has not
    been let go; and the first push after the robot has been turned or moved, which asks for the curb to
    be crossed from there.

  A step under 3 cm is driven over, and what rises more than 40 cm (a wall, a table, a door) is left to
  the rider. A drop is stopped for however deep it is. What stands in the way of a curb that it does
  cross is stopped for too.
- **Backing, it stops short of every step behind it**, up or down and of 3 cm or more, as no curb is
  crossed going back. It is the same the other way round: the rear tyres 15 cm short of it or somewhat
  more; turn or drive forward from it; or let go of the stick and hold it back for a second (or press
  `curb.override`), and the robot backs on over it at about 40 cm/s at the most, until it is over or is
  driven forward. (Backed against a step up it may only push: nothing lifts its wheels onto it.) It looks
  straight back: backed in an arc towards an edge at a slant, it may stop only
  just short of it. `bStopBehind` off, it does not look behind.
- **No wheel is turned over an edge.** With curb assist on, turning on the spot, or sliding sideways on
  a holonomic base, is held where it would take a wheel off a drop; within 1.5 m of where the robot was
  stopped, into what it was stopped for too. The status says so: move clear of it first, or turn the
  other way. Driving ahead goes on meanwhile. (Between two drops a few centimetres from its wheels the
  robot may not be let steer at all: switch curb assist off there.)
- **What it does not do.** A hard turn at speed beside an edge a few centimetres off can take a wheel
  over it. A hitch of a quarter of a second or more as the robot comes to an edge can too. And a drive that
  nothing brakes once its stick is let go (torque control, with neither automatic braking nor a hold) is
  not stopped.
- `Assist` on the controller has these numbers, and `bStopAtRefused` off leaves every curb it does not
  cross to the rider, and every edge. Where the stick is held to one side, no crossing begins: straight
  ahead, it does.
- **`curb.negotiate`** ("Cross the curb ahead" on RAMMP Gen1, "Cross curb ahead" on Gen2) starts a
  crossing at a curb ahead without the assist. Selecting the curb mode by hand does the same.
- **The stick drives the crossing**: it goes on only while forward is held and pauses when the
  stick is let go. Held back before any wheel has lifted for the curb, it cancels; on RAMMP Gen2,
  once its legs have moved for the curb, the robot stands until the stick is let go. After a
  crossing the assist started that did not finish, the assist waits for the stick to be let go
  before it starts another.
- **As a crossing ends (RAMMP Gen2)**, every wheel down on the far side or up and clear on its way
  there, the stick held forward and to one side turns the robot, by up to `Tuning.SteerOutDegPerSec`
  (30 deg/s; 0: not before it is done).
- **Part way over (RAMMP Gen2)**, the robot at rest and the stick held back for 0.8 s, it backs out of
  the crossing the way it came, at 10 cm/s at the most and for as long as the stick is held back; let
  go it pauses, and held forward it goes on over the curb again. From a few places there is no safe
  way back: the status says so, and forward goes on. **Nothing looks at what is behind the robot until
  the drive mode has it again.**
  `Stick.bBackOut` off, it stays paused instead.
- **`curb.abort`** (End or pad B, held 0.5 s) stops the crossing. On RAMMP Gen1 the robot is handed
  back to the differential mode once both drive wheels are on the ground; stopped with them up, the
  controller holds the wheels and leaves the lifts to the operator until they are down.
- **`curb.status`** says what the crossing is doing, or how the last one ended, and why; a paused
  or faulted crossing shows as a prompt. `curb.phase` is the step it is on (a status chip).
- **The curb view** (`curb.view.*`: terrain, robot, graphs and labels on both; plan and sensing on
  RAMMP Gen2 only) draws what the controller sees and its strip charts, in the HUD's "Curb view"
  panel or over the viewport.

On RAMMP Gen1, `curb.style` picks how the next crossing moves: **Rolling** (the default, as the real
robot's own sequence crosses; it needs the powered front omni wheels) or **Stop and step**. A Gen1
crossing stows the arm (`arm.stow`) and holds the `arm.*` controls at rest until it ends. A
finished crossing hands back to the differential mode in the stance it started from. On RAMMP Gen2,
four sliders (`curb.pref.speed`, `curb.pref.smoothness`, `curb.pref.tilt`, `curb.pref.seat`) shape
the next crossing planned. Running and measuring crossings from scripts: `Scripts/curb_runner/`
and ramms-tools' `ramms-curb` ([Scripting and remote control](remote_and_scripting.md#ramms-tools-remote-control-api)).
Trying the planners themselves on thousands of crossings, without Unreal: [`Scripts/curb_bench/`](../Scripts/curb_bench/README.md). Running a robot's controllers on its MuJoCo model from Python, without Unreal: [`mujoco/robot_host/`](../mujoco/robot_host/README.md).

## Level assist

`URammsLevelAssistComponent` ("LevelAssist") keeps the rider level while the robot stands or drives
on sloping ground, by moving the legs or lifts under the drive mode's own commands. On the Gen1
MuJoCo pawn it levels with the lifts in the differential mode and starts off.

- **`level.assist`** ("Level assist" on the HUD's Drive tab), Off / On. No key is bound.
- **`level.pref.pitch`**, **`level.pref.roll`** (deg): the tilt the rider prefers to be held at.
- **`level.status`** in words, and the readings `level.state`, `level.tilt` (the base's tilt, deg),
  `level.reach` (the share left of whatever stops the correction first), `level.speed_scale` (the
  share of the rider's speed levelling asks the drive to keep) and, on a robot whose seat tilts,
  `level.seat_trim` and `level.rider_tilt`.

It does not begin while the selector is still changing the stance, and stands by while a curb
crossing has the legs: the crossing hands back, and levelling goes on from there.

## The stops

Three things stop a robot. The **normal stop** is the drive's programmed deceleration when the
stick is let go (`BrakeDeceleration` on the differential drive, `StopDeceleration` on the holonomic
one), held to safety bounds. The **emergency stop** ignores every drive command and closes the
wheels' brakes, holding every other actuator where it is. The **simulated power loss** switches
every actuator off and closes each one's power-off brake. Each latch is undone on its own.

| Control | HUD | Key | Gamepad |
|---|---|---|---|
| `safety.estop` | E-stop | F | left stick click |
| `safety.reset` | Reset E-stop | = held 1 s | none |
| `safety.power_loss` | Cut power | Page Down | none |
| `safety.power_restore` | Restore power | Page Up held 1 s | none |
| `safety.state` | status strip chip | | |
| `safety.status` | Safety tab | | |

Setting a stop is a press; undoing one is a key held for a second, so neither happens from a key
brushed in passing. No gamepad button is free to hold for a reset: reset a pad's stop at the
keyboard or on the HUD. The HUD's tray shows, in two places, the one action of each pair the stop
state allows; its Safety tab has all four.

A stop set by a person at the robot's own controls (a key, the pad, a HUD button) is undone only
there. What counts is the entry, not the source a caller names: Blueprints, Remote Control, Python,
ramms-tools and `ControlInput`'s `InjectAction` are asked as a script and may set a stop but not
undo a person's. The console's `Ramms.Stop.EStop`, `Ramms.Stop.Reset`, `Ramms.Stop.PowerLoss` and
`Ramms.Stop.PowerRestore` act on every robot in the world; the two undos are a developer's override.
While a latch is set the surface refuses every control that moves the robot. The model, the
brakes and the status line in full:
[the RammsCore README](https://github.com/rammp-org/ramms-core#the-normal-stop-the-emergency-stop-and-a-simulated-power-loss).

## Cameras

Each robot pawn carries its cameras and a `URammsRobotCameraComponent` ("CameraControl", or
"RobotCamera" on the Chaos chair) that switches between them and orbits or zooms the active one. On
the Gen1 MuJoCo pawn the cycle is `FollowCamera` (behind, on a spring arm on the `chassis` body,
yaw-only inheritance so the view stays level), `TopCamera` (straight down, north-up) and
`SeatEyeCamera` (first person, at the occupant's eyes). The Chaos chair has its seat camera and
chase camera ([Robot pawns and game modes](robot_pawn.md)).

| Input | What it does |
|---|---|
| **N**, pad Y | the next camera; `CameraNames` lists the cycle in order and `[0]` is the start camera (without it: authored cameras first, runtime-added last) |
| right-drag or left-drag (`bAlsoOrbitWithLeftDrag`, on by default), pad right stick | orbit the active camera's spring arm (`OrbitSensitivity` deg/px; the stick at `ControlOrbitRateDegPerSec`, 90 deg/s), pitch within [`MinPitch`, `MaxPitch`] = [-85, 15] deg. A first-person camera (on an arm of no length) looks around instead, within [`FirstPersonMinPitch`, `FirstPersonMaxPitch`] = [-70, 50] deg, and does not zoom |
| mouse wheel | zoom: one wheel click is one step of `ZoomStepFraction` (8 %) of the arm length (or a fixed `ZoomStep` with `bZoomProportional` off) times `ZoomSensitivity`, eased at `ZoomInterpSpeed` (10/s) within [`MinArmLength`, `MaxArmLength`] = [60, 1500] cm. A burst of wheel events (macOS smooth scrolling) counts as one step: a new step starts after the wheel was idle for `ZoomIdleGap` (0.08 s) or `ZoomRepeatDelay` (0.3 s) after the last one |
| **Home**, pad right stick click | reset the active arm to its authored rotation and length |

The same is callable on the component: `NextCamera()`, `ActivateCamera(Name)`,
`Orbit(DeltaYawDeg, DeltaPitchDeg)`, `Zoom(DeltaCm)`, `ResetOrbit()`, `GetActiveCamera()`.

In a PIE viewport the press that starts a drag is taken by the viewport and never reaches
`PlayerInput`, while the drag's movement does, so the component also reads Slate's pressed-button
set (only while the cursor is over the game viewport) and Slate's cursor position as the movement
fallback; the raw `MouseX` / `MouseY` axes are used whenever they moved.

## Other ways in

- **Remote Control and ramms-tools.** Only allow-listed functions (`Config/DefaultRemoteControl.ini`)
  can be called on a running PIE or `-game` instance (outside the editor the web server starts only
  with `-RCWebControlEnable` on the command line): for driving, the surface's `SetControl`,
  `TriggerControl`, `ReleaseControl` and its readers. ramms-tools (`ramms-control`, `ramms-curb`,
  ...) is the supported client; it re-sends held commands for the deadman. See
  [ramms-tools (Remote Control API)](remote_and_scripting.md#ramms-tools-remote-control-api). Object
  paths differ between PIE (`UEDPIE_0_` prefix) and `-game`.
- **Python in the editor** through `Scripts/editor_remote_exec.py`
  ([Python integration](remote_and_scripting.md#python-integration)). Each command runs on the game
  thread: keep scripts short and sequence them from outside.
- **RammsAccess** (`URammsAccessInputComponent`, UDP port 30040): BCI, head mice, eye gaze and
  switches as a versioned intent stream, driving `drive.forward` and `drive.turn`, the `arm.*` rate controls,
  `gripper.*` and `arm.resync` with `Source = Autonomy`; its watchdog and e-stop release everything.
  `Scripts/pie_tests/base_component/access_send.py` streams test packets.
- **Pixel Streaming.** Keyboard events from the player page reach Enhanced Input like local ones,
  after a click on the video focuses the game viewport ([Pixel Streaming](PIXEL_STREAMING.md)).
- **Robot software over RTPS** reads the base's odometry, TF and IMU on the real robot's topics; the
  simulator publishes them and takes no drive commands over RTPS yet
  ([Robot software over RTPS](remote_and_scripting.md#robot-software-over-rtps)).
- **Touch panels and tests**: `ControlInput.InjectActionByName("IA_Ramms_DriveStick", (0, 1, 0), hold_s)`
  feeds an action as if a key were held.

## Control ids

What each contributor puts on the surface. Kinds: Continuous (a rate, held while the input is
held), Position and Velocity (targets), Enum, Action, Text, and read-only readings.

| Control ids | Contributor | Kind and units | Notes |
|---|---|---|---|
| `drive.forward`, `drive.turn` | the active drive mode | Continuous, -1 to 1 | paired (the stick) |
| `drive.strafe` | `URammsHolonomicDriveController`; both curb controllers while a crossing has the robot | Continuous, -1 to 1 | strafes a holonomic base; a crossing reads it only as a sideways push, which pauses it |
| `drive.mode` | `URammsDriveModeSelector` | Enum: `differential`, `holonomic`, `curb`, `low_level` (those on the robot) | the mode button steps through `CycleModeIds` |
| `lift.<constraint>` | `URammpGen1ControllerComponent` | Position, deg or cm | groups Lift and Casters; range from the registry, else the constraint's limits |
| `linkage.<name>.height`, `.translation` | `URamms5BarLinkageController` | Position, cm | paired, with the reachable region (a position pad) |
| `linkage.<name>.jog_up`, `.jog_forward` | same | Continuous, -1 to 1 | a rate stick |
| `linkage.<name>.reset` | same | Action | back to the rest pose |
| `seat.height`, `seat.fore_aft` | `URammsSeatMechanismController` | Position, cm | the seat's pivot; paired, with its region |
| `seat.jog_up`, `seat.jog_fore_aft` | same | Continuous | a rate stick |
| `seat.tilt` | same | Position, deg | the platform's pitch against the chassis, nose up positive |
| `seat.reset`; `seat.status` | same | Action; Text | |
| `curb.assist` | both curb controllers | Off / On | |
| `curb.negotiate`, `curb.abort` | same | Action | |
| `curb.override` | same | Action | drive on over the curb that curb assist has stopped the robot short of, ahead or behind; refused unless it has |
| `curb.phase`; `curb.status` | same | read; Text | |
| `curb.view.terrain`, `.robot`, `.graphs`, `.labels`; `.plan`, `.sensing` | same; `URammsCurbNegotiationController` only | Off / On (`.sensing`: Off, Live, Live + trail) | the debug view; allowed while stopped |
| `curb.style` | `URammsRammpGen1CurbController` | Enum: Stop and step, Rolling | the next crossing's |
| `curb.pref.speed`, `.smoothness`, `.tilt`, `.seat` | `URammsCurbNegotiationController` | Position, 0 to 1 | shape the next crossing planned |
| `level.assist` | `URammsLevelAssistComponent` | Off / On | |
| `level.pref.pitch`, `level.pref.roll` | same | Position, deg | the rider's preferred tilt |
| `level.status`; `level.state`, `level.tilt`, `level.reach`, `level.speed_scale` | same | Text; read | |
| `level.seat_trim`, `level.rider_tilt` | same | read, deg | only on a robot whose seat tilts |
| `arm.forward`, `arm.strafe`, `arm.up`, `arm.yaw`, `arm.pitch`, `arm.roll` | `URammsEndEffectorTeleopComponent` (Chaos arm), `URammsMjArmTeleopComponent` (MuJoCo arm) | Continuous, -1 to 1 | integrated per tick at the teleop speeds; the same ids on both |
| `arm.resync` | same | Action | snap the IK target to the live end effector |
| `arm.stow`; `arm.stowed` | `URammsMjArmTeleopComponent` | Action; read | to the controller's home pose, and whether it is there |
| `gripper.open`, `gripper.close`, `gripper.toggle`; `gripper.closed` | the arm teleop, when a gripper is present | Action; read, 0 / 1 | change `gripper.closed` through the actions |
| `camera.next`, `camera.reset` | `URammsRobotCameraComponent` | Action | |
| `camera.orbit_yaw`, `camera.orbit_pitch`, `camera.zoom` | same | Continuous | integrated per tick |
| `sim.reset`, `sim.pause`, `sim.step`; `sim.running` | `URammsMjSimControlComponent` (MuJoCo scenes) | Action; read, 0 / 1 | what URLab's R / P hotkeys do (`AMjManager` reset, pause), and a single step, which URLab has no hotkey for |
| `sim.debug.contacts`, `.visuals`, `.collisions`, `.joints`, `.quick_convert_collisions`, `.shader_mode`, `.tendons` | same | Action | URLab's 1 to 7 debug toggles |
| `sim.frame_lock`; `sim.frame_lock.state` | same | Enum: Off, Matched, 1/16 s; Text | URLab's frame-locked stepping (`urlab.LockedFrameSeconds`) |
| `sim.robot`, `sim.robot.load`; `sim.robot.active` | `URammsRobotSelectComponent` (added by `ARammsRobotGameMode`, and on the picker) | Enum, Action; Text | stage a robot, then load the level with it |
| `showcase.station`, `showcase.go`, `showcase.prev`, `showcase.next`; `showcase.caption`; `showcase.camera`; `showcase.progress` | `URammsShowcaseComponent` (added by `ARammsShowcaseGameMode`, on the curb showcase map) | Enum, Action; Text; Enum; read, cm | the stations and their views: [Curb showcase](curb_showcase.md); allowed while stopped |
| `safety.estop`, `safety.reset`, `safety.power_loss`, `safety.power_restore` | the surface (the robot base's stops) | Action | [The stops](#the-stops) |
| `safety.state`; `safety.status` | same | read (0 running, 1 e-stop, 2 power lost, 3 both); Text | |
| `motor.<id>` | the surface, for registry motors no contributor claims | from `FRammsMotorSpec` | Position in rad (or cm), Velocity in rad/s, Torque in the backend's units; an unset `ControlRange` stays unbounded |

`GetControlSurfaceJson()` (and ramms-tools' `ramms-control`, which lists them) says what a running
robot actually offers, with each control's range and group.

## Tests

- C++ automation (`UnrealEditor-Cmd` with `-ExecCmds="Automation RunTests ..."`, see
  [Running the automation tests](getting_started.md#running-the-automation-tests)):
  `Ramms.Control.Deadman.*`, `Ramms.Stop.*`, `Ramms.Drive.*`, `Ramms.Curb.*`.
- PIE runners over Python remote execution: `Scripts/pie_tests/base_component/run_chaos.sh` (the
  Chaos chair on `Map_Demo`: drive, turn direction, the lift motors, the surface's arbitration,
  the arm, Enhanced Input, the HUD and RammsAccess) and `Scripts/pie_tests/drive/test_drive_modes.py`
  (what each drive mode offers, and that switching back gives it back).
- Tests that need the keys themselves (dead zones, held buttons, the reported device) press them
  with `URammsInputTestLibrary.SetKeyDown` and move stick axes with `SetAxisKey` (`Gamepad_LeftX`,
  ...; an axis stays where it was put).
