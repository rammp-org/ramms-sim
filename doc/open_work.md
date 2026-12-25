# Open work

**Status (2026-12-09).** The work planned or left open, gathered from the design records and
plans into one list, each item with where its detail is. Built work is described in the guides and
the design records; this page lists only what is not done. When something here lands, take it off
and update the page it links.

- [Blockers](#blockers)
- [Physics and simulation](#physics-and-simulation)
- [Robots, controls and input](#robots-controls-and-input)
- [Sensing and cameras](#sensing-and-cameras)
- [World generation and content](#world-generation-and-content)
- [Headless runs, packaging and streaming](#headless-runs-packaging-and-streaming)
- [Decisions needed](#decisions-needed)
- [Housekeeping](#housekeeping)
- [Not planned](#not-planned)

## Blockers

| Item | Status | Where |
|---|---|---|
| None known | | |

## Physics and simulation

**MuJoCo** ([MuJoCo simulation: open work](mujoco_sim_roadmap.md))

| Item | Status | Where |
|---|---|---|
| Arm gravity feed-forward (`bGravityFeedForward`), so the Gen3 holds the poses it is asked for | planned, not started | [Arm: gravity compensation](mujoco_sim_roadmap.md#arm-gravity-compensation) |
| RAMMP Gen1's omni rollers: their drag (3% of the load) and the size of the patch they stand on are guesses. The steepest cross slope it stands on with the drive wheels up would measure the drag; a push sideways, timed to a stop, all that slows it | needs the robot | [The model](../mujoco/rammp_gen1/README.md#the-model) |
| Rider collision: the rider is mass and inertia only, so nothing keeps the arm out of the rider | open | rammp-org/ramms-sim#65; [Rider and seat](mujoco_sim_roadmap.md#rider-and-seat) |
| Articulated rider (RammsHumanPhysics holds only a README) | not started | [Rider and seat](mujoco_sim_roadmap.md#rider-and-seat) |
| Boarding and alighting: a crowd member gets into a chair and out again | not started | [Rider and seat](mujoco_sim_roadmap.md#rider-and-seat) |
| Crowds probably see a MuJoCo robot standing where it spawned (inferred from the code, not checked in PIE) | to check | [Crowds around MuJoCo robots](mujoco_sim_roadmap.md#crowds-around-mujoco-robots) |
| Mass or density for quick-converted props, and batch conversion | not started | [Scene generation and episodes](mujoco_sim_roadmap.md#scene-generation-and-episodes) |
| Fold the 2026-09-11 headless and import notes into Getting started's Troubleshooting, after re-checking them on UE 5.8 | not done | [Notes not yet in the guides](mujoco_sim_roadmap.md#notes-not-yet-in-the-guides) |

**Chaos** ([Chaos physics backend](chaos_physics_backend_plan.md))

| Item | Status | Where |
|---|---|---|
| Chaos versions of the MuJoCo backend's features: the velocity servo, the stops held at the physics rate, per-direction torque limits, physics-rate position profiles, ground support, motor effort readback, brake load, leg follow, `GetTransformTime`. Until then curb crossings and level assist have not been run on Chaos, and there the stops are held once a tick rather than at the physics rate | not started | [Engine support](chaos_physics_backend_plan.md#engine-support) |
| Phase 3: grasp assist on Chaos; re-measure the arm's offsets | not started | [Plan: what is left](chaos_physics_backend_plan.md#plan-what-is-left) |
| Phase 4: RAMMP Gen1 from its MJCF on Chaos, then make it the default and retire the skeletal chair and its backend | the MJCF pawn is built; the Chaos run not started | [Plan: what is left](chaos_physics_backend_plan.md#plan-what-is-left); [Robot base component](base_component_controls.md#left-open) |
| Phase 5: mirror Chaos state into URLab, so URLab's sensors, recording and bridge work on a Chaos level | not started | [Plan: what is left](chaos_physics_backend_plan.md#plan-what-is-left) |
| Contact and scrub: a wheeled base turns and drives straight at different speeds on the two engines; not revisited since 2026-10-28 | open | [Left open](chaos_physics_backend_plan.md#left-open) |
| Linkage end stops: soft on MuJoCo, hard on Chaos | open | [Left open](chaos_physics_backend_plan.md#left-open) |
| Mass ratios: a model with omni-wheel rollers as bodies (many light bodies on many hinges) | not tried | [Gaps and risks](chaos_physics_backend_plan.md#gaps-and-risks-as-of-the-spike-with-their-status) |
| Untested on Chaos: ball joints, welds between moving bodies, `<velocity>` actuators; articulations in a package | untested | [Left open](chaos_physics_backend_plan.md#left-open) |
| SimReady: the pedal bin's lid rests ajar; LG's and NVIDIA's packages need `--decompose` with CoACD | open | [Left open](chaos_physics_backend_plan.md#left-open); `Scripts/pie_tests/chaos_articulation/README.md` |
| Future: two-way coupling between the engines; export path C (an offline skeletal mesh and physics asset) | future | [Plan: what is left](chaos_physics_backend_plan.md#plan-what-is-left) |

**Training on the GPU, and Newton** ([Batched training](batched_training_plan.md))

| Item | Status | Where |
|---|---|---|
| The first policies, for picking up a box and crossing curbs ([Training a policy](../mujoco/training/README.md#training-a-policy)), run in RAMMS: headless instances take their commands and give them what they see | next | [Phases](batched_training_plan.md#phases) |
| RAMMS's brakes and its controllers' drive profiles are not in the training tasks: a wheel holds by its motor alone | open | [Phases](batched_training_plan.md#phases) |
| Newton for soft bodies: seat cushions, cloth | planned, after the training work | [Phases](batched_training_plan.md#phases) |
| MuJoCo 4 for RAMMS (URLab is on 3.11): about twice as fast on the GPU, and its Warp has the noslip pass | not started | [Decisions](batched_training_plan.md#decisions) |
| Props weigh too much: MuJoCo counts a prop's visual mesh as well as its collision pieces, and overcounts a concave one (`inertia="exact"` measures it). The grasp map's table weighs 447 kg | open | [What a training model must get right](batched_training_plan.md#what-a-training-model-must-get-right) |

## Robots, controls and input

| Item | Status | Where |
|---|---|---|
| `BP_RammpGen1_Mujoco` with `Backend = Chaos` most likely drives its child arm instead of the chair (by a reading of the code, since rammp-org/ramms-core#40) | to check in PIE, then fix | [Robot base component](base_component_controls.md#the-three-backends) |
| Delete the legacy input: `URammsKeyboardTeleopComponent`, the arm teleops' key polling, and the vehicle template's Action / Axis mappings in `Config/DefaultInput.ini`. `BP_RammpGen1_Mujoco` needs a `ControlInput` first, and `BP_Kinova_Gen3_Pawn` a control surface and a `ControlInput` | not done | [UI panels and input](ui_input_refactor_plan.md#left-open) |
| Move per-robot names out of the controllers' constructors (motor ids, wheel bones, constraint names) | not done | [UI panels and input](ui_input_refactor_plan.md#left-open) |
| RammsAccess coverage: no `drive.strafe` or `drive.mode`, and its e-stop is a local latch rather than the robot's `safety.estop` | not done | [UI panels and input](ui_input_refactor_plan.md#left-open) |
| RammsAccess intents driving the physical robot as well as the simulated one | not started | the README's [What's next](../README.md#whats-next) |
| Raw `motor.<id>` controls are routed per surface, not per contributing robot base | open | rammp-org/ramms-core#28 |
| Input devices: per-user stick profiles (curves, dead zones), the custom 3-axis joystick and a space mouse | not started | the drive stick is already one 3-D action for them ([Controls and input](controls.md#keys-and-gamepad)) |
| The Gen1 MuJoCo pawn's input map binds no `sim.*` keys (pause, reset, step, debug toggles are on the HUD only) | open | [Controls and input](controls.md#keys-and-gamepad) |
| The stand-alone Kinova pawns have no control surface, so the HUD and ramms-tools cannot reach them | open | [Controls and input](controls.md#the-robots-and-what-they-offer) |
| Robot control over RTPS, Milestone 1 left: a gamepad run of rammp-drive's `drive_node` on Windows and Linux; a macOS gamepad backend | open | [Robot control over RTPS](robot_control_plan.md#milestones) |
| Robot control over RTPS, Milestones 2 to 6: self-levelling and curb traversal as libraries that RammsCore links, the legs' and lifts' topics, RAMMS as the whole base, the robots, sim time | planned | [Robot control over RTPS](robot_control_plan.md#milestones) |
| The motor boards cover the drive axes only: no front casters, no `MotorTuning` | open | [Driving the chair over RTPS](remote_and_scripting.md#driving-the-chair-over-rtps-the-motor-boards) |
| A constraint-component backend, for robots built from parts joined by `PhysicsConstraintComponent`s | not started | [Robot pawns and game modes](robot_pawn.md#building-a-robot-from-parts) |
| World generation places a pawn by its own simulating parts; parts in child actors would need `TeleportRobot()` | not started | [Robot pawns and game modes](robot_pawn.md#building-a-robot-from-parts) |

## Sensing and cameras

([Camera segmentation](camera_segmentation_plan.md))

| Item | Status | Where |
|---|---|---|
| Instance ids beside the class masks (class mask plus depth, matched against instance bounds) | not started | [Why not instance ids (yet)](camera_segmentation_plan.md#why-not-instance-ids-yet) |
| Stencil coordination: the project reserves no `ReservedStencilValues`, and the camera projector's stencil 1 is the `Person` class | open | [Left open](camera_segmentation_plan.md#left-open) |
| A rendered segmentation test (known stencils on known actors land on their pixels) | not started | [Left open](camera_segmentation_plan.md#left-open) |
| Measure what project-wide `r.CustomDepth=3` costs the ToF, sonar and Lumen | not recorded | [Left open](camera_segmentation_plan.md#left-open) |
| Glass and water take the class of what is behind them | open | [Left open](camera_segmentation_plan.md#left-open) |

## World generation and content

| Item | Status | Where |
|---|---|---|
| A robot crossing exported curbs on MuJoCo, compared with Chaos and with the height field (RAMMP Gen1's public MuJoCo pawn can do it) | not measured | [World generation MuJoCo export](worldgen_mujoco_export.md#left-open) |
| World export cost: every recompile pays the full world compile (11.7 s on the graded downtown); `bGenerateOnBeginPlay` levels compile twice; step cost with thousands of geoms not measured | open | [World generation MuJoCo export](worldgen_mujoco_export.md#left-open) |
| CoACD for concave parts; movable props (phase 4); MuJoCo seeing moving traffic | not started | [World generation MuJoCo export](worldgen_mujoco_export.md#left-open) |
| Per-surface friction on Chaos, to match the MuJoCo export (procedural pieces get no physical material) | not started | [World generation MuJoCo export](worldgen_mujoco_export.md#left-open) |
| Export seams: flush parts whose union is not convex, flush hulls in different pieces, hulls against height fields; their effect on a crossing not measured | open | [World generation MuJoCo export](worldgen_mujoco_export.md#left-open) |
| The export in a package (the complex-as-simple hulls read cooked collision); the Newton backend gets none of the export | untested; not started | [World generation MuJoCo export](worldgen_mujoco_export.md#left-open) |
| Episode driver with domain randomisation (a seed, regenerate, randomise, step, observe) | not started | [Scene generation and episodes](mujoco_sim_roadmap.md#scene-generation-and-episodes); [Parallel simulation](PARALLEL_SIM_PLAN.md) |
| Dojo furniture: merge or close the importer fixes; simulation-test the joint signs of all 66 Blueprints; furniture on MuJoCo levels | open | rammp-org/ramms-sim#54; [Dojo articulated furniture](dojo_asset_pipeline.md#left-open) |
| Pick one home for the Dojo Blender scripts, now duplicated here and in ramms-blender-plugin, and record where `dojo.blend` lives | open | [Dojo articulated furniture](dojo_asset_pipeline.md#left-open) |

## Headless runs, packaging and streaming

([Parallel simulation](PARALLEL_SIM_PLAN.md), [Pixel Streaming](PIXEL_STREAMING.md))

These are the simulator's. Streaming the operator's screen from the chair's Jetson is done, in
RammpUI, and has been tested on the Jetson; see
[RammpUI: the operator interface](PIXEL_STREAMING.md#rammpui-the-operator-interface).

| Item | Status | Where |
|---|---|---|
| Phase 1 on an x86_64 Linux node with RT cores, in the container (done on Windows, and on a Jetson without ray tracing) | not started | [Phase 1](PARALLEL_SIM_PLAN.md#phase-1-one-headless-instance-checked-end-to-end) |
| Phases 2 to 4: a launcher for several instances per node (they run side by side: [walkthrough](parallel_headless.md)), SLURM templates and data collection, training-loop integration | not started | [Phases](PARALLEL_SIM_PLAN.md#phases) |
| Headless instances render their main view flat out, also when no client asks for a camera: cap it, or leave it out | open | [Phase 2](PARALLEL_SIM_PLAN.md#phase-2-several-instances-per-node) |
| Build the container image from `containers/ramms.def` (which has the fixes of rammp-org/ramms-sim#32) and run it | not done | [Current capabilities](PARALLEL_SIM_PLAN.md#current-capabilities) |
| After a bridge client hands a robot back, RAMMS's standstill hold has wound up and pushes the wheels against their own brake until the next drive command | open | rammp-org/ramms-mujoco-support#31 |
| RAMMP Gen1's `arm_wrist` camera mostly sees the inside of its own housing (over the bridge, on Windows and the Jetson) | open | [Phase 1](PARALLEL_SIM_PLAN.md#phase-1-one-headless-instance-checked-end-to-end) |
| Remote Control in LinuxArm64 packages: the engine's plugin leaves its web server out (RammpUI's packages have it) | open | [Phase 1](PARALLEL_SIM_PLAN.md#phase-1-one-headless-instance-checked-end-to-end) |
| The bridge says nothing about whether a robot has finished starting up | open | [Determinism](PARALLEL_SIM_PLAN.md#determinism) |
| No native `package_linux.sh` run, and no x86_64 Linux package since 2026-07-17 | open | [Current capabilities](PARALLEL_SIM_PLAN.md#current-capabilities) |
| Live viewing of cluster instances over Pixel Streaming: the launcher option, a signalling container, the TURN decision, a portal | not started | [Live viewing](PARALLEL_SIM_PLAN.md#live-viewing-of-cluster-instances) |
| Pixel Streaming on Linux has not been run; several viewers of one stream not tried; no booth kit (view-only frontend, SFU, compose file) | not done | [Pixel Streaming](PIXEL_STREAMING.md#multiple-viewers-and-demos) |
| Pixel Streaming on a Mac: a Mac package not tested since 2026-09-11; H264 through VideoToolbox not confirmed (VP8 works) | untested | [Pixel Streaming](PIXEL_STREAMING.md#packaged-build-gotchas-mac-test-campaign-2026-08-19) |
| Report the `FVideoProducerBackBuffer` window-filter bug to Epic | not recorded | [Background](PIXEL_STREAMING.md#background-why-the-video-went-black) |
| Offer our URLab fork's `-URLabCtrlPort` / `-URLabInfoPort` upstream | not recorded | [Open questions](PARALLEL_SIM_PLAN.md#open-questions) |

## Decisions needed

| Question | Where |
|---|---|
| Does the HMI (rammp-ui) move from `IRammsRobotController` to the control surface, or does the interface get an adapter onto it? | [UI panels and input](ui_input_refactor_plan.md#left-open) |
| What is the LinuxArm64 RAMMS package for? It runs headless on a Jetson, several at once, but without ray tracing | [Open questions](PARALLEL_SIM_PLAN.md#open-questions) |
| Do caregivers or clinicians need sessions of their own, rather than the mirror of the operator's screen that RammpUI's UI stream gives? On Windows that could be Pixel Streaming 2 | [Pixel Streaming](PIXEL_STREAMING.md#rammpui-the-operator-interface) |
| Remove `ChaosVehiclesPlugin` from `Ramms.uproject` again, or keep it on purpose? A branch merge re-enabled it after the vehicle template went, and nothing uses it | [Robot pawns and game modes](robot_pawn.md#the-chaos-chairs-physics-and-what-changed-from-the-vehicle-template) |
| The arm gravity feed-forward's default (on, as on the real arm, is proposed) | [Arm: gravity compensation](mujoco_sim_roadmap.md#arm-gravity-compensation) |
| The dataset format for collection (LeRobot, RLDS, zarr): pending the research team | [Open questions](PARALLEL_SIM_PLAN.md#open-questions) |
| Pixel Streaming signalling for cluster instances: one port per instance, or one process multiplexing streamer ids; and whether a TURN server is needed | [Open questions](PARALLEL_SIM_PLAN.md#open-questions) |
| Where an articulated rider lives: RammsHumanPhysics, or welded into each robot's MJCF beside the seat | [Rider and seat](mujoco_sim_roadmap.md#rider-and-seat) |

## Housekeeping

Small fixes outside the docs, found while reviewing them:

- `Scripts/pie_tests/base_component/` (`make_pawns.py`, `make_assets.py`, `make_test_map.py`,
  `run_mj_full.sh`) builds the private lift-drive pawns from public code; move those builders into
  the private plugin.
- ramms-blender-plugin's `docs/dojo_asset_pipeline.md` is stale on the Unreal side (UE 5.7, port
  6776, `/Game/DojoParts`, RammsMujocoPhysics, 65 Blueprints);
  [Dojo articulated furniture](dojo_asset_pipeline.md) supersedes it there.
- The RammsCore README's Mobility table lacks the holonomic drive, the 5-bar linkage, the drive
  mode selector, the seat and the curb controllers.
- `RammsDriveModeSelector.cpp` (around line 736) still names the retired `ramms-controllers`
  extraction as coming.
- `Scripts/pie_tests/base_component/control_surface_check.py` (line 59) still names
  `RammsUISubsystem`, now `URammsControlSurfaceRegistry`.

## Not planned

- **Controllers extraction (`ramms-controllers`): retired 2026-12-09.** The plan (2026-09) was to
  move the drive and 5-bar controllers out of RammsCore into a plugin of their own. Since then,
  RammsCore's own curb, level-assist, seat and drive-mode code has come to depend on them, so a
  separate plugin would need those to move too, or would make a dependency cycle. The dependency
  problem the plan was for (RammsCore taking the whole RammsUI plugin to reach the control model)
  was solved by making RammsControl its own plugin (rammp-org/ramms-ui#37). Its first step, input
  that drives the control surface rather than controller classes, landed in rammp-org/ramms-core#25
  and rammp-org/ramms-access#2.
- **A separate `rammp-stream` repository** for streaming the operator's screen. RammpUI streams its
  screen itself, from the Jetson to browsers on the robot's network, and that is done and tested on
  the Jetson ([RammpUI: the operator interface](PIXEL_STREAMING.md#rammpui-the-operator-interface)).
