# Robot base component — assets and how to control them

The shared-base-component architecture (rammp-org/ramms-core#22,
ramms-mujoco-support#3) lets one set of controllers drive a robot on either
physics engine. A robot actor carries **one `RammsRobotBaseComponent`**, which
loads a **motor registry DataTable** and resolves a **physics backend** once
(Chaos skeletal bodies, or a URLab/MuJoCo articulation). Every drive / linkage
controller then addresses motors **by Id** through that component and never
touches physics itself.

```
 controller (diff-drive, 5-bar, …)        motor registry (DataTable)
        │  SetMotorCommand(Id, v)                 │ Id, Type, ChaosName,
        │  SetMotorVelocityCommand(Id, rad/s)     │ ControlRange, Direction,
        │  GetMotorVelocity(Id) …                 │ VelocityGains
        ▼                                         ▼
 ┌──────────────────────── RammsRobotBaseComponent ───────────────────────┐
 │  clamp to ControlRange · apply Direction · route to the backend        │
 └───────────────┬────────────────────────────────────┬───────────────────┘
       Chaos backend (RammsCore)              MuJoCo backend (RammsMujocoSupport)
       bone torque on a skeletal mesh         actuator ctrl on an AMjArticulation
```

Validated live on 2026-09-12 (see [Reproducing the validation](#reproducing-the-validation)): the Chaos chair drives
exactly as before; the MuJoCo lift_drive linkage base drives and its centre
5-bar legs extend/retract on command.

## Assets

**Where the lift-drive content lives.** The lift-drive robot's CAD is private,
so everything derived from it — the imported MuJoCo articulations and their
meshes (`MuJoCoImports/lift_drive_*`), the `BP_LiftDrive*` pawns, their
`DT_LiftDrive*` tables, `BP_LiftDriveTestGameMode` and `Map_BaseTest_URL` —
lives in the **`RammsPrivateAssets`** content-only plugin (repo
`rammp-org/ramms-private-assets`, mounted at `/RammsPrivateAssets/`). It is an
*optional* submodule at `Plugins/RammsPrivateAssets`: `git submodule update
--init --recursive` skips it (`update = none`), so the public project builds and
runs without it and nothing public references it; with access, run
`git submodule update --init --checkout Plugins/RammsPrivateAssets` and restart
the editor. The code (base component, 5-bar linkage, teleop, camera, test game
mode) is public in `ramms-core` / `ramms-mujoco-support`; the chair
(`BP_RammpGen1_Ramms`, `DT_RammpGen1_ChaosMotors`) stays in `/Game`.

| Asset | Backend | Components (in the Blueprint) | Tables |
|---|---|---|---|
| `/Game/Robots/BP_RammpGen1_Ramms` (the powered chair pawn) | Chaos — `RobotBase` (Backend=**Chaos**, `ChaosSkeletalMeshComponentName=VehicleMesh`) | `RammsDifferentialDriveController` (`LeftMotorId=left_motor`, `RightMotorId=right_motor`), `RammpGen1Controller` (elevators / translators / caster arms, routed through the base), `RammsAccessInput`, `KinovaGen3Controller`, … | `DT_RammpGen1_ChaosMotors` (wheels + 6 constraint Position motors) |
| `/RammsPrivateAssets/Robots/BP_LiftDriveLinkage_Ramms` (**pawn**, child of the imported `lift_drive_linkage` articulation, so a reimport doesn't clobber it; `AutoPossessPlayer=Player0`) | MuJoCo — `RobotBase` (Backend=**Mujoco**) | `DifferentialDrive` (centre wheels, radius 12.7 cm, measured track), `LeftCenterLinkage`, `RightCenterLinkage` (`Ramms5BarLinkageController`), `ControlSurface`, `ControlInput`, `SimControl`, `CameraControl`, `FollowArm`+`FollowCamera` on `base_link` | `DT_LiftDriveLinkage_Motors`, `DT_LiftDriveLinkage_5Bar` |
| `/RammsPrivateAssets/Robots/BP_LiftDriveHolonomic_Ramms` (**pawn**, child of `lift_drive_holonomic`; `AutoPossessPlayer=Player0`) | MuJoCo — `RobotBase` (Backend=**Mujoco**) | `DifferentialDrive` (centre wheels), `ControlSurface`, `ControlInput`, `SimControl`, `CameraControl`, `FollowArm`+`FollowCamera` | `DT_LiftDriveHolonomic_Motors` (all 14 actuators parsed from the MJCF) |
| `/Game/Robots/BP_RammpGen1_Mujoco` | *not migrated* — a Chaos chair carrying a MuJoCo arm child actor. If it gets a base component, set Backend=**Chaos** explicitly: `Auto` would find the arm articulation attached under it. | | |
| `/Game/Robots/RammpGen1/BP_RammpGen1PoweredFront_Ramms` (**pawn**, child of the imported `rammp_gen1_powered_front` articulation from `mujoco/rammp_gen1`; `AutoPossessPlayer=Player0`) | MuJoCo — `RobotBase` (Backend=**Mujoco**) | `DifferentialDrive` (drive wheels, velocity control), `RammpGen1Controller` (elevators / translators / caster arm / rear lift, under the chair's `lift.*` ids), `ControlSurface`, `ControlInput` (`DA_RammsInput_RammpGen1`), `SimControl` (`home` key), `CurbController` (`RammsRammpGen1CurbController`: the curb crossing), `DriveModeSelector` (`differential`, `curb`), `CameraControl`, `FollowArm`+`FollowCamera` on `chassis`; on the MJCF's `seat` body the chair's seat, rails, mounts and cameras (meshes) and `RammsSeat` (its occupant); the Gen3 arm in the MJCF with `ArmIK` (`RammsMjEndEffectorController`) and `ArmTeleop` (`RammsMjArmTeleopComponent`: `arm.*`, `gripper.*`) | `DT_RammpGen1PoweredFront_Motors` (the MJCF's 10 actuators; translators in cm). Built by `Scripts/rammp_gen1_mujoco/`; level `Map_RammpGen1Curb_URL` |

All tables live in `/Game/Robots/Data`. `Scripts/pie_tests/base_component/make_assets.py`
(re)creates the chair setup and the linkage tables; `make_pawns.py` builds both
MuJoCo pawns. Both are idempotent.

### Commanding a motor: torque, position, or speed

`SetMotorCommand(Id, v)` means whatever the motor's `ERammsActuatorType` says:
newton-metres for a Torque actuator, a target angle / length for a Position
one, a target rate for a Velocity one. It is the raw route, and a controller
using it has to know which kind it is talking to.

`SetMotorVelocityCommand(Id, radPerSec)` is the route a **drive** controller
should use. It expresses a wheel speed and lets the base work out how to get
it: passed straight through to a Velocity actuator, or closed as a PI loop over
`GetMotorVelocity` on a Torque one, with gains from the motor's row
(`FRammsVelocityGains`) or the base's `DefaultVelocityGains`. The target is
held until changed; `ClearMotorVelocityCommand`, `ReleaseMotor`, or a direct
`SetMotorCommand` on the same motor all drop it, so the loop never fights
another writer.

The distinction is not cosmetic. A wheel rate written into a Torque actuator is
applied as newton-metres — the holonomic base did this and turned its wheels at
about 3% of the commanded rate, which reads from outside as bad traction rather
than as a unit error. `SetDefaultVelocityGains` and `GetPeakVelocityError`
exist so the loop can be tuned against a running robot.

### Motor registries (`FRammsMotorSpec` rows)

`DT_RammpGen1_ChaosMotors` — the chair's wheels by their physical side (see *Turn
mixing and joint signs* below for the swap that used to be here) and the six
constraint-driven position motors:

| Id | Type | ChaosName | Drives | ControlRange | Direction |
|---|---|---|---|---|---|
| `left_motor` | Torque | `drive_wheel_l` (bone) | wheel spin | (0,0) = defer | +1 |
| `right_motor` | Torque | `drive_wheel_r` (bone) | wheel spin | (0,0) = defer | +1 |
| `left_elevator`, `right_elevator` | Position | `motor_swing_arm_l/_r` (constraint) | drive-motor elevator swing arms, **rad** | defer to constraint limits | +1 |
| `left_translator`, `right_translator` | Position | `dw_main_plate_l/_r` (constraint) | drive-plate linear actuators fore/aft, **cm** | defer | +1 |
| `front_caster_elevator`, `rear_caster_elevator` | Position | `front/rear_caster_swing_arm` (constraint) | caster arm elevation, **rad** | defer | +1 |

On Chaos a **Position** motor's `ChaosName` is a physics-asset *constraint*
(the same six `URammpGen1ControllerComponent` lists): the backend drives its
target and infers the degree of freedom from the constraint's first non-locked
axis — a linear axis → linear actuator in cm, else an angular one (twist = X,
swing2 = Y, swing1 = Z) in radians; reads come back the same way. Drive
stiffness / damping / force limit are the base component's
`ChaosPositionDrive*` settings (defaults match `RammpGen1Controller`).

`URammpGen1ControllerComponent` (the chair's rate-limited lift/linkage targets:
`SetAngularMotorTarget(constraint, degrees)`, `SetLinearMotorTarget(constraint,
cm)`, the getters) now **routes through the robot base** when the owner has one
with a backend (`bUseRobotBase`, default on): each entry maps to the registry
motor whose `ChaosName` is its constraint (or an explicit `MotorId`), the
interpolated target becomes a `SetMotorCommand` (radians / cm) and the getters
read the base — so the same API drives a MuJoCo chair's position actuators. An
entry the registry doesn't list keeps driving its constraint directly, and a
`RammpGen1Controller` with `bUseRobotBase` off is disabled per constraint on the
first base command so the two never fight over a drive target.

**Turn mixing and joint signs.** `JoystickToDifferentialDrive` used to mix
`Left = throttle − steering`, the opposite of its own comment, so joystick
X = +1 slowed the *left* wheel and every honestly-named robot turned left. The
chair Blueprint had compensated by swapping its wheel bones
(`LeftWheelBoneName = drive_wheel_r`, although `drive_wheel_l` sits at
component Y = −30 cm, the UE left). Both are fixed together: the mixing is
`Left = throttle + steering` (and the over-speed turn damping opposes the
turn accordingly), and the chair's bone names / `ChaosName`s are the honest
ones — so the chair still turns right on X = +1 and the MuJoCo bases now do
too (`run_chaos.sh` / `run_mj_full.sh` assert yaw increases). The library's
kinematics helpers and the odometry use the same sense: a positive angular
velocity / heading change is clockwise (UE yaw increasing), so
`GetOdometry().Orientation.Yaw` tracks the actor's yaw. On MuJoCo the
other sign lives per joint: `lift_drive_holonomic`'s centre-wheel hinges are
authored about **−Y** (the linkage's about +Y), so a positive ctrl rolled them
backwards — `DT_LiftDriveHolonomic_Motors` carries `Direction = −1` for them
(`make_pawns.py` derives it from the joint axis) and forward is forward.

`DT_LiftDriveLinkage_Motors` — one row per MJCF actuator, ranges from
`lift_drive_linkage_ue.xml`:

| Ids | Type | ControlRange (rad or N·m) |
|---|---|---|
| `left_front_crank`, `right_front_crank` | Position | −0.029 … 2.308 |
| `left_rear_crank`, `right_rear_crank` | Position | 0 … 2.246 |
| `left_center_hip_a`, `right_center_hip_b` | Position | −0.764 … 0.813 |
| `left_center_hip_b`, `right_center_hip_a` | Position | 0 … 1.717 |
| `{left,right}_{front,rear,center}_wheel` | Torque | −30 … 30 |

Notes on the row schema: `Id` is the canonical (and MuJoCo actuator) name and
defaults to the row name; a `ControlRange` with min ≥ max means "no clamp here,
defer to the backend's own range"; `Direction` (±1) maps the robot's positive
sense onto the engine's joint sign for both commands and reads.

### 5-bar kinematics (`FRamms5BarLinkageSpec` rows, `DT_LiftDriveLinkage_5Bar`)

Each lift_drive centre leg is a parallel 5-bar: two grounded hip position
actuators drive two 2-link chains that meet at the centre-wheel mount. The
table holds only the geometry (cm, in the leg's local x-z plane) — the motor
registry deliberately doesn't:

| Row | Motors (A, B) | PivotA / PivotB | Links (prox, dist) | ZeroDir A/B | Sign A/B | Elbow A/B | Flip |
|---|---|---|---|---|---|---|---|
| `left_center` | `left_center_hip_a`, `left_center_hip_b` | (6.5, 20.99) / (−6.5, 20.99) | 16.0, 22.5 | −0.240 / −2.902 | **−1 / +1** | up / down | no |
| `right_center` | `right_center_hip_a`, `right_center_hip_b` | (−6.5, 20.99) / (6.5, 20.99) | 16.0, 22.5 | −2.902 / −0.240 | **+1 / −1** | down / up | yes |

Sign convention: a MuJoCo hinge about **+Y** rotates +X toward −Z, so the link
angle is `ZeroDir − q` (Sign −1) for a `0 1 0` axis and `+1` for `0 -1 0`.
Getting it backwards makes the leg move the opposite way (this was found live).
At the reference pose (q = 0) the endpoint is 12.7 cm below the pivots and
`hip_b` sits on its range floor, so **the reference pose is the most-retracted
one**: targets above ~12.7 cm are refused as unreachable; lowering the endpoint
(6–12 cm) extends the leg and lifts the body.

## Control surfaces

### 0. The robot's control surface (`RammsRobotControlSurfaceComponent`)

Every robot actor carries one `ControlSurface` component. On BeginPlay it
gathers every sibling component that implements `IRammsControlContributor`
(differential drive, RAMMP Gen1 lift controller, 5-bar linkages, camera control),
merges the controls they describe into one `FRammsControlSurface` (the shared
model from the ramms-ui `RammsControl` module), and appends a raw **Motors**
group for every RobotBase registry motor no contributor claims — so a freshly
imported robot with only a `RobotBase` is already controllable. Nothing is
wired by name: add a contributor to the actor and its controls appear.

| Control id | Contributor | Kind / units | Notes |
|---|---|---|---|
| `drive.forward`, `drive.turn` | `RammsDifferentialDriveController` | Continuous, normalized ±1 | paired (joystick); refused while an external hold is active |
| `lift.<constraint>` | `RammpGen1ControllerComponent` | Position, deg / cm | groups Lift / Casters; range from the registry, else the constraint limits |
| `linkage.<name>.height` | `Ramms5BarLinkageController` | Position, cm | range derived from the IK + motor ControlRanges (`GetReachableHeightRange`) unless `EndpointHeightRange` is authored |
| `camera.next`, `camera.reset` | `RammsRobotCameraComponent` | Action | |
| `camera.orbit_yaw`, `camera.orbit_pitch`, `camera.zoom` | `RammsRobotCameraComponent` | Continuous rate | integrated per tick |
| `arm.forward`, `arm.strafe`, `arm.up`, `arm.yaw`, `arm.pitch`, `arm.roll` | `RammsEndEffectorTeleopComponent` (Chaos Kinova) / `RammsMjArmTeleopComponent` (MuJoCo) | Continuous rate, normalized ±1 | integrated per tick at the teleop speeds; same ids on both backends |
| `arm.resync` | same | Action | snap the IK target to the live end effector |
| `gripper.open`, `gripper.close`, `gripper.toggle`; `gripper.closed` | same (when a gripper is present) | Actions; Position 0/1, read-only | `gripper.closed` is state only (`bReadOnly`): change it through the actions |
| `sim.reset`, `sim.pause`, `sim.step`; `sim.running` | `RammsMjSimControlComponent` (MuJoCo scenes) | Actions; Position 0/1 with readback | what URLab's `UMjInputHandler` hotkeys R / P do, without the key collisions |
| `sim.debug.<contacts\|visuals\|collisions\|joints\|quick_convert_collisions\|shader_mode\|tendons>` | `RammsMjSimControlComponent` | Action | the URLab 1–7 debug toggles |
| `motor.<id>` | *(unclaimed registry motors)* | from `FRammsMotorSpec` | Position → rad, Velocity → rad/s, Torque → backend units; an unset `ControlRange` stays unbounded (no clamp, the panel picks a display range) |

API (`BlueprintCallable`, also the `IRammsControlSurfaceProvider` /
`IRammsControlSink` interfaces): `DescribeControlSurface()`,
`SetControl(Id, Value, Source)`, `TriggerControl(Id, Source)`,
`ReleaseControl(Id, Source)`, `GetControlValue(Id)`, `GetControlSurfaceJson()`.
Values are clamped to the axis range; unknown ids are refused. Sources are
arbitrated: Autonomy > Remote > local (Keyboard / Gamepad / Touch) > Script,
and a Remote / Autonomy command holds its axis over local input for
`ExternalHoldSeconds` (0.3 s; equal or lower sources yield at once). Releasing
a Continuous axis springs it to its default; releasing a Position axis stops
holding the target (`ReleaseMotor`).

**The drive deadman.** A Continuous or Velocity control held by a Remote or
Autonomy source springs back once nothing has been heard from that source on
the surface for `DeadmanSeconds` (0.3 s, a class default) plus a grace of the
last two frames. Heard means any command from that source the surface applied
-- a set, a trigger, a release, of any control -- so it is per source, not per
control: a client sending each control in its own request at 3 frames a second
is still there. Springing back, a Continuous control goes as a release from
its source would (contributor `ReleaseControl`, else `ApplyControl(Default)`; a
raw torque motor is commanded its default); a Velocity control (a raw speed
motor in the low-level mode) is commanded its default, 0, rather than released,
since a released speed servo may coast and MuJoCo's `<velocity>` cannot let go.
Either way the hold goes and local input takes over. Untouched: Keyboard,
Gamepad, Touch and Script commands; the robot's own commands
(`SetControlInternal`: drive-mode stances, the Gen1 crossing's arm hold);
Position, Enum, Action and Text controls; a control another source took over;
one a drive-mode switch moved to another contributor (the mode that stood down
zeroed it). The deadman runs on real time on the core ticker, so it also
springs back while the world is paused. `Source` is chosen by the caller (any
Remote Control client can send as Autonomy), and Remote Control has no client
identity, so clients sending as the same source keep each other alive.
`ExternalHoldSeconds` (Blueprint-writable) and `DeadmanSeconds` are both used
within 0.1-2 s. Reports: `LogRammsControlSurface`. Tests:
`Ramms.Control.Deadman.*`.
Every surface registers with `RammsUISubsystem` (ramms-ui) on BeginPlay —
`GetAllControlSurfaces()` / `FindControlSurfaceByRobotName()`, or from Python
`unreal.RammsRobotControlSurfaceComponent.find_control_surfaces(any_actor)` —
so panels and input components find every controllable robot without naming it.

```python
cs = pawn.get_component_by_class(unreal.RammsRobotControlSurfaceComponent)
for a in cs.describe_control_surface().get_editor_property("axes"): print(a.get_editor_property("id"))
cs.set_control("drive.forward", 1.0, unreal.RammsControlSource.SCRIPT)
cs.set_control("linkage.LeftCenterLinkage.height", 8.0, unreal.RammsControlSource.SCRIPT)  # within the range the linkage reports
cs.release_control("drive.forward", unreal.RammsControlSource.SCRIPT)
```

The sections below describe the underlying components; scripts and panels
should prefer the surface.

### 0b. The HUD (ramms-ui panels)

`URammsControlHUDSubsystem` (a local-player subsystem in ramms-ui) is the one
spawn path for the sim's UI: as soon as a robot registers a control surface
it creates a `URammsLayoutHost` with `URammsSimLayout` (slots SurfacePanel /
Joystick / Status) and pools a `URammsControlSurfacePanel` and a
`URammsSurfaceJoystick` — for the chair's controller, the MuJoCo test game
mode's plain controller, any controller. Project Settings > Plugins > Ramms
Control HUD (`URammsControlHUDSettings`) turns it off, swaps the layout,
picks a theme, and controls the two things that make it reachable in PIE:
it removes the engine's `DefaultTouchInterface` virtual joystick (which
overlays the viewport whenever `bUseMouseForTouch` fakes touch) and puts the
player in Game-and-UI input mode with the cursor shown. The panel renders whatever the surface describes: one
collapsible section per group, a joystick per paired Continuous axes
(drive, arm move / rotate, camera orbit), hold buttons for lone rate axes
(`arm.up`, `camera.zoom`), a slider row (`URammsAxisControl`) per Position /
Velocity axis, a button per Action, and a plain value for read-only state
(`gripper.closed`); it rebuilds when the surface's version changes. On a
slider row the slider and its value are the **target** (it tracks the live
pose until the row is first commanded, then holds the target) and a separate
"live" column follows the motor. The wheel over the panel scrolls it; the
groups size to their content (no inner scrollbars). Everything goes through `SetAxis` /
`TriggerAction` / `ReleaseAxis` with `Source = Touch`, so it arbitrates like
any other driver. From Python (`hud_check.py`):

```python
hud = unreal.RammsControlHUDSubsystem.get(pawn)
panel, joy = hud.get_surface_panel(), hud.get_joystick()
joy.simulate_input(unreal.Vector2D(0.0, -1.0))          # thumb up = forward
panel.find_row("linkage.LeftCenterLinkage.height").simulate_value(-5.0)
panel.find_row("sim.pause").simulate_action()
```

### 1. Blueprint / C++ (the same functions everywhere)

`URammsDifferentialDriveController` (public API unchanged by the migration):

| Function | Meaning |
|---|---|
| `SetDriveInput(FVector2D)` | player path — X turn, Y forward, ±1; reached through the surface's `drive.forward` / `drive.turn` (the legacy per-tick write from the vehicle template is gone) |
| `SetExternalDriveInput(FVector2D)` | access devices / autonomy; wins over the player path for `ExternalInputHoldSeconds` (0.3 s) after each call |
| `IsExternalDriveActive()` | true while that hold is live |
| `GetOdometry()` / `ResetOdometry(pos, rot)` | integrated from wheel velocity |
| `GetLeftWheelState()` / `GetRightWheelState()` | angular velocity, applied torque, … |
| `SetControlMode(Torque\|Velocity)`, `SetSlipModelingEnabled(bool)` | |

`URamms5BarLinkageController` (one per leg):

| Function | Meaning |
|---|---|
| `SetEndpointTarget(FVector2D XZ)` | IK → commands both hips; **false** (nothing commanded) when unreachable or outside a motor's `ControlRange` |
| `SetEndpointHeight(float Z)` | keeps the current X |
| `SetJointAngles(FVector2D AB)` | direct joint command |
| `GetCurrentEndpoint()` / `GetCurrentJointAngles()` / `GetLastTarget()` | FK from live joint reads |
| `SolveTarget(XZ, out bReachable)` | IK preview |

`URammsRobotBaseComponent` (for new controllers or ad-hoc control):
`SetMotorCommand(Id, v)`, `GetMotorValue(Id)`, `GetMotorVelocity(Id)`,
`GetMotorTransform(Id, out)`, `GetMotorSeparation(IdA, IdB)`, `HasMotor`,
`GetMotorType`, `HasBackend`.

### 2. Player input: Enhanced Input -> the control surface

Keys and gamepad reach the robot through `RammsControlInputComponent`
("ControlInput" on the pawn) and its `URammsControlInputMap` assets — no
component polls keys any more. The map (`/Game/Input/Ramms/DA_RammsInput_*`)
names the mapping context to add and binds each `UInputAction` to control
Ids; `make_input_assets.py` authors all of it and is the place to change a
key. Binding modes: **Axis** (value × Scale sets the axis, Completed
releases it — 2-D / 3-D actions feed `ControlId` / `ControlIdY` /
`ControlIdZ`), **Stick** (as Axis, but X feeds whatever the surface pairs
with `ControlIdY`'s control — `drive.turn` on a differential drive or a curb
crossing, `drive.strafe` on a holonomic one — and Z only what X and Y do not:
a twist turns a holonomic base and does nothing on a differential one; an
axis held off centre while a mode switch changes what it drives sends
nothing until it is back to centre), **Action** (fires once per press, when
the action first triggers, so a Hold trigger on the mapping makes a button
need holding; an Enum control such as `drive.mode` steps to its next choice),
**Increment at rate** (a held key moves a Position target at RatePerSecond,
clamped to the axis range; the motor holds where you let go). Ids may be
wildcards (`linkage.*.height`, `motor.*_front_crank`), so one map serves a
robot family. The component reports an action a gamepad key drives (and no
keyboard key) as source `Gamepad`, otherwise `Keyboard`.

`IMC_RammsRobot` (shared by every map):

| Keys | Action | Binds to |
|---|---|---|
| W / S, A / D, Q / E; left stick, RB + right stick X | `IA_Ramms_DriveStick` (3-D, Stick) | `drive.forward` (W / S, stick Y); X (A / D, stick X) the mode's pair: `drive.turn` on a differential drive, `drive.strafe` on a holonomic one; Z (Q / E, RB + right stick X, a twist) `drive.turn` where X does not turn |
| right stick (no shoulder button held) | `IA_Ramms_CameraLook` (2-D) | `camera.orbit_yaw` / `camera.orbit_pitch`: orbits the active camera, or looks around with a first-person one |
| LB, RB | `IA_Ramms_PadLift` / `IA_Ramms_PadTwist` | nothing: chords that, held, move the right stick off the camera onto the lifts (LB) or the twist (RB) |
| Tab, View | `IA_Ramms_DriveMode` | `drive.mode` (next mode in the selector's `CycleModeIds`) |
| Enter, A | `IA_Ramms_CurbCross` | `curb.assist` (curb assist on/off: with it on, drive at a curb to cross it; the panel's "Cross the curb ahead" is `curb.negotiate`) |
| End held, B held (0.5 s) | `IA_Ramms_CurbStop` | `curb.abort` |
| d-pad | `IA_Ramms_SeatJog` (2-D) | `seat.jog_fore_aft` / `seat.jog_up` |
| X held (0.5 s) | `IA_Ramms_SeatReset` | `seat.reset` |
| E / Q | `IA_Ramms_LinkageHeight` | `linkage.*.height` (6 cm/s); only the linkage pawn binds it, and Q / E's twist turns nothing on its differential drive |
| Y / H, T / B, Z / X, C / V; LB + right stick Y (A), RT / LT (B), LB + right stick X (C) | `IA_Ramms_MotorGroupA..D` | per family: cranks / hips (0.6 rad/s), chair elevators / translators / caster arms |
| N / Y, Home / right stick click | `IA_Ramms_CameraNext` / `CameraReset` | `camera.next` / `camera.reset` |
| I / K, J / L, U / O | `IA_Ramms_ArmMove` (3-D) | `arm.forward` / `arm.strafe` / `arm.up` |
| ← →, ↑ ↓, M / . | `IA_Ramms_ArmRotate` (3-D) | `arm.yaw` / `arm.pitch` / `arm.roll` |
| R | `IA_Ramms_ArmResync` | `arm.resync` |
| [ , ] , G | `IA_Ramms_Gripper*` | `gripper.open` / `close` / `toggle` |
| P / Menu, Backspace, / | `IA_Ramms_SimPause` / `SimReset` / `SimStep` | `sim.pause` / `sim.reset` / `sim.step` |
| 1 – 7 | `IA_Ramms_SimDebug1..7` | `sim.debug.*` |
| F, left stick click | `IA_Ramms_EStop` | `safety.estop` (the emergency stop) |
| = held (1 s) | `IA_Ramms_EStopReset` | `safety.reset` |
| Page Down | `IA_Ramms_PowerLoss` | `safety.power_loss` (Cut power: a simulated power loss) |
| Page Up held (1 s) | `IA_Ramms_PowerRestore` | `safety.power_restore` |

The four stops are in every family's map (each robot with a robot base publishes
them: its control surface's Safety group). Setting one is a press; undoing one is
a key held for a second, so neither happens from a key brushed in passing. No
gamepad button is free to hold for a reset: reset a pad's stop at the keyboard or
on the HUD, whose panel tray carries them in two places, each showing the one of
its pair the stop state allows (E-stop or Reset E-stop, Cut power or Restore
power), and whose Safety tab has all four (the status strip shows the stop
state). A stop set at the robot's own controls (a key, the pad, a HUD button) is
undone at any of them and nowhere else, but for the console's developer override
(`Ramms.Stop.Reset`, `Ramms.Stop.PowerRestore`). What counts is the entry, not the
source a caller names: a Blueprint, Remote Control, Python or ramms-tools'
`--source Gamepad` is asked as a script for the stops, and so is an action fed by
`ControlInput`'s `InjectAction`; only a real key or button (and the HUD's buttons)
reach the robot through `IRammsControlSink::TriggerAtControls`.

Gamepad buttons use their Xbox names (PlayStation: A Cross, B Circle, X
Square, Y Triangle, View Create, Menu Options; LB L1, RB R1). The shoulder
buttons are chords: Enhanced Input's `ChordAction` trigger on the lift and
twist mappings, and a `ChordBlocker` on the camera's, so while one is held the
right stick moves what it names and not the camera. The sticks carry their own
dead zones in the context (radial 0.15 on the left stick and on the right one
as the camera's, axial on a right-stick axis on its own, full at 0.95), because
Enhanced Input ignores `DefaultInput.ini`'s legacy `AxisConfig` dead zones. The drive stick is one 3-D action so that a 3-axis
joystick or a space mouse maps onto the same action. `DA_RammsInput_Rider`
binds the drive, its modes, the curb crossing, the seat, the cameras and the
simulation, with no motor groups; give a pawn's `DriveModeSelector` a
`CycleModeIds` list (e.g. `differential`, `holonomic`) so that the mode button
never selects, or leaves, a mode outside it, such as a curb crossing, which
selecting another mode aborts wherever its wheels are.

Xbox-style (XInput) pads work as they are. Other HID gamepads come in through
the GameInput plugin (Win64 only), which on Windows reads only the devices that
`Config/DefaultInput.ini` lists, each with its button and axis mapping; the
Backbone Pro (VID 358A PID 0402) is listed. A new pad needs its own entry, and
its axis and button numbers measured first. Every device drives player 0
(`input.DeviceMappingPolicy=3`): the engine's PC default gave a second pad its
own local player, which the sim never creates. The game module also turns on
GameInput's background input (`Source/Ramms/Ramms.cpp`); otherwise an
unfocused editor read such a pad's sticks as pushed fully over and the camera
spun.

Since UE 5.7 a mapping context keeps its keys in `DefaultKeyMappings`; one
saved since then with keys only in the deprecated `Mappings` array has none.
`make_input_assets.py` writes the former.

The chair's pawn class (`ARammsSkeletalRobotPawn`, see `doc/robot_pawn.md`)
binds no input of its own, so these keys reach the chair only through the surface.

Mouse drag orbit and wheel zoom stay on `RammsRobotCameraComponent` (its
per-frame mouse deltas don't map onto rate axes). In RAMMS MuJoCo game modes
(`RammsMujocoTestGameMode`, `bDisableUrlabHotkeys`) URLab's `UMjInputHandler`
and its simulate widget are disabled, so R / P / O / 1-7 / Tab are ours; the
sim functions come back as the `sim.*` controls above. Pixel Streaming
keyboard events reach Enhanced Input like local ones (spike in
`ui_input_refactor_plan.md`). Touch panels and tests use the same path:
`ControlInput.InjectActionByName("IA_Ramms_DriveStick", (0, 1, 0), hold_s)`.
Tests that need the keys themselves (dead zones, held buttons, the reported
device) press them with `URammsInputTestLibrary.SetKeyDown` and move stick
axes with `SetAxisKey` (`Gamepad_LeftX`, ...; an axis stays where it was put).

### 2b. Player-controlled pawns for the MuJoCo bases

`BP_LiftDriveLinkage_Ramms` and `BP_LiftDriveHolonomic_Ramms` are **pawns**
(the imported URLab articulation is an `APawn`) with `AutoPossessPlayer =
Player 0`, a follow camera on `base_link` (spring arm, yaw-only inheritance so
the view stays level), a top-down camera, a **`RammsRobotCameraComponent`**
(N to switch cameras, mouse to orbit/zoom — see *Cameras* below), a
**`ControlSurface`**, a **`SimControl`** and a **`ControlInput`** carrying the
family's input map. Place one in a level and PIE / launch: the player
possesses it and drives it with the keyboard — locally or through the Pixel
Streaming page — through Enhanced Input and the control surface (§2); the
polled `RammsKeyboardTeleopComponent` it used to carry is gone.
`Scripts/pie_tests/base_component/make_pawns.py` builds all of it, and
`make_input_assets.py` owns the keys.

| Key | Linkage pawn | Holonomic pawn |
|---|---|---|
| W / S | drive forward / back (centre wheels) | same |
| A / D | turn left / right | turn in differential mode, strafe left / right in holonomic mode |
| Q / E | — (E / Q below) | turn left / right in holonomic mode |
| E / Q | centre 5-bar legs: endpoint up (retract) / down (extend) | — |
| Y / H | front cranks + / − | front hips + / − |
| T / B | rear cranks + / − | rear hips + / − |
| Z / X | — | front cranks + / − |
| C / V | — | rear cranks + / − |

Those keys live in `IMC_RammsRobot` (§2), which also owns the keys URLab's
`UMjInputHandler` used to take: RAMMS MuJoCo game modes disable that handler
and its simulate widget (`bDisableUrlabHotkeys`), so **1–7**, **P**, **R**,
**O**, **F** and **Tab** are ours and the sim functions come back as the
`sim.*` controls.

Position-motor keys are "increment at rate" bindings (§2): a held key moves a
*target* at the binding's `RatePerSecond`, clamped to the control's range; the
5-bar keys move the endpoint target the same way and only advance when the
linkage accepts it (so holding a key at a limit doesn't wind the target off
into the unreachable). The MuJoCo pawns
use `MaxTorque 20 N·m / MaxRPM 150` on the drive (the actuators allow ±30): the
chair's 7 N·m default barely moves a base with four undriven, damped wheels and
position-servo legs.

Validated live (2026-09-12): held keys through the editor and through the
Pixel Streaming player page drive both pawns, turn them, extend/retract the
linkage legs and move the cranks/hips. Two gotchas: the project's
`ARammsPlayerController::OnPossess` used to `CastChecked` the pawn to the chair
class and crashed on any other pawn (fixed in rammp-org/ramms-sim#40); and for
the *player page*, keyboard input only reaches the game viewport after a click
on the video (the forwarded click focuses it).

**Cameras.** Each pawn carries three cameras and a **`RammsRobotCameraComponent`**
(`CameraControl`) that switches between them and orbits/zooms the active one:

| Camera | Where | Notes |
|---|---|---|
| `FollowCamera` on `FollowArm` | `base_link`, pitch −18°, 320 cm, inherits yaw only | default; orbit/zoom target |
| `TopCamera` on `TopArm` | `base_link`, straight down, 550 cm, inherits nothing (north-up map view) | orbit/zoom target |
| `PossessCamera` on `PossessCameraArm` | added by URLab `AMjArticulation::PossessedBy`, attached to `Bodies[0]` — the static `worldbody` in these scenes, so it **stays at the spawn point** | excluded from the cycle (`CameraNames`) |

| Input | Action |
|---|---|
| **N** | next camera (Follow → Top → …); `CameraNames` lists the cycle in order and `[0]` is the start camera (without it: authored cameras first, runtime-added last) |
| **Right-drag** (or left-drag, `bAlsoOrbitWithLeftDrag`), **right stick** | orbit: yaw / pitch the active camera's spring arm (`OrbitSensitivity` °/px; the stick through `camera.orbit_*` at `ControlOrbitRateDegPerSec`, 90 °/s), pitch clamped to `[MinPitch, MaxPitch]` = [−85°, 15°]. A first-person camera -- on an arm authored at no length, such as the seat's `SeatEyeCamera` at the occupant's eyes -- looks around instead: `[FirstPersonMinPitch, FirstPersonMaxPitch]` = [−70°, 50°], and no zoom |
| **Mouse wheel** | zoom: one wheel click = one step of `ZoomStepFraction` (8 %) of the current arm length (or a fixed `ZoomStep` with `bZoomProportional` off) × `ZoomSensitivity`; the arm eases toward it at `ZoomInterpSpeed` (10/s; 0 = instant) within `[MinArmLength, MaxArmLength]` = [60, 1500] cm. A physical click arrives as a burst of wheel events (macOS smooth scrolling: ~16 for one line), so a burst counts as one step: a new step starts after the wheel was idle for `ZoomIdleGap` (0.08 s), or when `ZoomRepeatDelay` (0.3 s) has passed since the last step (a held wheel repeats at ~3 steps/s) — that burst is why the old 40 cm-per-event zoom jumped metres per click. Tune `ZoomSensitivity` / `ZoomStepFraction` / `ZoomRepeatDelay` on the `CameraControl` component |
| **Home** | reset the active arm to its authored rotation/length |

Everything is also a Blueprint/Python call on the component — `NextCamera()`,
`ActivateCamera(Name)`, `Orbit(DeltaYaw°, DeltaPitch°)`, `Zoom(DeltaCm)`,
`ResetOrbit()`, `GetActiveCamera()` — so a touch UI or a gamepad stick can drive
the same arm. Validated live (2026-09-13, when the key was still Tab): camera cycling, wheel zoom and Home through the
Pixel Streaming page; orbit and zoom through `Orbit()`/`Zoom()` from Python;
and a real mouse drag on the editor's PIE viewport orbits *while* dragging.

How the mouse is read (matters in the editor): in a PIE viewport the press
that starts a drag is taken by the viewport itself (focus / capture) and never
reaches `PlayerInput`, while the drag's movement does — so a plain
`IsInputKeyDown(RightMouseButton)` gate only fires at release and the view
jumps once. The component therefore also reads Slate's pressed-button set
(only while the cursor is over the game viewport, so dragging an editor panel
doesn't orbit) and Slate's cursor position as the movement fallback; the raw
`MouseX/MouseY` axes are used whenever they moved (captured / hidden cursor).


### 2c. Test-drive map: `Map_BaseTest_URL` + `BP_LiftDriveTestGameMode`

`Map_BaseTest_URL` (in the RammsPrivateAssets plugin) has a **GameMode Override** of
`BP_LiftDriveTestGameMode` (child of `ARammsMujocoTestGameMode`, RammsMujocoSupport)
and a `PlayerStart`; the raw placed articulations were removed (the game mode
spawns the robot). Press **Play**: the chosen lift-drive pawn is spawned at the
PlayerStart *before* the MuJoCo scene compiles (a pawn spawned at player login
would never be simulated), a plain `PlayerController` possesses it, the engine
is unpaused as soon as the manager is up (it starts paused by design), and the
simulate widget is hidden. Then drive with the keys in §2b.

- **Pick the robot**: `BP_LiftDriveTestGameMode` → `DefaultPawnClass`
  (`BP_LiftDriveHolonomic_Ramms` by default; set `BP_LiftDriveLinkage_Ramms` for
  the linkage base). Or override the game mode per map in World Settings.
- Options on the game mode: `bStartSimulationOnBeginPlay`,
  `SimulationStartTimeoutSeconds`, `bHideSimulateWidget`,
  `bSpawnDefaultPawnBeforeCompile`.
- `Scripts/pie_tests/base_component/make_test_map.py` (re)creates the game mode
  and rewrites the map.

### 3. Python remote execution (editor)

`Scripts/editor_remote_exec.py --file <script>` runs a script in the open
editor (Remote Execution enabled; on macOS the helper unicasts discovery to
`127.0.0.1:6766`). In PIE:

```python
import unreal
w = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_game_world()

# MuJoCo linkage base
robot = next(a for a in unreal.GameplayStatics.get_all_actors_of_class(w, unreal.Actor)
             if a.get_component_by_class(unreal.RammsRobotBaseComponent))
robot.get_component_by_class(unreal.RammsDifferentialDriveController).set_drive_input(unreal.Vector2D(0.0, 1.0))
for leg in robot.get_components_by_class(unreal.Ramms5BarLinkageController):
    leg.set_endpoint_target(unreal.Vector2D(0.0, 8.0))   # extend: lifts the body
base = robot.get_component_by_class(unreal.RammsRobotBaseComponent)
base.get_motor_velocity("left_center_wheel"); base.set_motor_command("left_front_crank", 0.5)

# Chaos chair — prefer the surface (§0); the external path still wins for 0.3 s per call
pawn = unreal.GameplayStatics.get_player_pawn(w, 0)
pawn.get_component_by_class(unreal.RammsDifferentialDriveController).set_external_drive_input(unreal.Vector2D(0.0, 1.0))
```

Rules learned the hard way: each remote command runs synchronously on the game
thread (sequence short scripts with local sleeps, from bash); **never
`set_editor_property` on a live PIE component** — use the `Set*` UFUNCTIONs;
the MuJoCo scene in `Map_BaseTest_URL` starts **paused** — call
`manager.set_paused(False)` on the `AMjManager` actor; the chair pawn's own
(legacy vehicle-template) Event Tick still writes its joystick, so disable the
actor's tick for scripted driving (`cs_common.quiet_local_input`).
Ready-made chains: `Scripts/pie_tests/base_component/`.

### 4. Remote Control API (HTTP, `:30010`; Web UI on `:30000`)

Only allow-listed functions (`Config/DefaultRemoteControl.ini`; see
[remote_and_scripting.md](remote_and_scripting.md)) can be called through the
Remote Control API on a running PIE / `-game` instance. For driving, that is
the control surface: `GetControlSurfaceJson` lists the ids and ranges, and a
held command must be re-sent (the drive deadman springs it back about 0.3 s
after its source goes quiet). `Plugins/RammsCore/Scripts/unreal_remote/control_surface.py`
wraps it:

```python
from unreal_remote import UnrealRemote
from unreal_remote.control_surface import ControlSurface
cs = ControlSurface.find(UnrealRemote())[0]
cs.describe()["axes"]; cs.set("drive.forward", 1.0); cs.trigger("gripper.toggle"); cs.get("lift.motor_swing_arm_l")
```

```http
PUT http://127.0.0.1:30010/remote/object/call
{
  "objectPath": "/Game/Maps/UEDPIE_0_Map_Demo.Map_Demo:PersistentLevel.BP_RammpGen1_Ramms_C_0.ControlSurface",
  "functionName": "SetControl",
  "parameters": { "Id": "drive.forward", "Value": 1.0, "Source": "Remote" }
}
```

Call the `Set*` functions; do not write properties of live components through
`/remote/object/property` (array-valued `TOptional`s and live URLab components
get cleared). Object paths differ between PIE (`UEDPIE_0_` prefix) and
`-game`.

### 4b. RammsAccess (UDP intents, `:30040`)

`RammsAccessInputComponent` (the ramms-access plugin) consumes the v1 intent
stream and drives the surface with `Source = Autonomy` — `drive.*`, the
`arm.*` rate axes, `gripper.*` / `arm.resync` actions — which outranks local
input for the surface's hold window; watchdog / estop release everything.
`Scripts/pie_tests/base_component/access_send.py` streams test packets.

### 5. URLab bridge (ZMQ, `:5559`) — coexistence

When the base component drives a MuJoCo articulation it selects that
articulation's **UI control slot** (`ControlSource = 1`); the bridge's network
slot is then not applied to `d->ctrl`. Drive the base from UE (this
architecture) *or* from the bridge, not both. Known limitation: if an enabled
`UMjArticulationController` (e.g. the arm's end-effector controller) is on the
**same** articulation, URLab applies only that controller's `ctrl` — the base
component warns; the fix belongs in URLab's `ApplyControls` (see the roadmap).

## Reproducing the validation

Screenshots and GIFs of these runs are not versioned (`doc/media/` is ignored).
To see them again: Play `Map_BaseTest_URL` (or `Map_Demo` for the chair) and
drive with the keys in §2b, or run the scripted checks in
`Scripts/pie_tests/base_component/` (`run_chaos.sh`, `run_mj_full.sh`), which
assert forward drive, turn direction, the 5-bar retract/extend and the chair's
position motors and print what they measured.
