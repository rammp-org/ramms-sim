# Holonomic drive and the position pad: design record

**Status (2026-12-09): built.** The holonomic drive landed on 2026-09-22 (rammp-org/ramms-core#25,
rammp-org/ramms-sim#55) and the position pad on 2026-09-26 (rammp-org/ramms-control#1,
rammp-org/ramms-core#27, rammp-org/ramms-ui#38). Driving, switching drive modes and using the pad
are described in [Controls and input](controls.md). This page records how the two were designed
and why. The lift-drive robot they were built for is private (RAMMP Gen2, in the optional
`RammsPrivateAssets` plugin); its geometry, tuning and measurements are kept with those assets.

## 1. The holonomic drive controller

`URammsHolonomicDriveController` (RammsCore) drives a base whose omni wheels can push in more than
one direction, so it can move sideways as well as forward and turn. Like the 5-bar controller it
holds only kinematic configuration and commands motors by id through the sibling
`URammsRobotBaseComponent`, which owns the physics backend; nothing in it is MuJoCo- or
Newton-specific.

### Kinematics (any omni-wheel base)

Frame: chassis-relative, X forward, Y to the robot's right (Unreal's sense, as `FRammsDriveMotion`
uses); a positive yaw rate turns right, towards +Y. Wheel *i* sits at `(xi, yi)` and rolls along the
unit direction `di = (cos θi, sin θi)`, with θ measured from forward towards +Y. The roll direction is
the heading the wheel drives its contact point along, perpendicular to its spin axis in the ground
plane: for a spin axis `(ax, ay, 0)` it is `(ay, -ax)`. Reading a model gives the axis, not the
direction, which is why the spec asks for the direction.

The wheel's ground speed is the body velocity at its contact point, projected onto the direction it
can push:

```
v_i = di . (v + ω × r_i)
    = dix*vx + diy*vy + ω*(xi*diy - yi*dix)
```

and its rate is `v_i / WheelRadiusCm`, in rad/s, negated when `bInvert` says the motor's positive
command spins the wheel backwards (`SolveWheelRatesFor` in `RammsHolonomicDriveController.cpp`).
Each rate is a projection, so the solver needs no inverse and works for any number of wheels; the
layout only has to make the three columns independent for every body twist to be reachable, and
extra wheels add redundancy.

The rates go to the base as `URammsRobotBaseComponent::SetMotorVelocityCommand`, not
`SetMotorCommand`. Omni wheels are often torque actuators, and a rate written as a motor command
into a torque actuator is applied as newton-metres; the base closes a velocity loop over
`GetMotorVelocity` for exactly this case (see [Robot base component: design](base_component_controls.md)).

The command is `SetDriveCommand(FVector ForwardStrafeYaw)`, each component -1..1, scaled by
`MaxLinearSpeedCmPerSecond` (default 60) and `MaxYawRateDegPerSecond` (default 90). The wheels and
scales are an `FRammsHolonomicDriveSpec` (a DataTable row through `KinematicTable` / `DriveRow`, or
the inline `Drive`), one `FRammsOmniWheelSpec` per wheel: `MotorId`, `Position` (cm),
`RollDirectionDeg`, `bInvert`.

### Wheel positions are authored, not read from the MJCF

In the robot's MJCF each wheel body nests inside its leg, so its `pos` attribute is relative to that
parent, not to the chassis, and cannot be used as a chassis offset. The positions are authored in the
spec. (Deriving them at runtime from component transforms would also work; it was not needed.)

The frames are the other trap: the MJCF's spin axes are in MuJoCo's Y-left frame and the spec in
Unreal's Y-right frame, so a mirrored strafe is the likeliest mistake. The PIE check
`Scripts/pie_tests/drive/test_holonomic_drive.py` therefore tests the kinematics (which wheel rates a
twist produces, with nothing touching the ground) separately from the motion.

### The wheel radius

`WheelRadiusCm` is the rolling radius: the height of the wheel's axle above the ground it rests on,
not a nominal wheel size. Nothing can check it. A wrong value scales every wheel rate, the velocity
loop tracks the wrong target perfectly, and the robot simply moves at the wrong speed. The default
(7.5 cm) is a placeholder; measure it per robot.

### Controls

| Id | Kind | Notes |
|---|---|---|
| `drive.forward` | Continuous, -1..1 | paired with `drive.strafe`: one joystick |
| `drive.strafe` | Continuous, -1..1 | positive to the robot's right |
| `drive.turn` | Continuous, -1..1 | its own axis (a twist); positive turns right |

`drive.forward` and `drive.turn` are the ids the differential drive uses, so input sources need no
change; `drive.strafe` is in the shared vocabulary (`RammsControlIds.h`). An input map's `Stick`
binding sends a stick's X to whatever the surface pairs with `drive.forward`: turn on a differential
drive, strafe here.

### How it fits the drive-mode selector

A robot that can stand on either its drive wheels or its omni wheels carries both a differential and
a holonomic drive, and `URammsDriveModeSelector` keeps exactly one live (user-facing detail in
[Controls and input](controls.md)). The holonomic controller is one `IRammsDriveMode`, id
`holonomic`:

- **Only while active** does it advertise its drive controls and claim its wheels; standing down, it
  claims nothing, so its wheels show up as raw `motor.<id>` axes where the surface offers them (only
  in the low-level mode, `URammsLowLevelDriveMode`, on a robot that has one).
- **Its stance** is `LiftedStance` (`FRammsDriveStance`): the pose that puts the omni wheels on the
  ground and the drive wheels clear. Which motors that takes, and their targets, are the robot's
  geometry, so they are authored on its Blueprint rather than in the controller. The selector moves
  the linkages to it when the mode is selected.
- **Changing modes on the move** (rammp-org/ramms-core#31). It can carry any planar motion, so it
  keeps the default `GetCarriableMotion`. The differential drive cannot carry sideways motion, so on a
  switch to it the holonomic mode first takes that part off (`BeginHandOver`), at
  `HandOverAcceleration` (60 cm/s²) and `HandOverYawAcceleration` (90 deg/s²). Coming in, it is handed
  the measured motion (`SeedMotion`) and drives nothing while its own wheels are still going down
  (`HoldForStance`).
- **Holding still** (`bHoldWhenIdle`): with no command it ramps the body to rest at the hand-over
  rates and holds each wheel's speed loop at the angle it stopped at, then closes the wheels' brakes
  where the backend has them (rammp-org/ramms-core#45, CVar `ramms.Drive.HoldBrakes`).
  `HoldsRobotStill()` is false, because across a slope the omni rollers can still creep, so a curb
  crossing does not hand the robot back to this mode.
- **Stops**: it is an `IRammsStopParticipant`. The normal stop ramps at `StopDeceleration` /
  `StopYawDeceleration` (0 means the hand-over rates); the emergency stop and the simulated power
  loss are the robot base's (RammsCore README).

## 2. Traction: the lesson from the omni wheels

**Friction was not the first blocker.** Three faults stopped the base, and each one looked like
poor traction from outside: wheel rates written into torque actuators, the keyboard teleop
re-asserting zero on the drive axes every frame over any other command, and a wrong wheel radius.
Every friction sweep run before those were fixed measured noise. The PIE check now reports three
things rather than one (the chassis displacement, the wheels' speed against the command, and the
fraction of the rolling that reached the ground): speed far below the command is the controller or
the loop; speed on target with the base still is traction.

**A wheel modelled as a cylinder cannot strafe well.** An omni wheel grips along its roll direction
and slides along its axle. MuJoCo's per-geom friction has one slide coefficient, isotropic in the
contact's tangent plane, so it cannot say that. Contact pairs can: `pair` friction has five
components, `tangent1, tangent2, spin, roll1, roll2`, and the two tangential ones may differ. But the
contact frame keeps a tangent only when the collision routine supplies one, and `mjc_PlaneCapsule` is
the only routine that does; cylinder, box, sphere, convex-mesh and GJK contacts fall back to a world
axis, so a pair on a cylinder wheel would grip along a direction fixed in the world, wrong as soon as
the robot turns. Capsule wheels are no substitute: the hemispherical caps make a thin wheel a wide
blob at hub height. Capsule proxies with per-pair friction were therefore dropped.

**So the rollers were modelled** as free-spinning bodies around each wheel (in the private robot
model, 2026-09-24). With the mechanism present, ordinary isotropic friction is correct and there is
no fake coefficient to tune; the roller model strafes. On a pawn whose wheels are still plain
cylinders a weak strafe is the known limitation, not a regression.

Things worth knowing when tuning such contacts in MuJoCo:

- With equal geom `priority`, each friction component of a contact is the larger of the two geoms',
  so lowering a wheel's friction below the floor's changes nothing; a geom with the higher priority
  governs instead.
- A contact's `solref` / `solimp` are a mix of its two geoms' values (weighted by `solmix`) unless one
  geom has the higher priority, in which case that geom's apply.
- `impratio` (the friction cone's stiffness against the normal's) acts on elliptic cones only.
- Braked on a cross slope, roller contacts sliding along the hubs' roll lines showed as creep (MuJoCo's
  soft contacts, which a rubber roller does not have); stiffer, prioritised roller contacts and a
  higher `impratio` on the levels cut it to a small fraction (rammp-org/ramms-sim#109). Making them
  stiffer still made the robot slide more, not less.

Friction and contact settings on the `MjGeom` components are URLab beta properties (`TOptional`,
unset by default, so a geom inherits its class), and overrides belong on the geoms via a script, so
that a re-import does not silently revert them.

## 3. The position pad for a 5-bar

A 5-bar linkage's rate joystick (`linkage.<name>.jog_up` / `.jog_forward`) commands a delta and never
has to say where the endpoint is. A pad is the other half: it shows **where the endpoint is** inside
the region it can reach, and moves it by pointing.

The obstacle is that the reachable set is a curved region whose fore/aft width changes strongly with
height. The pair's two Ranges together describe a box that is mostly out of reach, and each Range on
its own is the extent, not the slice available at the other axis's value. A pad needs the region
itself.

**Chosen: a sampled outline** that the contributor computes and publishes with the axis pair; the
widget draws it with a live dot. It needs no new control kind and no sink change, because the existing
paired Position axes carry the values. (Also considered: a region the widget queries point by point,
which needs a 2-D query in the sink and more traffic; and a real 2-D control kind, the cleanest model
and the largest change, since every sink signature is `(FName, float)`.)

As built:

- **`FRammsControlAxis::RegionOutline`** (RammsControl): points as (horizontal, vertical) in the
  pair's own units, traced in order and closed implicitly, carried by the pair's vertical axis (the
  lower `Order`). Empty means none was published and the pair is the rectangle its Ranges describe.
- **`URamms5BarLinkageController`** publishes it on `linkage.<name>.height`, paired with
  `linkage.<name>.translation`. It scans rows of height at `RegionScanStep` inside
  `HeightScanLimits` / `TranslationScanLimits`, first narrowed to the box both arms' outer reach
  share, solves the IK (motor ranges included) along each row, and records the near and far reachable
  fore/aft values. The outline runs up the near edge and back down the far one, and is cached. With
  fewer than two reachable rows it publishes none.
- **`linkage.<name>.reset`**: an Action that sends the endpoint back to its rest pose
  (`RestEndpoint`), the one command a pad cannot express by pointing. It is offered only when the
  rest pose is reachable and the linkage has a base.
- **`URammsSurfacePositionPad`** (RammsUI): the polygon, a dot for the live readback, and a ring for
  the held target until the readback is within `ArrivedTolerance`. Pointing commands both axes
  (`Source = Touch`). A point outside the region goes to the closest reachable point **at the same
  height**, not the nearest boundary point: where the region narrows above its widest row the nearest
  boundary point stays at the shoulder, so a drag upward would slide sideways and never climb.
  `RegionInset` keeps commanded points just inside the outline, because the outline's straight chords
  can lie outside the curved boundary, and a point there would have one axis refused and the other
  accepted. With no region it falls back to the rectangle.
- `URammsControlSurfacePanel` renders a pad for every paired Position pair, in both HUD looks. The
  seat mechanism (`URammsSeatMechanismController`) publishes a region for its own pair the same way.

## What landed

| Item | Where | PR |
|---|---|---|
| `URammsHolonomicDriveController`, `FRammsHolonomicDriveSpec`, `URammsDriveModeSelector`, `URammsLowLevelDriveMode` | RammsCore | rammp-org/ramms-core#25 |
| Shared ids `drive.strafe`, `drive.mode` and the linkage ids (`RammsControlIds.h`); the Enum kind | RammsControl | rammp-org/ramms-ui#37 |
| PIE checks `Scripts/pie_tests/drive/test_holonomic_drive.py`, `test_drive_modes.py` | ramms-sim | rammp-org/ramms-sim#55 |
| `RegionOutline` on paired controls | RammsControl | rammp-org/ramms-control#1 |
| The 5-bar's region and `linkage.<name>.reset` | RammsCore | rammp-org/ramms-core#27 |
| `URammsSurfacePositionPad` | RammsUI | rammp-org/ramms-ui#38 |
| Mode changes on the move | RammsCore | rammp-org/ramms-core#31 |
| Holding still on the wheels' brakes | RammsCore | rammp-org/ramms-core#45 |
| Stiff roller contacts (private model) | RammsPrivateAssets | rammp-org/ramms-sim#109 |
| Motion legs timed on the simulation clock | ramms-sim | rammp-org/ramms-sim#129 |

## Left open

- `RammsControlIds.h` on ramms-control's main documents `Drive::Turn` and `Drive::Strafe` as "Left
  positive"; the code and tests use right-positive for both (`RammsHolonomicDriveController.h`,
  `RammsDriveMotion.h`, `RammsDriveHandOverTests.cpp`). The fix is open as rammp-org/ramms-control#6.
- RammsAccess intents carry no strafe, so an access device cannot drive sideways (see
  [UI panels and input](ui_input_refactor_plan.md#left-open)).
