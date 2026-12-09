# UI panels and input: design record

**Status (2026-12-09): built.** The plan was agreed on 2026-09-15 and landed from 2026-09-15 to
2026-09-22 (rammp-org/ramms-ui#34, rammp-org/ramms-core#23, rammp-org/ramms-sim#43, rammp-org/ramms-core#25,
rammp-org/ramms-ui#37), with follow-ups through 2026-11-30; the full list is in
[What landed](#what-landed). A few cleanups are left
([Left open](#left-open)). The living reference is [Controls and input](controls.md), with the
[RammsControl README](https://github.com/rammp-org/ramms-control#readme) for the model itself and
[Robot base component: design](base_component_controls.md) for the base the controllers drive. This
page records what was designed and why.

## Goals

1. **Reusable UI panels** built on the `ramms-ui` plugin (`rammp-org/ramms-ui`),
   which is where anything shared with the real-robot HMI should live.
2. **No hard-coded bindings in components.** Controllers stop carrying key
   maps and fixed component/motor names; a robot *describes* what it can do
   (from `RammsRobotBaseComponent`'s motor registry plus the controllers present
   on the actor) and panels, keyboards, gamepads and remote clients drive that
   description.
3. **Auto-wiring** of the differential drive, RAMMP Gen1 lift/linkage controller,
   5-bar linkage, arm/gripper and camera from the registry, with no per-robot glue.
4. **Enhanced Input** (input mapping contexts / input actions) as the single
   keyboard / gamepad path, replacing the polled `IsInputKeyDown` components.

## Starting point (survey, 2026-09-15)

- **UI.** The only UI was the Epic vehicle template's HUD (speed and gear), spawned by the player
  controller and copied into a second, time-trial controller. RammsCore, RammsAccess,
  RammsMujocoSupport and RammsStreaming had no UMG or Slate; the only rich UI was URLab's MuJoCo
  dashboard (`UMjSimulateWidget`).
- **ramms-ui** existed (built for the real-robot HMI, whose commands leave Unreal) but was not a
  submodule, although the remote scripts and RammsStreaming's README already assumed it. Its
  `IRammsRobotController` actor interface has a **fixed vocabulary** (`SendMovementInput`,
  `RequestRammpGen1Mode`, `RequestArmAction`, `RequestSeatAdjust`, `SendCommand[WithPayload]`).
- **Input.** Everything robot-related polled keys: the keyboard teleop, the robot camera, and two
  near-duplicate arm teleops, plus URLab's `UMjInputHandler`. Tab, R and O collided between them.
  Polling had been chosen because Pixel Streaming key events reach `PlayerInput` directly; Enhanced
  Input reads the same `PlayerInput`, so that was not a real constraint (confirmed by the
  [spike](#spike-enhanced-input-over-pixel-streaming)).
- **Controller wiring.** Every controller found its dependencies by an optional `FName` override,
  else the first `GetComponents<T>()` match, and carried one robot's bone, constraint and motor
  names as constructor defaults.
- **Discovery gap.** `URammsRobotBaseComponent` could not list its motors: every accessor took an
  `FName` and the registry was private. A panel or remote client could not ask "what motors does
  this robot have". This was the biggest blocker.
- **Remote.** Remote Control reached components only by generic path lookups; RMSS carried sensor
  frames only; the one non-HTTP command path was RammsAccess's UDP intent stream (port 30040).

## Design

### 1. A robot describes its controls (shared model)

Replace the fixed-vocabulary interface with a **described control surface**
that a panel can render and any input source can drive:

```
FRammsControlAxis    { Id (FName, e.g. "drive.forward"), Group, DisplayName,
                       Kind {Continuous | Position | Velocity | Action},
                       Range (min,max), Units (rad / cm / normalized), Default,
                       Flags (bSpringToZero, bReadback) }
FRammsControlSurface { RobotName, TArray<FRammsControlAxis>, TArray<FName> Groups }

IRammsControlSurfaceProvider   GetControlSurface(), OnControlSurfaceChanged
IRammsControlSink              SetAxis(Id, Value, Source), TriggerAction(Id, Source),
                               Release(Id, Source), GetAxisValue(Id)
```

`Source` (Keyboard / Gamepad / Touch / Remote / Autonomy) carries the priority and arbitration that
the differential drive's `SetDriveInput` vs `SetExternalDriveInput` did, generalised to every axis:
an external source holds its axis for a timeout.

As built (`RammsControlTypes.h`, `RammsControlSink.h` in RammsControl): `FRammsControlAxis` also
carries `bReadOnly`, `Order`, `PairedAxis` (two axes rendered as one joystick or pad; the lower
`Order` is the vertical one), `RegionOutline` (see
[Holonomic drive and position pad](holonomic_drive_and_position_pad.md)) and `EnumLabels`. The
kinds gained `Enum` (2026-09-21, for `drive.mode`) and `Text` (2026-11-14, words the robot reports,
with a severity). `ERammsControlSource` gained `Script`. The provider reports changes by a version
number (`GetControlSurfaceVersion`) rather than an event, and a panel rebuilds when it moves. The
sink's calls are `SetAxis`,
`TriggerAction`, `ReleaseAxis`, `GetAxisValue`, `GetAxisOwner`, `GetAxisTarget` and `GetAxisText`,
plus the C++-only `TriggerActionAtControls` / `TriggerAtControls` for an action pressed at the
robot's own controls (rammp-org/ramms-control#5). The shared ids are in `RammsControlIds.h`.

The old `IRammsRobotController` calls map onto **named actions and axes**
(`RequestRammpGen1Mode(CurbAscent)` becomes an action, `SendMovementInput(v)` becomes
`drive.forward` / `drive.turn`, `RequestSeatAdjust(axis, d)` becomes `seat.<axis>`). The real-robot
HMI would implement the provider and sink over its own transport; the sim implements them over
`RobotBase` and the controllers. `IRammsRobotController` **stays** (decision 2): the HMI was not
migrated in this series. No adapter from it onto the sink was built; it remains a separate path in
`URammsUISubsystem`, and no sim robot implements it.

**Module placement.** The model needs a dependency-light home that both RammsUI and RammsCore can
depend on. Not RammsCore: a UE plugin builds all of its modules when enabled, so the HMI project
would have to compile the whole RammsCore plugin (Eigen, sensor shaders against renderer internals)
for a few headers. The decision of 2026-09-15 was a second module, `RammsControl`, inside the
ramms-ui plugin, and it was built that way (rammp-org/ramms-ui#34). It became **its own plugin**,
`rammp-org/ramms-control`, on 2026-09-22 (rammp-org/ramms-ui#37, rammp-org/ramms-sim#55): Unreal
declares dependencies per plugin, not per module, so RammsCore had taken the whole UI plugin, its
Slate surface and its RammsStreaming dependency to reach a few structs and interfaces. RammsControl
depends on `Core`, `CoreUObject`, `Engine` and `EnhancedInput` only. ramms-ui is a required
submodule of ramms-sim.

### 2. The sim side: contributions and the adapter (RammsCore, RammsMujocoSupport)

- **`RobotBase` enumeration API** (RammsCore): `GetMotorIds()`, `GetMotorSpecs()`, `GetMotorSpec`
  as a UFUNCTION, `GetMotorCount()` and the `OnMotorRegistryLoaded` delegate, reachable from
  Blueprint and Remote Control.
- **`IRammsControlContributor`** (C++ interface on components). As built:
  `DescribeControls`, `ApplyControl`, `TriggerControl`, `ReleaseControl`, `ReadControl`,
  `ReadTarget`, `ReadControlText`, `GetClaimedMotorIds`, `GetControlOrder`, and suspension
  (`SetContributionSuspended`) so a drive mode can stand a contributor down. Implemented by:
  - `URammsDifferentialDriveController`: `drive.forward`, `drive.turn` (continuous, normalised; a
    paired joystick); claims its two motors.
  - `URammpGen1ControllerComponent`: one Position axis per configured motor (`lift.<constraint>`,
    range from the registry `ControlRange`, else the constraint limits), grouped Lift / Casters.
  - `URamms5BarLinkageController`: `linkage.<name>.height` and `.translation` (cm, a position
    pair), the `.jog_up` / `.jog_forward` rate pair and `.reset`; claims its hips.
  - The arm and gripper: `URammsEndEffectorTeleopComponent` (Chaos Kinova) and
    `URammsMjArmTeleopComponent` (MuJoCo) with the same `arm.*` twist axes, `arm.resync` and
    `gripper.*` actions, so the two teleops' duplicated key maps are no longer needed.
  - `URammsRobotCameraComponent`: `camera.next`, `camera.reset`, `camera.orbit_yaw/pitch`,
    `camera.zoom`.
  - `URammsMjSimControlComponent` (RammsMujocoSupport): `sim.reset`, `sim.pause`, `sim.step`,
    `sim.running` and the URLab debug toggles `sim.debug.*` (decision 4).

  Later contributors use the same interface: `URammsHolonomicDriveController`,
  `URammsDriveModeSelector` (`drive.mode`), the curb controllers, the seat mechanism, the level
  assist and the robot's stops.
- **`URammsRobotControlSurfaceComponent`** (RammsCore, one per robot actor): on BeginPlay it
  gathers every contributor (since rammp-org/ramms-core#26 also from actors the robot carries),
  merges their descriptions, then appends a **Motors** group with a raw `motor.<id>` axis per
  registry motor no contributor claims (type and range from `FRammsMotorSpec`), so a freshly
  imported robot with only a `RobotBase` is already controllable. It implements the provider and
  sink, routes each command to its contributor (or `RobotBase::SetMotorCommand` for a raw motor),
  arbitrates sources, and registers with `URammsControlSurfaceRegistry`, a world subsystem in
  RammsControl (the plan said `URammsUISubsystem`; the registry moved with the model so RammsCore
  needs no UI). On a robot with `URammsLowLevelDriveMode` the raw motor axes appear only while that
  mode is live.
- Controllers keep their **tuning** properties (torque curves, PID, rates, drive stiffness) and their
  optional name overrides. Moving the per-robot *defaults* (bone, constraint and motor names) out of
  the constructors into the motor table and the Blueprint is [left open](#left-open).

### 3. Panels (ramms-ui)

- **`URammsControlSurfacePanel`**: a generic renderer. One section per group; a slider row
  (`URammsControlRow`, the target with a separate live readback) per Position / Velocity axis; a
  `URammsSurfaceJoystick` per paired Continuous pair; a `URammsSurfacePositionPad` per paired
  Position pair; a button per Action; a plain value for read-only state; wrapped text for Text
  controls. It is built entirely from the description and rebuilt when the surface's version
  changes.
- **Decorations.** The plan made the existing themed panels (`URammsRammpGen1Controller` modes,
  `URammsArmController` home / retract, `URammsStatusPanel` speed / battery) optional decorations
  over named controls. They were not placed on the sim layout. The **Sim look**
  (rammp-org/ramms-ui#71, 2026-11-21) does that job instead: the robot panel in tabs, a status
  strip of chips read from Enum and read-only controls (`StatusControls`), a tray of action buttons
  (`TrayControls`, including the robot's stops, rammp-org/ramms-ui#72) and prompts from Text
  controls. The project uses it (`Look=Sim` in `Config/DefaultGame.ini`).
- **Layout and spawn path.** `URammsSimLayout` (built in code; slots SurfacePanel, Joystick, Status,
  CameraCapturePanel) is spawned once per local player by `URammsControlHUDSubsystem` as soon as a
  robot registers a surface, for any player controller, so no player-controller code is involved.
  Panels float, resize and pop out (rammp-org/ramms-ui#42). `URammsControlHUDSettings` (Project
  Settings > Plugins) turns the HUD off, swaps the layout and theme.
- **Touch** is the joystick and pad widgets driving the sink with `Source = Touch`, replacing the
  engine's virtual joystick.

### 4. Input: Enhanced Input only

- **`URammsControlInputMap`** (data asset, RammsControl): `FRammsControlInputBinding` entries
  (`Action`, `Mode`, `ControlId` / `ControlIdY` / `ControlIdZ`, `Scale`, `RatePerSecond`) plus the
  mapping context to add and its priority. Modes: `Axis`, `Action`, `IncrementRate` (a held key moves
  a Position target at a rate, reproducing the old held-key behaviour) and, since 2026-11-01,
  `Stick` (X follows the surface's pairing: turn on a differential drive, strafe on a holonomic one;
  rammp-org/ramms-control#3). Ids may be wildcards (`linkage.*.height`).
- **`URammsControlInputComponent`** (RammsCore, on the pawn): on possession it adds the mapping
  context through `UEnhancedInputLocalPlayerSubsystem`, binds each action and forwards it to the sink
  as `Keyboard` or `Gamepad` (by the device whose key is down). Completed releases spring-to-zero
  axes, which ends the latched-command class of bugs.
- **Assets** come from `Scripts/pie_tests/base_component/make_input_assets.py`: `IMC_RammsRobot`,
  the `IA_Ramms_*` actions and the per-family maps `DA_RammsInput_*`, one place to see and change
  every key. The current key table is in [Controls and input](controls.md).
- **Retiring the polling.** The robot pawns carry `ControlInput`, all but `BP_RammpGen1_Mujoco`; the
  polled `URammsKeyboardTeleopComponent` stands down on a pawn whose `ControlInput` carries a map
  (rammp-org/ramms-core#57); the camera's key polling is gone; both arm teleops' key polling is off
  by default (`bEnableKeyboardMouseTeleop` on the Chaos `URammsEndEffectorTeleopComponent`,
  `bEnableKeyPolling` on the MuJoCo `URammsMjArmTeleopComponent`), and only the stand-alone
  `BP_Kinova_Gen3_Pawn` turns it on. The camera's mouse orbit and wheel zoom stay polled by design:
  per-frame mouse deltas do not map onto rate axes. Deleting the legacy code is
  [left open](#left-open).
- **URLab hotkeys (decision 4).** The game modes built on `ARammsMujocoTestGameMode`
  (`BP_RammpGen1PoweredFrontGameMode`, `ARammsRobotGameMode`) disable `UMjInputHandler` and the
  simulate widget's Tab toggle rather than patching the fork (`bDisableUrlabHotkeys`).
  `BP_RammpGen1MujocoGameMode` and `BP_Gen3_Mujoco_GameMode` are plain game modes and leave them on.
  What those keys did comes back as the `sim.*` controls, so it
  is reachable from the panel, the input map and Remote Control.
- **Gamepads and HID devices** came later on the same path: gamepad source, held buttons and the
  drive-mode cycle (rammp-org/ramms-core#48, rammp-org/ramms-sim#112), and non-XInput pads through
  the GameInput plugin (rammp-org/ramms-sim#133).

### 5. Remote and external clients

- The control surface is the **Remote Control** payload: `GetControlSurfaceJson`, `SetControl`,
  `TriggerControl` and the rest are allow-listed for direct calls in `Config/DefaultRemoteControl.ini`.
  `Plugins/RammsCore/Scripts/unreal_remote/control_surface.py` wraps them, and ramms-tools'
  `ramms-control` is built on them (see [Scripting and remote control](remote_and_scripting.md)).
  A Remote or Autonomy command on a rate control lasts only while its source is heard from (the
  drive deadman).
- **RammsAccess** (UDP intents) is a client of the sink with `Source = Autonomy`
  (rammp-org/ramms-access#1). Its drive controller-name override and its legacy direct drive path
  are gone (rammp-org/ramms-access#2); without a control surface only the arm and gripper legacy
  paths remain.
- RMSS stays sensor-only. A command opcode would be a protocol version bump.

## What landed

| Item | Where | PR |
|---|---|---|
| Shared model (types, provider / sink, input map), generic panel, sim layout, HUD subsystem | RammsUI (model later moved to RammsControl) | rammp-org/ramms-ui#34 |
| RobotBase enumeration, contributor interface, surface component, input component | RammsCore | rammp-org/ramms-core#23 |
| Contributors report a target set directly on a controller (`ReadTarget`) | RammsCore | rammp-org/ramms-core#24 |
| MuJoCo arm / gripper and sim contributors | RammsMujocoSupport | rammp-org/ramms-mujoco-support#5 |
| RammsAccess through the sink | RammsAccess | rammp-org/ramms-access#1 |
| ramms-ui in tree, input assets, PIE checks | ramms-sim | rammp-org/ramms-sim#43 |
| Keyboard teleop names no controller class; holonomic drive; drive-mode selector | RammsCore | rammp-org/ramms-core#25 |
| RammsControl as its own plugin; the shared control ids (`RammsControlIds.h`); the Enum kind | ramms-control | rammp-org/ramms-ui#37, rammp-org/ramms-sim#55 |
| RammsAccess legacy drive path dropped | RammsAccess | rammp-org/ramms-access#2 |
| Contributors gathered from carried actors | RammsCore | rammp-org/ramms-core#26 |
| Position pad and the 5-bar's reachable region | RammsControl, RammsCore, RammsUI | rammp-org/ramms-control#1, rammp-org/ramms-core#27, rammp-org/ramms-ui#38 |
| Floating panels and the panel tray; panels offered by components | RammsUI, RammsControl | rammp-org/ramms-ui#42, rammp-org/ramms-control#2 |
| Vehicle template removed (see below) | ramms-sim | rammp-org/ramms-sim#78 |
| Stick mode, gamepad source, mode cycle | RammsControl, RammsCore, ramms-sim | rammp-org/ramms-control#3, rammp-org/ramms-core#48, rammp-org/ramms-sim#112 |
| Keyboard teleop stands down; GameInput pads | RammsCore, ramms-sim | rammp-org/ramms-core#57, rammp-org/ramms-sim#133 |
| Text controls | RammsControl | rammp-org/ramms-control#4 |
| Sim look | RammsUI, ramms-sim | rammp-org/ramms-ui#71, rammp-org/ramms-sim#146 |
| The stops on the HUD; actions pressed at the robot's own controls | RammsUI, RammsControl | rammp-org/ramms-ui#72, rammp-org/ramms-control#5 |

**The vehicle-template workarounds are moot.** The first try-outs (2026-09-15) found the chair still
wired to the Epic vehicle template: its Blueprint wrote a per-tick joystick and key presets, its C++
parent bound `IA_Throttle` / `IA_Steering` to the Chaos vehicle, and the template's player controller
added the vehicle mapping context. Those were stripped or switched off at the time
(`URammsBlueprintCleanupLibrary::RemoveLegacyInputNodes` in RammsCoreEditor,
`Scripts/pie_tests/base_component/strip_bp_input.py`). rammp-org/ramms-sim#78 (2026-10-23) then
removed the vehicle template altogether: the vehicle HUD, the time-trial controller and the template
pawn classes are gone, and the robots derive from `ARammsSkeletalRobotPawn`, which binds no input
(see [Robot pawns and game modes](robot_pawn.md)).

Two findings from the try-outs still shape the HUD:

- With `bUseMouseForTouch` on, desktop PIE fakes touch: the engine's `DefaultTouchInterface`
  virtual joystick sits above every widget, and hover, widget paths and wheel routing update only
  while a button is held. `bUseMouseForTouch` is off in `Config/DefaultInput.ini`, and
  `URammsControlHUDSubsystem` removes the touch interface and puts the player in Game-and-UI input
  mode with the cursor shown (`bReplaceEngineTouchInterface`, `bGameAndUIInputMode`). Real touch
  over Pixel Streaming is unaffected.
- The camera asks Slate for the widget path under the cursor and leaves drags and wheel events that
  land on UI alone, and the panel handles the wheel itself, so a drag on the joystick does not also
  orbit the camera.

## Left open

- **Legacy input mappings.** `Config/DefaultInput.ini` still carries the vehicle template's Action /
  Axis mappings (`Handbrake`, `SwitchCamera`, `ResetVR`, `MoveForward`, `MoveRight`, `LookUp`,
  `LookRight`). Nothing binds them, and the layer they belonged to is gone.
- **Legacy components.** `URammsKeyboardTeleopComponent` (marked legacy, "kept for one release"
  since 2026-09-15) and the arm teleops' key polling are still in the code. The keyboard teleop is
  still on `BP_RammpGen1_Ramms`, `BP_RammpGen1_Mujoco` and teleop test pawns in the private assets,
  and `Scripts/pie_tests/teleop/` tests it. `BP_Kinova_Gen3_Pawn` has no control surface, so its
  `URammsEndEffectorTeleopComponent` still polls the arm keys; it needs a surface and a
  `ControlInput` before that polling can go. Phase 4's goal of no `IsInputKeyDown` in RammsCore and
  RammsMujocoSupport (outside the camera's mouse) is met once they go.
- **Per-robot constructor defaults.** `URammsDifferentialDriveController` still defaults its motor
  ids and wheel bones to `left_motor` / `right_motor`, `URammpGen1ControllerComponent` its six
  constraint names, and `UKinovaGen3ControllerComponent` `ArmSkMesh` / `end_effector`.
- **The HMI's path.** rammp-ui still drives robots through `IRammsRobotController`. Whether the HMI
  moves to the control surface, or the interface gets the adapter the design described, is undecided.
- **RammsAccess coverage.** The intent stream drives `drive.forward`, `drive.turn`, the `arm.*` rates
  and `gripper.*` / `arm.resync` only: no `drive.strafe`, no `drive.mode`, and its `estop` event is a
  local latch rather than the robot's `safety.estop`.
- **Raw axes across carried actors.** Claims are collected actor-wide but raw axes come only from the
  surface owner's base, so a child's claim can hide a parent's raw motor with the same id
  (rammp-org/ramms-core#28; no robot is affected today).

## Decisions (2026-09-15)

1. Shared types: `RammsControl` module inside the ramms-ui plugin. *Superseded 2026-09-22: its own
   plugin, `rammp-org/ramms-control` ([module placement](#1-a-robot-describes-its-controls-shared-model)).*
2. `IRammsRobotController` stays as a shim; the HMI is not migrated now. *Still holds.*
3. Enhanced Input for Pixel Streaming: spike first, no polling fallback unless the spike fails.
   *The spike passed (below).*
4. URLab hotkeys: disable `UMjInputHandler` in RAMMS game modes; expose sim reset / pause / debug
   toggles as named actions through our interfaces. *Done.*
5. No rename of the vehicle HUD class `URammsUI`: the vehicle-template layer is legacy and will be
   removed in favour of our own systems. *Moot: removed in rammp-org/ramms-sim#78.*

## Spike: Enhanced Input over Pixel Streaming

**Result (2026-09-15): works.** PIE on `Map_Demo` with the chair (`BP_RammpGen1_Ramms`, whose
throttle was then an Enhanced Input action `IA_Throttle` bound by the vehicle template's pawn class).
From the Pixel Streaming player page in Chrome, holding **W** (a keyboard event on the video element)
drove `RammsDifferentialDriveController::DriveInput` to (0, 1) within a frame and the chair from
x = −349 to x = −18 (it stopped against a building), and releasing W returned the input to (0, 0).
So Pixel Streaming keyboard events reach `EnhancedPlayerInput` exactly as they reach the polled path:
Enhanced Input is the only keyboard and gamepad path, with no polling fallback. (Mouse buttons and
axes over the stream remain a known editor-PIE limitation, independent of the input system.)
