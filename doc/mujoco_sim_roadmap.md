# MuJoCo simulation: open work

**Status (2026-12-09): plan. Most of the 2026-09-11 roadmap is built or was superseded.**

These landed between 2026-09-14 and 2026-11-21 ([What was built](#what-was-built)):
- the robot base component and its MuJoCo actuation backend;
- the drive, linkage and holonomic controllers;
- RAMMP Gen1's MJCF, carrying the seat, the rider's mass and the Gen3 arm;
- seeded generated worlds exported to MuJoCo.

This page keeps the decisions taken on 2026-09-11, with how each turned out, and lists the remaining work:
- the arm's gravity compensation;
- the rider: articulated, boarding, collision;
- crowds around MuJoCo robots;
- scene authoring for episodes;
- training on the GPU, and Newton for soft bodies;
- MuJoCo in packaged builds.

## Goal

MuJoCo-simulated robots (URLab articulations) that RAMMS' controllers, sensors, UI and scripts drive the
same way as the Chaos chair, carrying a seated rider, among the crowds and generated scenes the rest of the
simulator provides.

## What was built

A robot actor carries one `URammsRobotBaseComponent`. It loads a motor registry (`FRammsMotorSpec` rows) and resolves an `IRammsActuationBackend` once. There are three backends:
- RammsCore's skeletal Chaos backend;
- RammsMujocoSupport's `FRammsMujocoActuationBackend`;
- its Chaos articulation backend ([Chaos physics backend](chaos_physics_backend_plan.md)).

RammsMujocoSupport registers one `FRammsArticulationActuationBackend` through `RammsActuationBackends`, so RammsCore never depends on URLab; it hands each call to the MuJoCo or the Chaos backend, whichever engine simulates the articulation.

Controllers command motors by id, and every input source drives a robot through its control surface. On MuJoCo the backend runs these at the physics rate: the wheels' speed loops, position profiles, brakes, the stops, and the ground-support readout.

More detail:
- the design: [base_component_controls.md](base_component_controls.md);
- MuJoCo and Chaos specifics: the [RammsMujocoSupport README](https://github.com/rammp-org/ramms-mujoco-support#readme);
- the pawns: [robot_pawn.md](robot_pawn.md).

The September design log (motor tables, the first PIE validation, pawn cameras) is in this file's git history: its version before rammp-org/ramms-sim#175 (commit 2bb8fc8).

| Item | Where | PR |
|---|---|---|
| Robot base component, motor registry, actuation backend registry, skeletal Chaos backend; the differential drive and `URamms5BarLinkageController` as its consumers | RammsCore | rammp-org/ramms-core#22 |
| MuJoCo actuation backend; `ARammsMujocoTestGameMode` | RammsMujocoSupport | rammp-org/ramms-mujoco-support#3 |
| Control surface (`URammsRobotControlSurfaceComponent`); teleop through it; `URammsHolonomicDriveController` | RammsCore | rammp-org/ramms-core#23, rammp-org/ramms-core#25 |
| Single-actuator leg linkages (`Ramms4BarKinematics`) | RammsCore | rammp-org/ramms-core#30 |
| Wheel speed loops at the physics rate, in place of `<velocity>` actuators | RammsMujocoSupport | rammp-org/ramms-mujoco-support#7, rammp-org/ramms-mujoco-support#21 |
| Staged controls written before an articulation controller, so a base and an arm share one articulation | URLab fork (`ramms/v0.6.0-beta`) | rammp-org/UnrealRoboticsLab#8 |
| RAMMP Gen1's MJCF (`mujoco/rammp_gen1`) and its MuJoCo pawn `BP_RammpGen1PoweredFront_Ramms` | ramms-sim | rammp-org/ramms-sim#113, rammp-org/ramms-sim#114 |
| Seat body, rider mass and inertia, seated occupant (`RammsSeat`, a `URammsSeatComponent` on the seat body) and Gen3 arm on that pawn; `mujoco/rammp_seat_arm.py` shares them with RAMMP Gen2 | ramms-sim | rammp-org/ramms-sim#116, rammp-org/ramms-sim#118 |
| Seeded generated worlds, exported to MuJoCo exactly | RammsWorldGen, RammsMujocoSupport ([world generation](world_generation.md), [the export](worldgen_mujoco_export.md)) | rammp-org/ramms-sim#68 (RammsWorldGen), rammp-org/ramms-worldgen#11, rammp-org/ramms-mujoco-support#19, rammp-org/ramms-sim#141; the `ramms-worldgen` CLI: rammp-org/ramms-tools#10 |
| Crowds keep out of the robot's footprint | RammsCrowd | rammp-org/ramms-crowd#6 |

## Decisions (2026-09-11) and how they turned out

| Decision | Outcome (2026-12-09) |
|---|---|
| MuJoCo and Newton share one MJCF per robot, with no per-engine fork. | Holds for MuJoCo, and Chaos now builds from the same MJCF. Newton takes the same compiled scene; robot bases stay on MuJoCo ([below](#engines-and-packaging)). |
| Compose base, seat, arm and rider in Unreal (`UMjAttach`, `UMjModelAsset`), each its own model. | Not as planned. `mujoco/rammp_seat_arm.py` splices the seat, the rider and the arm into each robot's MJCF as text. `MjSpec.attach` with `to_xml` would rewrite every actuator as `<general>`, and the importer and the pawn builders read `<motor>` and `<position>`. The pawn hangs the seat's meshes and the occupant on the MJCF's `seat` body. |
| Rider fidelity in phases: visual, then mass, then articulated. | Visual and mass are done (rammp-org/ramms-sim#116). The occupant rides the seat body, and the rider is a mass and inertia with no collision. Articulated: [open](#rider-and-seat). |
| Wire-contract changes are acceptable, discussed at the point of change. | None was needed. The wheels kept torque `<motor>` actuators, with the speed loop in the backend. The bridge's `reset` already accepts a `seed`: it records it on `AAMjManager::Seed` and reseeds nothing. Quick-convert has no mass property yet. |
| Control-slot ownership (Unreal or the ZMQ bridge). | The MuJoCo backend sets `ControlSource` to the UI slot, on the robot's own articulation only. An articulation elsewhere in the level is never taken from the bridge. |
| Odometry under MuJoCo. | Integrated from the wheels in `URammsDifferentialDriveController`, as on Chaos. |

## Arm: gravity compensation

**Status: planned 2026-12-05, not started.** It follows up rammp-org/ramms-sim#77, now closed. RammsMujocoSupport has no `bGravityFeedForward` yet, and the door test still turns body `gravcomp` on.

`URammsMjEndEffectorController` commands the arm's position servos with a proportional IK on the measured pose and no gravity compensation. Each servo therefore holds its link up only by standing off its command, by τ_gravity / kp. The consequences:
- The end-effector site settles 1-2 cm below its target near full reach.
- Every `ResyncTargetToCurrentPose` takes that sagged pose as its target and lowers the arm again by the same amount.
- A stow ends short of the home pose (`StowToleranceRad`, 0.1 rad, exists for that sag).

The real Gen3's controller compensates gravity itself.

**Plan.** A gravity feed-forward in the controller, MuJoCo only:
- **The feed-forward.** Each physics step, for each arm actuator, add `τ_ff / kp` to the position it commands.
  - `τ_ff = qfrc_bias − qfrc_gravcomp` at the joint's dof: the gravity and velocity terms, less any passive gravity compensation the model already applies.
  - kp is the servo's gain as bound (`ArmGain`).
  - It applies to every command the controller writes: the IK, the stow, the hold after a stop, and the commands it resumes on.
- **The weight stays on the robot.** MuJoCo's body `gravcomp` would also hold the arm up, but as an anti-gravity force on the arm's bodies. That takes the arm's weight off the seat and chassis it is mounted on, and with it the curb controller's ground-support and CoM numbers. `actuatorgravcomp` routes only the arm joints' share through the actuators. The feed-forward makes the servos produce the torque, within their force range.
- **No double counting.** The door test's builder turns body `gravcomp` on for the Gen3 at run time (`Scripts/pie_tests/simready_door/door_map.py`). Subtracting `qfrc_gravcomp` keeps that working, and the builder's line can then go.
- **A switch,** `bGravityFeedForward`, so a run can still compare against the old behaviour. Default on, as on the real arm; that default is the owner's call.
- **Not covered:** a payload held in the gripper, whose weight reaches the arm through contacts, not `qfrc_bias`. If that sag matters, the next step is a small integral term on the Cartesian error, with anti-windup, cleared at a re-sync, a stop and a stow.

**Checks.**
- On `Map_GraspTestURL`, before and after: the settle error and the drop per re-sync (expect millimetres), the issue's successive 6-7 cm corrections, and a stow ending within a tighter tolerance.
- The door test still passes, and so do the RammsMujocoSupport stop and power-loss tests.
- The arm's torques load the seat a little differently. Compare a few representative curb crossings with main: S0 up and down, and G6 up, on RAMMP Gen1, and on Gen2 where the private plugin is mounted.

**Size.** About 60-100 lines in RammsMujocoSupport, plus tests.

## Rider and seat

| Item | Status | Evidence |
|---|---|---|
| Articulated rider: a simulated seated body, for stability, sway and perturbation studies | not started | RammsHumanPhysics holds only a README and a licence |
| Rider collision: the rider has no collision shape, so nothing keeps the arm out of the rider | open | rammp-org/ramms-sim#65 offers a reference implementation of collision-aware Gen3 planning around a seated occupant |
| Boarding and alighting: a crowd member gets into a chair and out again | not started | `URammsSeatComponent` only spawns and clears its own occupant (`SpawnOccupant`, `ClearOccupant`). Needed: a path that seats an existing actor; a StateTree task that hands the agent from crowd locomotion to the seat and out of ZoneGraph while it rides; the reverse on alighting |

Open question: does a simulated body live in RammsHumanPhysics, or welded into each robot's MJCF beside the
seat and rider that `mujoco/rammp_seat_arm.py` already adds? The seat component stays in RammsCrowd. It
serves the Chaos chair and the MuJoCo pawns alike.

## Crowds around MuJoCo robots

This is an inference from the code; it has not been checked in PIE.
- Crowds see the player's robot through `URammsPlayerAvatarTranslator`, which places the robot's Mass entity at `Actor->GetActorTransform()` (`RammsPlayerAvatarTrait.cpp`).
- An `AMjArticulation`'s root is a fixed `DefaultSceneRoot`. URLab moves only the `UMjBody` components (`MjBody.cpp`).
- So a MuJoCo pawn (RAMMP Gen1's `BP_RammpGen1PoweredFront_Ramms`, or Gen2's) would appear to the crowd standing where it spawned.

Next step: check it in PIE, on a generated level with crowds. If it holds, feed the avatar from the robot's chassis body when the actor root does not follow it. The footprint fitting (`FitFootprint`) reads the actor's components and may need the same treatment.

## Scene generation and episodes

The `ramms-scene` toolkit proposed on 2026-09-11 was not built. RammsWorldGen took its place for seeded
placement, as [worldgen_mujoco_export.md](worldgen_mujoco_export.md) recommends.

| Need | What exists | Where |
|---|---|---|
| Seeded procedural scenes | RammsWorldGen presets and seeds, a ground-truth manifest, `RegenerateWithSeed`, `ramms-worldgen batch` | [world_generation.md](world_generation.md) |
| Generated geometry in MuJoCo | the world's collision shapes as exact MuJoCo world geoms | [worldgen_mujoco_export.md](worldgen_mujoco_export.md) |
| Articulated furniture | SimReady assets as URLab articulations, placed by palette entries (`ArticulatedClass`), on MuJoCo or Chaos | [Chaos physics backend](chaos_physics_backend_plan.md), rammp-org/ramms-worldgen#7 |
| Scripted scene edits | URLab bridge editor ops: `spawn_actor`, `spawn_grid`, `add_quick_convert`, `get_actor_bounds`, `begin_pie`, ... | the URLab fork's bridge |
| A seed per episode | `reset` takes `seed` and records it on the manager; nothing reseeds | `RpcHandlers_Step.cpp` |

Open:
- **Mass for quick-converted props.** `UMjQuickConvertComponent` authors no mass; MuJoCo derives it from the volume. The two options are a mass or density property (a URLab API change) or post-processing the MJCF. Batch conversion (one CoACD pass for many actors, off the editor's thread) is missing too.
- **An episode driver with domain randomisation.** Not started. The loop: a seed, then regenerate, then randomise (catalog variants, poses, masses, friction, lighting), then step, then observe. It belongs with the [parallel simulation plan](PARALLEL_SIM_PLAN.md).
- **Runtime re-composition** (swapping grippers or payloads) has not been needed: offline splicing covers the robots.

## Engines and packaging

- **Newton in the editor: an experiment, and not for robot bases** (reviewed 2026-12-24). It steps one robot over ten times slower than MuJoCo, and it is sent controls only: RAMMS's brakes, stops and torque limits change the MuJoCo model, so under Newton an emergency stop left the chair rolling 153 cm where MuJoCo stops it in 3. RammsNewtonPhysics now leaves such a robot to MuJoCo and says so. Its contacts match MuJoCo's: the mismatch once recorded there was a fault of the test and four of Newton's defaults. What the GPU is good for is thousands of robots at once: [Batched training](batched_training_plan.md).
- **MuJoCo in packaged builds: broken on Win64.** URLab compiles a mesh from its source file, mounted in MuJoCo's VFS, not from the imported `UStaticMesh`. A model whose mesh files are not on disk therefore does not compile; rammp-org/ramms-sim#56 tracks compiling from the asset. A Win64 Development package built on 2026-12-06 failed this way. Its log has `Error opening file 'BP_RammpGen1PoweredFront_Ramms_C_..._drive_motor_l__motor_body.stl'`, then `[MujocoTestGameMode] gave up starting the MuJoCo simulation`, so RAMMP Gen1 was not simulated. Linux packages have not been run.

## Notes not yet in the guides

The 2026-09-11 draft recorded these headless and import notes for the guides (`getting_started.md`,
Troubleshooting). They were not re-checked on UE 5.8:
- **Headless runs:**
  - use a spectator-only game mode;
  - Python writes a result file;
  - `-ExecCmds` applies after the first tick;
  - don't kill `UnrealEditor-Cmd` before the post-log `save_asset`.
- **URLab import:**
  - the source-control provider blocks a scripted import;
  - purge `Intermediate/CachedAssetRegistry*.bin` after deleting a `.uasset`;
  - save physics materials when they are created;
  - don't delete and re-import in one session;
  - don't import during Play.
