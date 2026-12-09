# Open work

**Status (2026-12-09).** Everything planned or left open, gathered from the design records and
plans in one list, each with where its detail is. Built work is described in the guides and the
design records; this page lists only what is not done. When something here lands, take it off and
update the page it links.

- [Blockers](#blockers)
- [Physics and simulation](#physics-and-simulation)
- [Robots, controls and input](#robots-controls-and-input)
- [Sensing and cameras](#sensing-and-cameras)
- [World generation and content](#world-generation-and-content)
- [Headless runs, packaging and streaming](#headless-runs-packaging-and-streaming)
- [Decisions needed](#decisions-needed)
- [Not planned](#not-planned)

## Blockers

| Item | Status | Where |
|---|---|---|
| A packaged MuJoCo scene with meshes does not compile: URLab compiles a mesh from its source file, which a package does not stage. Seen on Win64 (2026-12-06); not checked on Linux. Blocks every headless run of a URLab map | open | rammp-org/ramms-sim#56; [Parallel simulation](PARALLEL_SIM_PLAN.md#blockers) |
| Shipping packages fail: URLab depends on `DesktopPlatform` unconditionally, and the installed engine has no Shipping build of it (Win64, 2026-10-30) | open | [Parallel simulation](PARALLEL_SIM_PLAN.md#blockers) |

## Physics and simulation

**MuJoCo** ([MuJoCo simulation: open work](mujoco_sim_roadmap.md))

| Item | Status | Where |
|---|---|---|
| Arm gravity feed-forward (`bGravityFeedForward`), so the Gen3 holds the poses it is asked for | planned, not started | [Arm: gravity compensation](mujoco_sim_roadmap.md#arm-gravity-compensation) |
| Rider collision: the rider is mass and inertia only, so nothing keeps the arm out of the rider | open | rammp-org/ramms-sim#65; [Rider and seat](mujoco_sim_roadmap.md#rider-and-seat) |
| Articulated rider (RammsHumanPhysics holds only a README) | not started | [Rider and seat](mujoco_sim_roadmap.md#rider-and-seat) |
| Boarding and alighting: a crowd member gets into a chair and out again | not started | [Rider and seat](mujoco_sim_roadmap.md#rider-and-seat) |
| Crowds probably see a MuJoCo robot standing where it spawned (inferred from the code, not checked in PIE) | to check | [Crowds around MuJoCo robots](mujoco_sim_roadmap.md#crowds-around-mujoco-robots) |
| Mass or density for quick-converted props, and batch conversion | not started | [Scene generation and episodes](mujoco_sim_roadmap.md#scene-generation-and-episodes) |
| Fold the 2026-09-11 headless and import notes into Getting started's Troubleshooting, after re-checking them on UE 5.8 | not done | [Notes not yet in the guides](mujoco_sim_roadmap.md#notes-not-yet-in-the-guides) |

**Chaos** ([Chaos physics backend](chaos_physics_backend_plan.md))

| Item | Status | Where |
|---|---|---|
| Chaos versions of the MuJoCo backend's features: velocity servo, the stops held at the physics rate, torque limits, position profiles, ground support, brake load, leg follow. Until then curb crossings, level assist and the stops' physics-rate holds are MuJoCo only | not started | [Engine support](chaos_physics_backend_plan.md#engine-support) |
| Phase 3: grasp assist on Chaos; re-measure the arm's offsets | not started | [Chaos physics backend](chaos_physics_backend_plan.md) |
| Phase 4: RAMMP Gen1 from its MJCF on Chaos, then make it the default and retire the skeletal chair and its backend | not started | [Chaos physics backend](chaos_physics_backend_plan.md); [Robot base component](base_component_controls.md#left-open) |
| Phase 5: mirror Chaos state into URLab, so URLab's sensors, recording and bridge work on a Chaos level | not started | [Chaos physics backend](chaos_physics_backend_plan.md) |
| Untested on Chaos: ball joints, welds between moving bodies, `<velocity>` actuators; articulations in a package | untested | [Chaos physics backend](chaos_physics_backend_plan.md) |
| SimReady: the pedal bin's lid rests ajar; LG's and NVIDIA's packages need `--decompose` with CoACD | open | `Scripts/pie_tests/chaos_articulation/README.md` |
| Future: two-way coupling between the engines | future | [Chaos physics backend](chaos_physics_backend_plan.md) |

**Newton**

| Item | Status | Where |
|---|---|---|
| Newton for a robot base: contact parity is blocked on Newton's contact-set translation | not started | [Engines and packaging](mujoco_sim_roadmap.md#engines-and-packaging) |

## Robots, controls and input

| Item | Status | Where |
|---|---|---|
| Delete the legacy input: `URammsKeyboardTeleopComponent`, the arm teleops' key polling, and the vehicle template's Action / Axis mappings in `Config/DefaultInput.ini`. `BP_RammpGen1_Mujoco` needs a `ControlInput` first | not done | [UI panels and input](ui_input_refactor_plan.md#left-open) |
| Move per-robot names out of the controllers' constructors (motor ids, wheel bones, constraint names) | not done | [UI panels and input](ui_input_refactor_plan.md#left-open) |
| RammsAccess coverage: no `drive.strafe` or `drive.mode`, and its e-stop is a local latch rather than the robot's `safety.estop` | not done | [UI panels and input](ui_input_refactor_plan.md#left-open) |
| Raw `motor.<id>` controls are routed per surface, not per contributing robot base | open | rammp-org/ramms-core#28 |
| Input devices: per-user stick profiles (curves, dead zones), the custom 3-axis joystick and a space mouse | not started | the drive stick is already one 3-D action for them ([Controls and input](controls.md#keys-and-gamepad)) |
| The Gen1 MuJoCo pawn's input map binds no `sim.*` keys (pause, reset, step, debug toggles are on the HUD only) | open | [Controls and input](controls.md#keys-and-gamepad) |
| The stand-alone Kinova pawns have no control surface, so the HUD and ramms-tools cannot reach them | open | [Controls and input](controls.md#the-robots-and-what-they-offer) |
| A constraint-component backend, for robots built from parts joined by `PhysicsConstraintComponent`s | not started | [Robot pawns and game modes](robot_pawn.md#building-a-robot-from-parts) |
| World generation places a pawn by its own simulating parts; parts in child actors would need `TeleportRobot()` | not started | [Robot pawns and game modes](robot_pawn.md#building-a-robot-from-parts) |
| The sign comments in `RammsControlIds.h` (turn and strafe are right-positive) | fix open | rammp-org/ramms-control#6 |

## Sensing and cameras

([Camera segmentation](camera_segmentation_plan.md))

| Item | Status | Where |
|---|---|---|
| Instance ids beside the class masks (class mask plus depth, matched against instance bounds) | not started | [Why not instance ids (yet)](camera_segmentation_plan.md#why-not-instance-ids-yet) |
| Stencil coordination: the project reserves no `ReservedStencilValues`, and the camera projector's stencil 1 is the `Person` class | open | [Left open](camera_segmentation_plan.md#left-open) |
| A rendered segmentation test (known stencils on known actors land on their pixels) | not started | [Left open](camera_segmentation_plan.md#left-open) |
| Measure what project-wide `r.CustomDepth=3` costs the ToF, sonar and Lumen | not done | [Left open](camera_segmentation_plan.md#left-open) |

## World generation and content

| Item | Status | Where |
|---|---|---|
| A robot crossing exported curbs on MuJoCo, compared with Chaos and with the height field (RAMMP Gen1's public MuJoCo pawn can do it) | not measured | [WorldGen to MuJoCo export](worldgen_mujoco_export.md#left-open) |
| World export cost: every recompile pays the full world compile (11.7 s on the graded downtown); `bGenerateOnBeginPlay` levels compile twice; step cost with thousands of geoms not measured | open | [WorldGen to MuJoCo export](worldgen_mujoco_export.md#left-open) |
| CoACD for concave parts; movable props (phase 4); MuJoCo seeing moving traffic | not started | [WorldGen to MuJoCo export](worldgen_mujoco_export.md#left-open) |
| Per-surface friction on Chaos, to match the MuJoCo export (procedural pieces get no physical material) | not started | [WorldGen to MuJoCo export](worldgen_mujoco_export.md#left-open) |
| Episode driver with domain randomisation (a seed, regenerate, randomise, step, observe) | not started | [Scene generation and episodes](mujoco_sim_roadmap.md#scene-generation-and-episodes); [Parallel simulation](PARALLEL_SIM_PLAN.md) |
| Dojo furniture: merge or close the importer fixes; simulation-test the joint signs of all 66 Blueprints; furniture on MuJoCo levels | open | rammp-org/ramms-sim#54; [Dojo articulated furniture](dojo_asset_pipeline.md#left-open) |
| Pick one home for the Dojo Blender scripts, now duplicated here and in ramms-blender-plugin, and record where `dojo.blend` lives | open | [Dojo articulated furniture](dojo_asset_pipeline.md#left-open) |

## Headless runs, packaging and streaming

([Parallel simulation](PARALLEL_SIM_PLAN.md), [Pixel Streaming](PIXEL_STREAMING.md))

| Item | Status | Where |
|---|---|---|
| Phase 1: one headless instance on a Linux RT-core node, checked end to end, as a smoke test | not started (blocked) | [Phase 1](PARALLEL_SIM_PLAN.md#phase-1-one-headless-instance-checked-end-to-end) |
| Phases 2 to 4: several instances per node, SLURM templates and data collection, training-loop integration | not started | [Phases](PARALLEL_SIM_PLAN.md#phases) |
| The container fixes in rammp-org/ramms-sim#32: rebase, then land or close | open since 2026-08-05 | rammp-org/ramms-sim#32 |
| `Scripts/run_headless.sh` defaults to `Map_GraspTest`, which has no URLab bridge; and it sets no per-instance Remote Control ports or RTPS domain | open | [Parallel simulation](PARALLEL_SIM_PLAN.md#blockers) |
| No native `package_linux.sh` run, and no x86_64 Linux package since 2026-07-17 | open | [Current capabilities](PARALLEL_SIM_PLAN.md#current-capabilities) |
| Live viewing of cluster instances over Pixel Streaming: the launcher option, a signalling container, the TURN decision, a portal | not started | [Live viewing](PARALLEL_SIM_PLAN.md#live-viewing-of-cluster-instances) |
| Pixel Streaming on Linux has not been run; no booth kit (view-only frontend, SFU, compose file) | not done | [Pixel Streaming](PIXEL_STREAMING.md#multiple-viewers-and-demos) |
| Report the `FVideoProducerBackBuffer` window-filter bug to Epic | not done | [Background](PIXEL_STREAMING.md#background-why-the-video-went-black) |
| Offer our URLab fork's `-URLabCtrlPort` / `-URLabInfoPort` upstream | not done | [Open questions](PARALLEL_SIM_PLAN.md#open-questions) |

## Decisions needed

| Question | Where |
|---|---|
| Does the HMI (rammp-ui) move from `IRammsRobotController` to the control surface, or does the interface get an adapter onto it? | [UI panels and input](ui_input_refactor_plan.md#left-open) |
| Does any target need the LinuxArm64 RAMMS package (a simulator on a Jetson)? It builds, but has never run on a device | [Open questions](PARALLEL_SIM_PLAN.md#open-questions) |
| Does a RammpUI on Windows enable Pixel Streaming 2, for independent caregiver sessions rather than a mirror of the driver's screen? | [Pixel Streaming](PIXEL_STREAMING.md#rammpui-the-operator-interface) |
| Remove `ChaosVehiclesPlugin` from `Ramms.uproject` again, or keep it on purpose? A branch merge re-enabled it after the vehicle template went, and nothing uses it | [Robot pawns and game modes](robot_pawn.md#the-chaos-chairs-physics-and-what-changed-from-the-vehicle-template) |
| The arm gravity feed-forward's default (on, as on the real arm, is proposed) | [Arm: gravity compensation](mujoco_sim_roadmap.md#arm-gravity-compensation) |
| The dataset format for collection (LeRobot, RLDS, zarr): pending the research team | [Open questions](PARALLEL_SIM_PLAN.md#open-questions) |
| Where an articulated rider lives: RammsHumanPhysics, or welded into each robot's MJCF beside the seat | [Rider and seat](mujoco_sim_roadmap.md#rider-and-seat) |

## Not planned

- **Controllers extraction (`ramms-controllers`): retired 2026-12-09.** The plan (2026-09) was to
  move the drive and 5-bar controllers out of RammsCore into a plugin of their own. Since then,
  RammsCore's own curb, level-assist, seat and drive-mode code has come to depend on them, so a
  separate plugin would need those to move too, or would make a dependency cycle. The dependency
  problem the plan was for (RammsCore taking the whole RammsUI plugin to reach the control model)
  was solved by making RammsControl its own plugin (rammp-org/ramms-ui#37). Its first step, input
  that drives the control surface rather than controller classes, landed in rammp-org/ramms-core#25
  and rammp-org/ramms-access#2.
- **A separate `rammp-stream` repository** for the operator interface's remote streaming: RammpUI
  streams its own screen ([RammpUI: the operator interface](PIXEL_STREAMING.md#rammpui-the-operator-interface)).
- **Pixel Streaming on the Jetson**: Pixel Streaming 2 has no LinuxArm64 build and its WebRTC
  library's source is not public.
