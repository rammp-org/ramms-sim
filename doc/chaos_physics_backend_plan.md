# Chaos as a physics backend for MuJoCo-described robots and objects

**Status (2026-12-09): Phases 1 and 2 are built, and the engine is chosen per level. Phases 3 to 5 are open.**

What landed, 2026-10-28 to 2026-11-15 (the [What landed](#what-landed) table has the PRs):
- A URLab articulation (a robot or an articulated SimReady object) runs on Chaos through RammsMujocoSupport's `URammsChaosArticulationComponent`.
- The robot's own controllers drive it there through `FRammsChaosArticulationBackend`.
- An `ARammsPhysicsSettings` actor picks the engine for a whole level.

Open:
- the grasp assist and the arm tuning (Phase 3);
- RAMMP Gen1 from its MJCF on Chaos as the default robot (Phase 4);
- mirroring Chaos state into URLab (Phase 5);
- Chaos versions of the backend features MuJoCo gained after 2026-10-28 ([Engine support](#engine-support)).

The living reference is the [RammsMujocoSupport README](https://github.com/rammp-org/ramms-mujoco-support#running-an-articulation-on-chaos). This page keeps the study, the decisions and the measurements; the tables per run are in `Scripts/pie_tests/chaos_articulation/README.md`, and the spike is in `Scripts/chaos_spike/`.

The question was whether the robots and articulated objects RAMMS describes in MJCF (through URLab) can
also run on Chaos, so users choose the engine that fits their application and their content. Matching
MuJoCo exactly is not the goal. The goal is one robot or object definition that runs on either engine:
- RAMMS' controllers, sensors and UI work unchanged.
- On Chaos, the robot or object interacts natively with the user's existing Chaos content.

## Decisions (2026-10-28)

1. **Priority on Chaos:**
   1. base and seat motions (stance changes, lift, tilt, driving) and SimReady articulated objects
   2. grasping
   3. the arm

   *Outcome:* the first group is built (Phases 1 and 2); grasping and the arm are Phase 3.
2. **Grasping on Chaos uses a grasp assist.** Chaos grasping serves teleop and data collection, not
   controller development or high-fidelity manipulation, so a clearly labelled assist is the right tool.
   *Outcome:* not built yet.
3. **Two-way coupling between engines** (a MuJoCo robot with Chaos-only props) is a future item.
4. **The hand-authored skeletal `BP_RammpGen1_Ramms` is deprecated** once RAMMP Gen1 built from its MJCF
   covers it on Chaos: first it stops being the default, then it is removed. *Outcome:* not yet. The chair
   is still the default pawn of `BP_RammpGen1GameMode`, and it was tuned again on 2026-11-05
   (rammp-org/ramms-sim#134: velocity control, rear caster friction).
5. **One robot authoring pipeline: USD / MJCF** (2026-10-28, after Phase 2).
   - Every robot is a URLab articulation, and `Backend = Chaos` on its base component runs that articulation on Chaos.
   - RAMMP Gen1 (then called the MeBot) gets an MJCF; the skeletal backend stays only until then.

   *Outcome:* `Backend = Chaos` is built (rammp-org/ramms-core#40, rammp-org/ramms-mujoco-support#11). RAMMP Gen1's MJCF exists: `mujoco/rammp_gen1` (rammp-org/ramms-sim#113), with the MuJoCo pawn `BP_RammpGen1PoweredFront_Ramms`. It has not been run on Chaos yet (Phase 4).

## Short answer (the spike, 2026-10-28)

**Feasible.** Every model below was built in Chaos from its compiled MJCF with no hand authoring. The
results, compared with MuJoCo on the same commands:

| model | what the spike ran | Chaos against MuJoCo |
|---|---|---|
| Lift-drive base (RAMMP Gen2, private): a linkage base with closed loops | settle, stance changes, then drive on equal wheel torques | measured; the results are in the private plugin's README |
| SimReady refrigerator: 2 hinged doors, 3 drawers | push every joint open for 0.5 s, then coast | Doors and drawers swing and slide within their ranges. Joint damping is not applied yet (gotcha 7), so drawers run to their stops |
| SimReady microwave: door, turntable, roller ring, sprung button | same | Door stops at its limit; the turntable spins freely; the button's spring is not applied yet (gotcha 7) |
| Kinova Gen3 + Robotiq 2F-85: 15 hinges, tendon gripper with 2 loops | joint-space moves, then a grasp-and-tip | **Arm:** 0.01–0.08 rad RMS, over two runs. **Gripper:** closes, loops hold to under 0.04 mm. **Grasp:** held in MuJoCo (1.6 mm slip), dropped by Chaos in 4 of 4 runs |

**What works:** loop closure, servo stances, wheel driving, hinge and slide joints, and arm tracking.

**What needs work:** a few rules the builder has to apply (the gotchas below); passive joint damping
and springs; and grasping. Grasping gets an assist rather than fidelity work.

## Physics paths (2026-12-09)

| Path | Body | Actuation backend | Used by |
|---|---|---|---|
| Skeletal Chaos | one skeletal mesh simulating a hand-authored physics asset; the URDF importer (`Plugins/RammsCore/Content/Python/urdf/`) writes its limits, masses and inertia | `FRammsChaosActuationBackend` (RammsCore) | `BP_RammpGen1_Ramms`, the RAMMP Gen1 chair: the default pawn of `BP_RammpGen1GameMode` |
| Skeletal Chaos base, MuJoCo arm | the same chair, with the Gen3 + 2F-85 as a URLab articulation on its mount | meant to be `FRammsChaosActuationBackend` for the base (`Backend = Chaos`), but by a reading of the code the Chaos articulation backend takes the child arm instead ([Robot base component](base_component_controls.md#the-three-backends)); the arm through `URammsMjEndEffectorController` | `BP_RammpGen1_Mujoco` |
| URLab articulation on MuJoCo | the MJCF, compiled and stepped by URLab | `FRammsMujocoActuationBackend` (RammsMujocoSupport) | `BP_RammpGen1PoweredFront_Ramms` (RAMMP Gen1 from `mujoco/rammp_gen1`), the RAMMP Gen2 pawns (private), the Gen3, the SimReady objects |
| URLab articulation on Chaos | Chaos bodies and constraints built from the compiled `mjModel` by `URammsChaosArticulationComponent` | `FRammsChaosArticulationBackend` (RammsMujocoSupport) | any articulation above, on a Chaos level or with `Backend = Chaos`. Measured with the SimReady objects, the Gen3 and the lift-drive base; not yet run with RAMMP Gen1 |

[Robot pawns and game modes](robot_pawn.md) describes the pawn classes. On the skeletal chair, the arm's and gripper's link
masses are set by hand to the MJCF's, so the Chaos and MuJoCo arms agree.

**The three gaps are the skeletal backend's.** `FRammsChaosActuationBackend`:
- applies a torque command ×100 as an acceleration change (`bAccelChange`), not as N·m, so the tuned chair drives as it always has;
- ignores Velocity motors (with a one-time warning);
- knows only a skeletal mesh's physics-asset bones and constraints.

`FRammsChaosArticulationBackend` has none of these gaps: its torques are N·m at the physics rate, it has `SetVelocityDrive`, and it drives the MJCF's joints. The skeletal backend, and its fallback in `URammsRobotBaseComponent::EnsureBackend`, go with the chair (Phase 4).

**URLab's model is a component tree.** Each MJCF element is a `UMjNodeComponent`. Compiling it produces
`mjModel`, with every default resolved and every body's mass, inertia, convex mesh, joint axis, actuator
gain and keyframe worked out.

**URLab already supports other solvers.** `UMjPhysicsEngine::CustomStepHandler` replaces `mj_step`, and
RammsNewtonPhysics uses it. The `Puppet` step mode takes pushed state rather than stepping. After either one,
`mj_forward` keeps URLab's sensors, recording and bridge consistent.

## Engine support

Which robot features work on which path, 2026-12-09. "Not run" means the code path exists but nobody has
checked it on that engine.

| Feature | URLab articulation on MuJoCo | URLab articulation on Chaos | Skeletal Chaos chair |
|---|---|---|---|
| Curb crossing (`URammsRammpGen1CurbController`, `URammsCurbNegotiationController`) | yes: RAMMP Gen1 on the public curb maps, and Gen2 | not run. Where the backend cannot report ground support, the controllers fall back to geometric checks (for example `URammsRammpGen1CurbController::DriveWheelsLoaded`) | not fitted |
| The stops: normal, emergency, simulated power loss | yes, held in the backend every physics step (`SetMotorStops`), with MuJoCo's noslip pass while the stop brakes are closed | not run. The backend has no `SetMotorStops`, so the robot base carries a stop out with `SetCommand`, `SetMotorBrake` and `ReleaseMotor` once a tick | yes, through the same fallback; checked by `Scripts/pie_tests/base_component/chaos_safety.py` |
| Level assist (`URammsLevelAssistComponent`) | yes: RAMMP Gen1 and Gen2 | not run; it reads ground support for the legs' loads where the backend has it | not fitted |
| Velocity servo (`SetMotorVelocityServo`: the drive's speed loop at the physics rate) | yes | no. `SetMotorVelocityCommand` uses `SetVelocityDrive`: on a single-joint wheel, the joint's implicit velocity drive with its integral updated once a game frame; only a tendon or reversed motor runs the whole loop in the physics-rate callback | no: the loop closes once a game tick (the chair's differential drive runs velocity control at Kp 3 / Ki 6) |
| Ground support (`GetGroundSupport`: per-wheel loads, mass and centre of mass) | yes | no | no |
| Brakes (`SetMotorBrake`) | yes, rated by the motor's `BrakeTorque` | yes: the joint constraint holds the joint, up to the motor's torque | yes |
| Physics IMU (`URammsPhysicsImuSubsystem`) | yes: MuJoCo body state every step | yes: the Chaos body that carries the URLab body | yes: Chaos rigid-body state every step |
| URLab sensors, recording, ZMQ bridge | yes | no: a Chaos level removes the `AAMjManager` (Phase 5) | n/a |

The backend features MuJoCo has and Chaos does not, in full: the velocity servo, the stops held at the
physics rate, per-direction torque limits, physics-rate position profiles, ground support, motor effort
readback (`GetMotorEffort`), brake load, the leg follow of a wheel's speed loop and `GetTransformTime`.
Each needs a Chaos version, or a documented "MuJoCo only", before a robot that uses it is run on Chaos.

## What Chaos offers (UE 5.8, from the engine headers)

- **Rigid bodies with maximal-coordinate joints.** There is no reduced-coordinate articulation solver.
- **Joint settings:**
  - per-axis limits, including soft limits
  - linear and angular position and velocity drives with a max force, in force or acceleration mode
  - projection, shock propagation, mass conditioning and a linear joint solver
    (`PBDJointConstraintTypes.h`)
- **Project settings:** async physics at a fixed 10 ms step, 16 position and 8 velocity iterations,
  enhanced determinism.
- **Plugins that might be useful later:**
  - Physics Control (1.0)
  - ImmediatePhysics (a private Chaos simulation you step yourself)
  - Control Rig Physics (beta)
  - Chaos Rigid Asset (experimental)

## Options

| | A. Chaos bodies in the world, built from the compiled model *(chosen)* | B. Chaos stepper behind URLab (like Newton) | C. Offline export to skeletal mesh + physics asset |
|---|---|---|---|
| How | At BeginPlay, a component builds Chaos bodies and constraints from `mjModel` in the world's physics scene and moves URLab's visuals onto them | `CustomStepHandler` steps an ImmediatePhysics simulation at the MJCF timestep | An editor tool writes a skinned mesh and physics asset from the MJCF |
| Interacts with the user's Chaos content | **Yes**: same scene | No | Yes |
| URLab sensors, bridge, recording | Through a puppet-style state push (Phase 5) | Free | No |
| One source of truth | Yes | Yes | No: a generated copy |

## Mapping MJCF to Chaos (the spike's design)

The mapping as designed for the spike. The builder's mapping is in the
[RammsMujocoSupport README](https://github.com/rammp-org/ramms-mujoco-support#running-an-articulation-on-chaos).

| MJCF (compiled) | Chaos | Notes |
|---|---|---|
| body with a joint, or free | simulated body | mass from `body_mass` |
| body with no joint | welded to its parent | |
| moving body with no collision geom | a small body at its centre of mass | the microwave's roller ring |
| geom sphere / capsule / box | sphere / capsule / box element | exact |
| geom mesh | convex element | MuJoCo collides meshes as their convex hull. Pass MuJoCo's hull through; the spike re-hulled with V-HACD at 32 vertices, which is looser |
| geom cylinder | convex polygon | no Chaos cylinder. The spike's coarse 16-sided wheels set a chassis low; use more sides |
| hinge | constraint: X axis = joint axis (pseudovector: (−x, y, −z) in Unreal's frame), twist free or limited, swing locked | asymmetric `range`: `AngularRotationOffset` at mid-range, with targets less mid-range |
| slide | linear X along the axis (a true vector: (x, −y, z)), the rest locked | asymmetric `range`: build the body at mid-range, then move it back once the constraint has initialised (gotcha 6) |
| `damping`, `stiffness`/`springref`, `frictionloss` | physics-rate forces in the backend | constraint drives did not apply them (gotcha 7) |
| `armature` | none | add to the child's inertia if needed |
| `<position>` / `<general>` servo | position + velocity drive, force mode | stiffness = kp·10⁴, damping = kv·10⁴; max force needs calibrating (gotcha 5) |
| `<motor>` | equal and opposite torques on child and parent, at the physics rate | the spike applied them on the game thread |
| fixed tendon | per-joint drives with coefficient-scaled gains | |
| spatial tendon, `joint` equality, `polycoef` | backend-computed, or dropped | |
| `connect` | point constraint (angular free) | loops held to under 0.04 mm on the gripper |
| `weld` | locked constraint, or a kinematic target for mocap welds | |
| contype / conaffinity / exclude / parent filter | self-collision rules | required (gotcha 1) |
| friction | physical material | MuJoCo takes the max of the pair (or the geom with priority); Chaos averages by default |
| torsional / rolling friction, `solref`/`solimp` | none | Chaos limits and contacts are hard: doors stop at their limit, while MuJoCo's soft limits bounce them back |
| keyframes | stance presets | a robot's named stances |

## The spike

`Scripts/chaos_spike/`:
- `mjcf_chaos_export.py` compiles an MJCF with MuJoCo and writes, in Unreal's frame:
  - bodies with their collision hulls
  - joints
  - actuators (servos, motors, tendon couplings)
  - connects
  - keyframes
- `build_chaos_proto.py` builds that in a scratch level: a hull mesh and actor per body, a constraint
  per joint and connect, and drives.
- `chaos_pie.py` runs one of `traj.py`'s schedules in PIE (`arm`, `grasp`, `base` or `object`) and
  measures every joint from body poses.
- `mj_run.py` runs the same schedule in MuJoCo.

The `base` schedule ramps the lift-drive base's servo controls between its MJCF keyframes, then drives it;
its results are in the private plugin's README.

### Arm (Gen3 + 2F-85)

![Chaos and MuJoCo following the same joint targets](images/chaos_backend/chaos_vs_mujoco_tracking.png)

| joint | RMS vs MuJoCo, run 1 / run 2 | at 6 s, Chaos (run 1) | at 6 s, MuJoCo |
|---|---|---|---|
| joint_1 | 0.025 / 0.011 | 0.589 | 0.600 |
| joint_2 | 0.069 / 0.014 | 0.901 | 0.911 |
| joint_4 | 0.058 / 0.044 | 1.550 | 1.603 |
| joint_6 | 0.084 / 0.064 | 0.515 | 0.600 |
| joint_7 | 0.030 / 0.023 | 0.847 | 0.800 |

(radians)

The gains are MuJoCo's, copied 1:1, and Chaos runs at 100 Hz against MuJoCo's 500 Hz. Runs vary
because the spike sets targets and reads angles on the game thread against async physics. The
remaining 0.05–0.09 rad steady-state offsets on joints 4 and 6 were the first tuning item. Phase 2's
solver settings cut the shoulder's gravity sag ([below](#phase-2-robots-through-their-own-controllers));
the tracking offsets have not been measured again.

**Gripper.** It closes, and its loops hold. Its passive second degree of freedom lands on either branch
from run to run: in run 2 the left finger matched MuJoCo's closed pose and the right one did not.

**Grasp.** MuJoCo holds the box. Chaos dropped it in 4 of 4 runs. Per decision 2, Chaos grasping gets an
assist rather than this fidelity work.

### Objects (SimReady refrigerator and microwave)

Each joint is pushed open for 0.5 s with a generalized force scaled to its moving body's mass:

- **Fridge doors:** reach their 2.09 rad stop in both engines. MuJoCo's soft limit bounces them back
  to 1.57 rad.
- **Freezer drawer:** 0.37 m at 1 s against MuJoCo's 0.40 m.
- **Crisper drawers:** run to their 0.30 m stop in Chaos, against 0.17 m (damped) in MuJoCo.
- **Microwave turntable and roller ring:** spin faster in Chaos.
- **Microwave release button:** does not spring back in Chaos.

The last three all come from the same missing passive damping and stiffness (gotcha 7).

### Gotchas: each one is a rule for the builder

The builder applies gotchas 1–4, 6 and 7 as rules. Phase 2 found gotcha 5's cause. Gotcha 8 is up to the
level.

1. **Self-collision has to follow MuJoCo's rules.** With every part colliding, the arm came apart before
   the run started; the spike's looser hulls most likely overlapped at `qpos0`. Apply MuJoCo's
   parent/child filter, `<exclude>`s and contype/conaffinity. The spike makes the parts ignore one
   another, as `bApplySelfCollisionChannel` does.
2. **A drive target does not wake a sleeping body.** Wake on every command, or keep robot bodies awake.
3. **Use force mode (`bAccelerationMode` off)** so gains carry over physically (N·m ×10⁴; N/m and N·s/m
   are already kg/s² and kg/s).
4. **Asymmetric hinge limits need `AngularRotationOffset`,** and every target then has mid-range
   subtracted. Without that, the gripper's drivers rested at 0.4 rad and its linkage folded into the
   other branch.
5. **Drive max force does not carry over 1:1.** With the MJCF's force limit converted as is, a linkage
   base's stance servos did not move on Chaos, although MuJoCo held the stances inside that limit
   (measured on the private lift-drive base). ×10 was enough, and so was unlimited. The cause was the
   solver, not the limit ([Phase 2](#phase-2-robots-through-their-own-controllers)).
6. **Slides:**
   - The three linear axes share one limit size, so lock Y and Z before sizing X; otherwise the slide is
     locked.
   - A slide's axis is a true vector, unlike a hinge's.
   - Linear limits are symmetric and the frames can't be moved after init. Build the body at mid-range
     and move it back to `q = 0` once the constraint has initialised.
7. **Passive joint damping and springs did not take effect as constraint drives.** The drives were set
   up as intended (velocity drive and/or position drive, force mode, read back in the editor), and an
   unlimited max force didn't change it. Apply `damping`, `stiffness` and `frictionloss` as forces in the
   backend's physics-rate callback, which motors need anyway. (On 2026-11-02 the undriven joints' damping and
   springs became the joints' own implicit drives after all: see [One asset, either engine](#one-asset-either-engine-per-level-2026-11-02).)
8. **The game mode:** test levels need a neutral game mode, or the project default spawns the RAMMP Gen1
   chair.

## Gaps and risks (as of the spike, with their status)

1. **Grasp fidelity.** Decided: an assist, not fidelity work. Not built (Phase 3).
2. **Mass ratios.** A heavy chassis on light links has run (the private lift-drive base). A model with
   omni-wheel rollers as bodies, many light bodies on many hinges, is the stress case. The levers are mass
   conditioning, projection, mass and inertia floors, or collapsing rollers into a friction-anisotropic
   wheel. Not tried.
3. **MJCF features with no Chaos equivalent:**
   - joint equalities, `polycoef`, spatial tendons
   - `armature`, `frictionloss`
   - soft contacts and soft limits
   - `condim` 4/6

   Each is approximated in the backend or documented as a divergence. The builder adds hinge armature to the body's inertia and applies friction loss in its callback. The README lists what is not carried.
4. **Rate and latency.** Chaos runs at the project's 10 ms step, and commands from the game thread land
   up to one step late. Motors and passive forces belong in an async physics callback. Done in Phase 1.
5. **Wheels.** Use enough cylinder sides, or the chair's existing wheel treatment. The spike's driving yaw
   drift was far larger than MuJoCo's; Phase 1 fixed it.
6. **URLab features tied to `mjData`** (sensors, recording, bridge, gym env) need the state mirror (Phase 5).
   The physics IMU already reads the Chaos bodies.

## Phase 1: a Chaos build of a URLab articulation

`URammsChaosArticulationComponent` builds the articulation from the compiled `mjModel`, using MuJoCo as a
model compiler only, never stepped. URLab's body components, and the visuals under them, follow the Chaos
bodies. The [README](https://github.com/rammp-org/ramms-mujoco-support#running-an-articulation-on-chaos) has
the mapping it applies.

![SimReady refrigerator and microwave pushed open on Chaos, the Gen3 behind](images/chaos_backend/chaos_articulation_objects.jpg)

**Results against MuJoCo on the same commands** (per-run tables in `Scripts/pie_tests/chaos_articulation/README.md`):

| | Result |
|---|---|
| SimReady fridge and microwave | doors, drawers, turntable and the sprung release button agree with MuJoCo to within ~10 % in travel. Damping and springs now work, through the callback. Doors stop at their limit rather than bouncing |
| Lift-drive base (private) | measured; the results are in the private plugin's README. The spike's heading drift came from friction, inertia and damping, so the builder uses per-body MJCF friction (combined by max) with no restitution, the MJCF inertia and physics-rate wheel damping |
| Gen3 arm | joint tracking as in the spike (0.01–0.09 rad RMS). Large keyframe moves overshoot (3.33 against 3.14 rad); Phase 2's solver settings removed the overshoot |

## Phase 2: robots through their own controllers

RammsMujocoSupport's registered actuation backend drives a URLab articulation on whichever engine
simulates it. While the articulation carries an active `URammsChaosArticulationComponent` (in its Blueprint,
or added by `SwitchToChaos` at runtime), the robot base component's motors go to
`FRammsChaosArticulationBackend`. The drive controllers, the 5-bar linkage controllers, the control
surface and the input maps work unchanged, and RammsCore's API is untouched. What each backend call does on
Chaos is in the README's
[Robot controllers on Chaos](https://github.com/rammp-org/ramms-mujoco-support#robot-controllers-on-chaos).

One design choice is worth keeping here. `SimulatesMotorJoint` is false for a torque motor on Chaos, so the
drive controllers park on the brake. Their own torque hold on the wheel angle, closed once a game frame,
rang against Chaos' implicit solve and drifted the robot.

**Gotcha 5 was the solver, not the limit.** A drive is only as stiff as Chaos' iterations let it
converge along a chain. Measured on the Gen3 (shoulder sag under gravity at `home`; a joint_1 step of
1.5 rad, saturated at the MJCF's 105 N·m):

| Chaos settings | shoulder sag | step: peak / settled / time to 90 % |
|---|---|---|
| MuJoCo | 0.007 rad | 1.50 / 1.50 rad / 0.15 s |
| project default (8 / 1 iterations), mass conditioning on | 0.072 | 1.80 / 1.45 / 0.32 |
| same, kp ×10 | 0.067 | 1.80 / 1.42 / 0.28 |
| 32 / 4 | 0.035 | 1.72 / 1.47 / 0.22 |
| 8 / 1, mass conditioning off | 0.039 | 1.74 / 1.48 / 0.22 |
| 32 / 4, off | 0.018 | 1.65 / 1.51 / 0.20 |
| **64 / 8, off (the new default)** | **0.010** | **1.58 / 1.50 / 0.16** |

The defaults are now `SolverPositionIterations` 64, `SolverVelocityIterations` 8 and
`bJointMassConditioning` off. The force limit is the MJCF's force range as is (`ServoForceLimitScale` 1,
which was 10 in Phase 1). With these defaults:
- the arm reaches its keyframes without the Phase 1 overshoot;
- the fridge doors open within 5 % of MuJoCo's travel;
- the lift-drive base was measured again (results in the private plugin's README).

**Also fixed on the way:**
- **Self-collision.** When MuJoCo's rules leave no pair of parts that can collide (the usual robot MJCF: contype 1, conaffinity 0), the parts ignore each other on the RobotSelf channel, instead of getting a collision-only constraint per pair. With stiff drives, those per-pair constraints spun a robot in place.
- **URLab's components get no collision on Chaos.** Moving their query shapes every frame cost most of a robot's frame time.

`Backend = Chaos` on the robot base component then switched a URLab robot's articulation to Chaos (decision
5). A robot with no articulation still falls back to the skeletal backend.

## One asset, either engine, per level (2026-11-02)

**The level picks the engine.** RammsMujocoSupport's `ARammsPhysicsSettings` (Auto, MuJoCo, Chaos) and
`URammsPhysicsEngineSubsystem` do it, and `-RammsPhysics=` or `ramms.Physics.Engine` overrides it for a run. The README's
[Choosing the engine per level](https://github.com/rammp-org/ramms-mujoco-support#choosing-the-engine-per-level)
describes each mode. It was checked on:
- a scratch Chaos level;
- the private lift-drive base's test level;
- the SimReady showroom;
- a generated home.

**Generated levels place articulations.** A palette entry's `ArticulatedClass` / `ArticulatedTransform`
replaces its mesh's instances with a URLab articulation after generation (rammp-org/ramms-worldgen#7).
- `PAL_SimReady`'s cabinets, chests of drawers, ranges, vanities, washers and bins get the ten ForgeCAD conversions.
- `Scripts/worldgen/simready_level.py` (seed 19) gives a home with eight.
- `Scripts/pie_tests/chaos_articulation/simready_showcase.py` builds a furnished showcase home with 20 articulations (rammp-org/ramms-sim#121).

**Open and close, the same controller on both engines** (`simready_open.py`; the table is in
`Scripts/pie_tests/chaos_articulation/README.md`): 18 of 21 doors, drawers and lids agree to within 1 %.

![Ten articulated SimReady assets opening and closing their doors, drawers and lids, on MuJoCo (left) and Chaos (right)](images/chaos_backend/simready_showroom_mujoco_vs_chaos.webp)

Fixed on the way:
- **Chaos.**
  - Undriven joint damping and springs are implicit drives (`bPassiveJointDrives`): explicit forces at 10 ms rang and blew up on a 35 g knob and a 6 g button.
  - Chaos' 1.5× angular drive scale is divided out.
  - Linear drive targets had the wrong sign; the microwave's release button sat at its stop.
  - Hinges are measured about mid-range; a washer door read ±π.
- **URLab.** `UMjBody::ApplyForce` wrote the torque into the force half of `xfrc_applied`, and the wrench lasted one MuJoCo step. The perturbation pre-step zeroes `xfrc_applied`, so a per-frame call gave about 1/8 of the force at 500 Hz. The engine now holds a wrench until the next one or `ClearForce` (rammp-org/UnrealRoboticsLab#6, rammp-org/UnrealRoboticsLab#9).
- **The SimReady MJCFs.** A part hinged to a base welded to the world collided with the base on MuJoCo, because its parent filter skips a world-welded parent. So a bin's lid and a washer's door could not move. RammsWorldGen's `Tools/simready_mjcf.py` writes `<exclude>` pairs, as USD keeps a joint's bodies apart.

## What landed

| Item | Where | PR |
|---|---|---|
| Feasibility study and spike | ramms-sim (`Scripts/chaos_spike/`) | rammp-org/ramms-sim#96 |
| Phase 1: `URammsChaosArticulationComponent` | RammsMujocoSupport | rammp-org/ramms-mujoco-support#9, rammp-org/ramms-sim#97 |
| Phase 2: `FRammsChaosArticulationBackend`, calibrated drives | RammsMujocoSupport | rammp-org/ramms-mujoco-support#10, rammp-org/ramms-sim#98 |
| `Backend = Chaos` switches a robot's articulation to Chaos | RammsCore, RammsMujocoSupport | rammp-org/ramms-core#40, rammp-org/ramms-mujoco-support#11, rammp-org/ramms-sim#100 |
| Slide servos in cm on both engines; Chaos slide drives' sense | RammsMujocoSupport | rammp-org/ramms-mujoco-support#15 |
| Per-level engine (`ARammsPhysicsSettings`); passive joint drives; drive scaling | RammsMujocoSupport | rammp-org/ramms-mujoco-support#18, rammp-org/ramms-sim#119 |
| `ApplyForce` writes the wrench MuJoCo reads and holds it | URLab fork | rammp-org/UnrealRoboticsLab#6, rammp-org/UnrealRoboticsLab#9 |
| Articulated SimReady stand-ins in generated levels; MJCF self-collision excludes | RammsWorldGen | rammp-org/ramms-worldgen#7 |
| SimReady showcase home | ramms-sim | rammp-org/ramms-sim#121 |
| Physics IMU on Chaos-simulated URLab bodies | RammsMujocoSupport | rammp-org/ramms-mujoco-support#20 |

## Plan: what is left

**Phases 1 and 2: done** (above).

**Phase 3: grasp assist, then the arm.** Not started.
- A Chaos grasp assist. Once both pads have had stable contact with one body for N physics steps while closing, weld the body to the gripper. Release on open. Labelled in the UI and in recorded data.
- Arm tuning. Phase 2's solver defaults cut the shoulder sag from 0.072 to 0.010 rad and removed the keyframe overshoot. The spike's steady-state offsets have not been measured again with them.
- Acceptance: teleop pick-and-place of worldgen props on the Chaos RAMMP Gen1.

**Phase 4: RAMMP Gen1 from its MJCF, on Chaos** (decisions 4 and 5).
- Done: the MJCF (`mujoco/rammp_gen1`), its import and its MuJoCo pawn `BP_RammpGen1PoweredFront_Ramms`, with a motor table (`DT_RammpGen1PoweredFront_Motors`), curb crossing, level assist, seat, occupant and Gen3 arm.
- Left:
  - Run that pawn with `Backend = Chaos`.
  - Port the chair's checks (`Scripts/pie_tests/base_component/run_chaos.sh` drives `BP_RammpGen1_Ramms`) and pass them.
  - Settle which of the [Engine support](#engine-support) features it needs on Chaos.
  - List what the chair carries that the MJCF pawn does not ([Controls and input](controls.md#the-robots-and-what-they-offer) and [Robot pawns and game modes](robot_pawn.md) list both pawns' controls and components).
- Then:
  - `BP_RammpGen1GameMode` defaults to the MJCF pawn, and `BP_RammpGen1_Ramms` is marked deprecated.
  - It is removed in a later release, with `FRammsChaosActuationBackend` and the fallback in `URammsRobotBaseComponent::EnsureBackend`.

**Phase 5: mirror into URLab.** Not started. Push Chaos `qpos`/`qvel` into `mjData` each step,
puppet-style, so URLab's sensors, recording and bridge report the Chaos robot. A Chaos level has no
`AAMjManager` at all (2026-12-09).

**Future:** two-way coupling between engines (decision 3), and export path C.

### Left open

- **Chaos versions of the backend features added on MuJoCo after 2026-10-28** (the list under [Engine support](#engine-support)): the velocity servo, the stops held at the physics rate, per-direction torque limits, physics-rate position profiles, ground support, motor effort readback, brake load, leg follow, `GetTransformTime`.
- **Contact and scrub.** A wheeled base turns and drives straight at different speeds on Chaos and MuJoCo (measured on the private lift-drive base); not revisited since 2026-10-28.
- **`BP_RammpGen1_Mujoco` with `Backend = Chaos`** most likely drives its child arm instead of the chair (see the physics paths table); to check in PIE.
- **Linkage end stops.** A linkage's top-of-range stop is soft on MuJoCo and hard on Chaos.
- **Untested:** ball joints and welds between moving bodies, and `<velocity>` actuators; no model in the repository uses them.
- **SimReady.**
  - The pedal bin's lid comes to rest ajar on Chaos.
  - Only ForgeCAD's packages are converted: LG's and NVIDIA's want `simready_mjcf.py --decompose`, which needs CoACD.
- **Packaged builds.** Not tried.
  - The builder relies on Chaos' runtime convex cooking.
  - It compiles the articulation's MJCF with MuJoCo, which needs the mesh files. A Win64 package does not have them: rammp-org/ramms-sim#56, and the [MuJoCo open work](mujoco_sim_roadmap.md#engines-and-packaging).
