# Robot base component: design

**Status (2026-12-09): built.** The base component landed on 2026-09-14
(rammp-org/ramms-core#22, rammp-org/ramms-mujoco-support#3, rammp-org/ramms-sim#42) and grew
through 2026-11-30: speed commands, a third backend, motion profiles, brakes, a command offset layer
and the robot's stops (table below). How to drive a robot is in [Controls and input](controls.md);
the stops in full are in the
[RammsCore README](https://github.com/rammp-org/ramms-core#the-normal-stop-the-emergency-stop-and-a-simulated-power-loss).

## Goal

One set of controllers drives a robot on any physics engine. A robot actor carries **one
`URammsRobotBaseComponent`** ("RobotBase"), which loads a **motor registry** (a DataTable of
`FRammsMotorSpec` rows) and resolves a **physics backend** once. Every drive, lift, linkage, seat
and curb controller then addresses motors **by id** through that component and never touches
physics itself. The component holds no notion of what a motor is for: a controller names the ids it
drives.

```
 controllers (differential, holonomic, 5-bar, lifts, seat, curb, level assist)
        │  SetMotorCommand(Id, v)            motor registry (DataTable of FRammsMotorSpec):
        │  SetMotorVelocityCommand(Id, rad/s)  Id, ChaosName, Type, ControlRange, Direction,
        │  GetMotorValue / GetMotorVelocity    VelocityGains, MaxVelocity / MaxAcceleration,
        │  SetMotorBrake, stops …              brakes
        ▼
 ┌─────────────────────────── URammsRobotBaseComponent ───────────────────────────┐
 │ clamp to ControlRange · apply Direction · speed loops · profiles · offsets ·   │
 │ brakes and stops · route to the backend (IRammsActuationBackend)               │
 └──────────┬───────────────────────────┬───────────────────────────┬─────────────┘
   Chaos skeletal (RammsCore)    MuJoCo (RammsMujocoSupport)   Chaos articulation (RammsMujocoSupport)
   bone torque, constraint       actuator ctrl on a URLab      the same URLab articulation,
   drives on a skeletal mesh     AMjArticulation                simulated by Chaos
```

## The motor registry

One row per addressable motor, with only intrinsic facts (no role, no side):

| Field | Meaning |
|---|---|
| `Id` | the canonical name controllers use; also the MuJoCo actuator name. Defaults to the row name. An id absent from the registry still routes, with a one-time warning |
| `ChaosName` | the Chaos name when it differs: a skeletal bone (Torque) or a physics-asset constraint (Position) |
| `Type` | `ERammsActuatorType`: Torque, Position or Velocity |
| `ControlRange` | the command clamp in the robot's sense; min >= max (the default (0, 0)) means no clamp here, defer to the backend's own range |
| `Direction` | +1 or -1: maps the robot's positive sense onto the engine's joint sign, for commands and reads alike, so controllers carry no per-side sign flips |
| `VelocityGains` | `FRammsVelocityGains` (`Kp`, `Ki`, `MaxIntegralTorque`, `StiffDamping`, `StiffIntegral`) for the speed loop on a Torque motor; Kp 0 means the base's `DefaultVelocityGains` |
| `MaxVelocity`, `MaxAcceleration` | Position motors: the real actuator's rate and acceleration; every position command is eased through them |
| `BrakeTorque`, `bHasPowerLossBrake`, `EStopBrakeTorque` | the motor's brake, whether it closes without power, and what it closes with at an emergency stop |

A 5-bar linkage's geometry is deliberately not in the registry: `URamms5BarLinkageController`
takes its own table (`FRamms5BarLinkageSpec`) and still commands its motors through the base by id.

## The three backends

`Backend` on the component picks the engine (`ERammsPhysicsBackend`), resolved at BeginPlay or
lazily on first use, so consumers may call in from their own BeginPlay in any order. A backend
that cannot drive the robot is discarded; with none resolved, motor commands are safe no-ops.

| Backend | Where | Chosen by | Notes |
|---|---|---|---|
| Chaos skeletal (`FRammsChaosActuationBackend`) | RammsCore, native | `Chaos` or `Auto` with no articulation | A Torque motor is a simulated bone (torque about its local Y); a Position motor is a physics-asset constraint whose driven axis is its first non-locked one (linear in cm, else angular in rad: twist X, swing2 Y, swing1 Z), with the base's `ChaosPositionDrive*` stiffness, damping and force limit. Velocity motors are not supported. Marked deprecated in the code in favour of the articulation backend; the Chaos chair still uses it |
| MuJoCo (`FRammsMujocoActuationBackend`) | RammsMujocoSupport, registered at module startup | `Mujoco`, or `Auto` with an articulation on the actor or attached under it | Motors are MJCF actuators; reads are the actuator's joint (slides in cm). Speed loops and position profiles run at the physics rate |
| Chaos articulation (`FRammsChaosArticulationBackend`) | RammsMujocoSupport | `Chaos` on a robot whose URLab articulation `URammsChaosArticulationComponent` simulates | Motors addressed by MJCF actuator name, in MuJoCo's units, so the same registry drives the robot on either engine |

RammsCore depends on neither MuJoCo nor URLab: the two articulation backends reach it through
`RammsActuationBackends` (`RammsActuationBackendRegistry.h`). A level picks the engine for its
articulations with `ARammsPhysicsSettings` (overridable by `-RammsPhysics=` or
`ramms.Physics.Engine`); see the
[RammsMujocoSupport README](https://github.com/rammp-org/ramms-mujoco-support#choosing-the-engine-per-level).

The articulation backends look for an articulation on the owner or attached under it, never
elsewhere in the level. `BP_RammpGen1_Mujoco`, a Chaos chair carrying a MuJoCo arm as a child
actor, sets `Backend = Chaos` so that `Auto` would not take the arm. Since the Chaos articulation
backend arrived (rammp-org/ramms-core#40, 2026-10-29), though, `Chaos` tries that backend first,
and it finds the same child articulation: by a reading of the code, the chair's motors are routed
to the arm, which is switched to Chaos, and the skeletal backend is never reached. This has not
been checked in PIE ([Left open](#left-open)).

**Units differ by backend.** The skeletal backend reproduces the differential drive's original
Chaos path exactly: a torque command is scaled by 100 and applied as an acceleration change
(`bAccelChange`), not as N·m, so the tuned chair drives as it did. On MuJoCo the same command is
N·m. Motor parameters tuned on one need retuning on the other.

## Commanding a motor: torque, position or speed

`SetMotorCommand(Id, v)` means whatever the motor's type says: N·m for a Torque actuator, a target
angle or length for a Position one, a target rate for a Velocity one. It is the raw route; a
controller using it has to know which kind it is talking to.

`SetMotorVelocityCommand(Id, radPerSec)` is the route a **drive** controller uses. It expresses a
wheel speed and lets the base work out how to get it: passed straight to a Velocity actuator, or
closed as a PI loop over `GetMotorVelocity` on a Torque one, with the row's gains or the base's
defaults (on MuJoCo at the physics rate, and as a stiff velocity servo where `StiffDamping` is
set). The target is held until changed; `ClearMotorVelocityCommand`, `ReleaseMotor` or a direct
`SetMotorCommand` on the same motor drop it, so the loop never fights another writer.

The distinction is not cosmetic. A wheel rate written into a Torque actuator is applied as N·m: a
holonomic base did this and turned its wheels at a small fraction of the commanded rate, which
looked like bad traction rather than a unit error. `SetDefaultVelocityGains` and `GetPeakVelocityError` exist
so the loop can be tuned against a running robot.

Further layers, all on the base because every motor writer already passes through it:

- **Position profiles.** With `MaxVelocity` or `MaxAcceleration` set, every position command is
  eased toward its target, so a servo stiff enough to follow anything still moves no faster than
  the actuator it stands for. Reads are the joint's, not the eased command; `GetMotorCommand`
  returns the target last given.
- **Command offset layer.** One object per robot (the level assist) may claim Position motors
  (`ClaimCommandOffsetLayer`) and add an offset to what every other writer commands (the
  baseline); the motor is told `clamp(baseline + offset)` once a frame. The other writers stay
  unaware of it.
- **Brakes.** `SetMotorBrake` closes a wheel's brake where the backend has one (MuJoCo, rated by
  `BrakeTorque`; Chaos parking brakes held by `ChaosParkingBrake*` stiffness), so a stopped robot
  rests and holds on slopes.
- **The stops.** `TriggerEmergencyStop`, `ResetEmergencyStop`, `SimulatePowerLoss`,
  `RestorePower`, `GetStopState` and `GetStopStatus`, configured by `StopSettings` and each
  motor's brake fields; the control surface publishes them as `safety.*`.

## The RAMMP Gen1 lifts through the base

`URammpGen1ControllerComponent` (the chair's rate-limited lift targets:
`SetAngularMotorTarget(Constraint, Degrees)`, `SetLinearMotorTarget(Constraint, Cm)` and the
getters) routes through the robot base when the owner has one with a backend (`bUseRobotBase`,
default on). Each entry maps to the registry motor whose `ChaosName` is its constraint, or to an
explicit `MotorId`; the interpolated target becomes a `SetMotorCommand` (radians or cm) and the
getters read the base. The same API therefore drives the Chaos chair's constraint drives and the
MuJoCo Gen1 pawn's position actuators. An entry the registry does not list keeps driving its
constraint directly. A lift controller that does not route through the base (`bUseRobotBase` off)
would fight the base over a drive target, so the skeletal backend disables that controller's entry
on the first base command to its constraint.

## Turn mixing and joint signs

`URammsDifferentialDriveLibrary::JoystickToDifferentialDrive` used to mix
`Left = throttle - steering`, the opposite of its own comment, so joystick X = +1 slowed the left
wheel and every honestly named robot turned left. The chair Blueprint had compensated by swapping
its wheel bones (`LeftWheelBoneName = drive_wheel_r`, although `drive_wheel_l` sits at component
Y = -30 cm, the Unreal left). Both were fixed together in rammp-org/ramms-core#22: the mixing is
`Left = throttle + steering` (and the over-speed turn damping opposes the turn accordingly), and
the chair's bone names and `ChaosName`s are the honest ones. The chair still turns right on X = +1,
and the MuJoCo bases do too. The kinematics helpers and the odometry use the same sense: a
positive angular velocity or heading change is clockwise (Unreal yaw increasing), so
`GetOdometry().Orientation.Yaw` tracks the actor's yaw.

On MuJoCo the other sign lives per joint, in the registry's `Direction`: a drive-wheel hinge
authored about -Y rolls backwards for a positive ctrl, so its row carries `Direction = -1` and
forward is forward. Builder scripts derive it from the joint axis rather than leaving it to be
found live.

## URLab coexistence

When the base drives a URLab articulation it selects the articulation's internal control slot
(`ControlSource = 1`), so the ZMQ bridge's network slot (port 5559) is not applied to `d->ctrl`.
Drive a robot from Unreal through the base or from the bridge, not both.

An enabled `UMjArticulationController` (an arm's end-effector IK) on the same articulation used to
take `AMjArticulation::ApplyControls` over: it ran and returned, so on a composed base-and-arm
model the arm's IK silenced the base's wheels and lifts. rammp-org/UnrealRoboticsLab#8 (2026-11-01)
writes the staged controls first and lets the controller overwrite only the actuators it drives;
the base's motors keep their commands under it.

## What landed

| Item | Where | PR |
|---|---|---|
| Base component, motor registry, backend interface, Chaos skeletal backend, turn-sign fix | ramms-core | rammp-org/ramms-core#22 |
| MuJoCo backend | ramms-mujoco-support | rammp-org/ramms-mujoco-support#3 |
| `ReleaseMotor`: park an actuator a consumer lets go of | ramms-mujoco-support | rammp-org/ramms-mujoco-support#4 |
| First pawns on the base, the chair's `RobotBase` and `DT_RammpGen1_ChaosMotors` | ramms-sim | rammp-org/ramms-sim#42 |
| `SetMotorVelocityCommand`; robots driven through the control surface | ramms-core | rammp-org/ramms-core#25 |
| Wheel speed loops at the physics rate | ramms-mujoco-support | rammp-org/ramms-mujoco-support#7 |
| Chaos parking brake: a stopped robot rests and holds on slopes | ramms-core | rammp-org/ramms-core#35 |
| Chaos articulation backend; `Backend = Chaos` selects it | ramms-mujoco-support, ramms-core | rammp-org/ramms-mujoco-support#9, #10, #11; rammp-org/ramms-core#40 |
| Position motion profiles (`MaxVelocity`, `MaxAcceleration`) | ramms-core, ramms-mujoco-support | rammp-org/ramms-core#39, #41; rammp-org/ramms-mujoco-support#12 |
| Per-level physics engine (`ARammsPhysicsSettings`) | ramms-mujoco-support | rammp-org/ramms-mujoco-support#18 |
| Wheel brakes (`SetMotorBrake`, `BrakeTorque`) | ramms-core, ramms-mujoco-support | rammp-org/ramms-core#45; rammp-org/ramms-mujoco-support#14 |
| Staged controls written before the articulation controller | URLab fork | rammp-org/UnrealRoboticsLab#8 |
| Stiff wheel drives, servo feedforward, motor effort readback, per-direction torque limits | ramms-mujoco-support | rammp-org/ramms-mujoco-support#21 |
| Command offset layer (for the level assist) | ramms-core | rammp-org/ramms-core#69 |
| The robot's stops, brakes per motor, noslip while braked | ramms-core, ramms-mujoco-support | rammp-org/ramms-core#70; rammp-org/ramms-mujoco-support#26, #27 |

## Left open

- The Chaos skeletal backend is marked deprecated in the code (`RammsRobotBaseComponent.cpp`, the
  backend resolution) in favour of the Chaos articulation backend, but the Chaos chair
  (`BP_RammpGen1_Ramms`) still runs on it. Moving the chair onto the articulation backend is
  Phase 4 of the [Chaos physics backend plan](chaos_physics_backend_plan.md#plan-what-is-left).
- `BP_RammpGen1_Mujoco` with `Backend = Chaos` most likely drives its child arm instead of the
  chair (see [The three backends](#the-three-backends)): to check in PIE, then fix (for example by
  letting a robot name the articulation it drives).
- Motors on `PhysicsConstraintComponent`s between separate parts (a robot built from parts, see
  [Robot pawns and game modes](robot_pawn.md#building-a-robot-from-parts)) need a
  constraint-component backend; none exists.
- Raw `motor.<id>` controls are routed per surface, not per contributing robot base
  (rammp-org/ramms-core#28).
