# Robot pawns and game modes

<sub>[README](../README.md) · [Getting started](getting_started.md) · [Features](features.md) · [Controls and input](controls.md) · [Scripting and remote control](remote_and_scripting.md) · [World generation](world_generation.md)</sub>

What a robot is in the level, which game mode spawns it, and how to start a level with another
robot. Driving, motors, cameras and input all live in components (`RobotBase`, the drive
controllers, `ControlSurface` / `ControlInput`, the camera control, ...; see
[Controls and input](controls.md)); the pawn classes hold the robot's body together.

## The kinds of robot pawn

| Kind | Pawns | What the body is |
|---|---|---|
| Chaos skeletal pawns (`ARammsSkeletalRobotPawn`) | `/Game/Robots/BP_RammpGen1_Ramms` (the RAMMP Gen1 chair with the Kinova arm), `/Game/Robots/BP_RammpGen1_Mujoco` (the same chair carrying a MuJoCo arm) | one skeletal mesh simulating its physics asset |
| URLab articulation pawns (`AMjArticulation` is an `APawn`) | `/Game/Robots/RammpGen1/BP_RammpGen1PoweredFront_Ramms` (RAMMP Gen1 on its own MJCF, with the seat, occupant and Gen3 arm); the RAMMP Gen2 lift-drive pawns in the private `RammsPrivateAssets` plugin | an imported MJCF model, simulated by MuJoCo or by Chaos |
| Plain pawns (`APawn`) | `BP_Kinova_Gen3_Pawn` (the Chaos arm alone), `BP_Gen3_Mujoco` (the MuJoCo arm, `gen3_2f85_fixed`, as a child actor), `ARammsRobotPickerPawn` (the robot picker) | whatever they carry |

### Chaos skeletal pawns

| Class | What it is |
|---|---|
| `ARammsRobotPawn` | Body-agnostic base. Creates no components. Gives a view of the robot as one physical thing across its parts: `GetBody()`, `GetSimulatedParts()`, `GetRobotActors()`, `GetRobotMass()`, `TeleportRobot()`, `ApplySelfCollisionChannel()`. |
| `ARammsSkeletalRobotPawn` | A robot whose body is one skeletal mesh simulating its physics asset: the root `VehicleMesh` plus a seat camera and a chase camera on booms. Parent of `BP_RammpGen1_Ramms` and `BP_RammpGen1_Mujoco`. |

`ARammsSkeletalRobotPawn` keeps the subobject and property names the robots had under the UE
vehicle template they started on (`VehicleMesh` / `Mesh`, `Front Spring Arm` / `FrontSpringArm`,
`Front Camera`, `Back Spring Arm`, `Back Camera`) and the same component defaults, so the
Blueprints' overrides and socket attachments carried over when they were reparented.
`RobotBase`'s `ChaosSkeletalMeshComponentName` points at `VehicleMesh`. The chair's mesh is
`/RammsAssets/Robots/RAMMP/Base/SkeletalMeshes/rammp_gen1` (physics asset
`rammp_gen1_PhysicsAsset`); its root bone is still named `mebot`.

**Edits in play.** A Details-panel change in PIE, or a Python `set_editor_property` that changes a
value, would rerun the owner's construction script and replace every component it made: a robot
carrying an arm in a child actor respawned it unbound. `ARammsRobotPawn` refuses that rerun in a
game world (`RerunConstructionScripts`), as `AMjArticulation` does in the URLab fork
(rammp-org/UnrealRoboticsLab#12, rammp-org/ramms-sim#163). The edited component keeps its new value;
what it read at BeginPlay takes the change at the next play. Test:
`Ramms.RobotPawn.NoConstructionRerunInPlay`.

### URLab articulation pawns

A URLab articulation pawn is a child Blueprint of an imported articulation, so a re-import does not
clobber it: `BP_RammpGen1PoweredFront_Ramms` is a child of
`/Game/Robots/RammpGen1/URL/rammp_gen1_powered_front`, built by
`Scripts/rammp_gen1_mujoco/make_rammp_gen1_pawn.py` from `mujoco/rammp_gen1`. Its `RobotBase` uses
the MuJoCo backend, and its cameras sit on the simulated `chassis` body, because the actor root
does not move with the simulated bodies. `AutoPossessPlayer = Player 0` makes a placed one the
player's robot. A pawn spawned at player login would never be simulated, so the game modes built on
`ARammsMujocoTestGameMode` spawn it before the scene compiles (below).

## Game modes and robot selection

| Game mode | Pawn | Controller | Maps |
|---|---|---|---|
| `BP_RammpGen1GameMode` (the project default, `GlobalDefaultGameMode` in `Config/DefaultEngine.ini`) | `BP_RammpGen1_Ramms` | `ARammsPlayerController` | `Map_Demo`, `Map_RampTest`, `Map_CrowdTest`, `Map_Dojo`, the generated `Map_Gen_*` levels, and every map without an override (`Map_BaseTest`, `Map_CurbTest`, `Map_StairTest`, `Map_DoorTest`, `Map_NewtonTest`) |
| `BP_RammpGen1MujocoGameMode` (a plain game mode: URLab's hotkeys and simulate widget stay on) | `BP_RammpGen1_Mujoco` | `ARammsPlayerController` | `Map_RammpTest_URL` |
| `BP_Gen3_GameMode`; `BP_Gen3_Mujoco_GameMode` (plain, as above) | `BP_Kinova_Gen3_Pawn`, placed in the map; `BP_Gen3_Mujoco` | the engine's default | `Map_ArmTest`, `Map_GraspTest`; `Map_GraspTestURL` |
| `BP_RammpGen1PoweredFrontGameMode` (child of `ARammsMujocoTestGameMode`) | `BP_RammpGen1PoweredFront_Ramms` | `APlayerController` | `Map_RammpGen1Curb_URL` |
| `ARammsRobotGameMode` (the C++ class, as a map's GameMode Override) | the robot chosen at start | the definition's, else `APlayerController` | the public curb maps `/Game/Maps/Curb/Map_Curb_*_URL` and level-assist maps `/Game/Maps/Level/Map_Level_*_URL` |

`ARammsPlayerController` adds optional project-wide input mapping contexts
(`DefaultMappingContexts`) and nothing else: a robot's keys come from its `ControlInput`.

**`ARammsMujocoTestGameMode`** (RammsMujocoSupport) is the base of `BP_RammpGen1PoweredFrontGameMode`
and `ARammsRobotGameMode`. It spawns `DefaultPawnClass` at the PlayerStart before the MuJoCo scene compiles
(`bSpawnDefaultPawnBeforeCompile`), possesses it with a plain `APlayerController`, starts the
simulation as soon as the manager is up (`bStartSimulationOnBeginPlay`, within
`SimulationStartTimeoutSeconds`, 15 s; the scene starts paused by design), hides URLab's simulate
widget once the simulation runs (`bHideSimulateWidget`) and turns off URLab's hotkeys and the
widget's Tab toggle (`bDisableUrlabHotkeys`), whose functions come back as the `sim.*` controls.

**`ARammsRobotGameMode`** (RammsMujocoSupport, a child of `ARammsMujocoTestGameMode`) lets a level
name no robot at all. Robots are `URammsRobotDefinition` data assets kept with each robot's content
(`RobotId`, `Aliases`, `DisplayName`, `PawnClass`, `PlayerControllerClass`, `SpawnOffset`, `Tags`,
...): RAMMP Gen1's is `/Game/Robots/RammpGen1/DA_Robot_RammpGen1` (id `rammp_gen1`, aliases `Gen1`
and `RammpGen1`, written by `Scripts/robots/make_robot_definitions.py`). A robot whose plugin is not
mounted is simply not offered. `URammsRobotCatalog` finds the definitions through the asset
registry and resolves the level's robot from, first that decides:

1. `?Robot=<id|alias|class path>` on the map URL;
2. the `ramms.Robot` console variable (`-RammsRobot=<id>` on the command line sets it);
3. the game mode's `DefaultRobotId`;
4. the project's `DefaultRobotId` (`[/Script/RammsCore.RammsRobotSettings]` in
   `Config/DefaultGame.ini`, `rammp_gen1`; a mounted plugin's own `Config/Game.ini` may set its
   own, as RammsPrivateAssets does);
5. the only robot there is;
6. the picker.

The first two are explicit: `ask` shows the picker, and one that matches nothing shows it with an
error rather than falling back to a default. The game mode adds a `URammsRobotSelectComponent` to the
robot it spawns (`bAddRobotSelectControls`): `sim.robot` stages another robot and `sim.robot.load`
opens the level again with it. `ramms.Robot.Restart <id>` does the same from the console, and
`URammsRobotBridge` from Remote Control.

**`ARammsRobotPickerPawn`** (RammsCore) stands at the PlayerStart when there is no robot to spawn:
a camera over the course and a control surface carrying only the robot choice, so the HUD, Remote
Control and ramms-tools can pick one. Its own keys: the d-pad or the arrow keys step the choice, the
gamepad's A or Enter starts the level with it.

**RTPS.** With RTPS on (`-RammsRtps`, or Project Settings > Game > RAMMS Robot RTPS), the possessed
robot publishes the real robot's base topics, and they move with possession when the picker
switches robots: see [Robot software over RTPS](remote_and_scripting.md#robot-software-over-rtps)
and `Source/Ramms/RammsRobotRtps.h`.

## Building a robot from parts

A base or seat built from Blueprint physics parts, possibly shared with the MuJoCo robots, derives
from `ARammsRobotPawn` directly:

1. Make the chassis a simulating primitive (static mesh, box, ...) and the **root**, so the actor
   follows it. If the root has to be something else, set `BodyComponentName` to the chassis.
2. Add the other parts as simulating components joined by `PhysicsConstraintComponent`s, or put them
   in child actors (`ChildActorComponent`; `bIncludeChildActorParts` counts them as the robot's).
   Components welded to a simulating parent are part of its body and are not separate parts.
3. Turn on `bApplySelfCollisionChannel`: every colliding part, child actors' included, goes on the
   `RobotSelf` object channel and ignores it, so the robot does not collide with itself while the
   world collides with all of it (a constraint only disables collision between the pair it joins).
4. Use `TeleportRobot()` to place or reset it: it moves every part, child actors' and skeletal
   bodies included, keeping their poses relative to the actor.

`Ramms.RobotPawn.Assembly` builds such a robot (a static-mesh chassis, a welded cover, a seat in a
child actor) and checks parts, mass, teleport and self-collision.

Not there yet:
- `RobotBase`'s Chaos backend drives motors on a skeletal mesh's physics-asset constraints. Motors
  on `PhysicsConstraintComponent`s between parts need a constraint-component backend in ramms-core.
- RammsWorldGen holds and places the players' pawns by their own simulating components while it
  regenerates; parts in child actors would need `TeleportRobot()` there.

## The Chaos chair's physics, and what changed from the vehicle template

The chair pawns were children of the UE vehicle template's `AWheeledVehiclePawn` (`ARammsPawn`,
`ARammsSportsCar`) until rammp-org/ramms-sim#78 (2026-10-23). The template did things to the chair's
physics that nobody had set on purpose; they are gone, and the robot simulates exactly its assets:

| | Before | Since |
|---|---|---|
| Root body mass (the `mebot` root body plus the seat, rails, mounts and sensors welded to it) | forced to 50 kg by the vehicle movement's `Mass` | 61.7 kg, measured at the change: 21.9 kg from the physics asset, 39.9 kg of welded parts from their meshes |
| Root angular damping | 3.0, always (the "in the air" damping, and with no wheels it never saw the ground) | the asset's, 0 |
| Flipped | teleported upright after 3 to 6 s on its side | stays where it fell |
| Vehicle sleep logic, drag, tick | `ChaosWheeledVehicleMovementComponent` with no wheels, ticking | none |
| Respawn when destroyed | a `BP_SportsCar_Pawn` at the first PlayerStart | none |
| Keys | `IMC_Vehicle_Default` added by the controller | the robot's `ControlInput` only |

Removed with it: `/Game/VehicleTemplate` (and its `VehicleBasic` map), `/Game/Vehicles/SportsCar`,
`/Game/Vehicles/OffroadCar`, `/Game/Vehicles/PhysicsMaterials`, the sports-car, off-road and
time-trial C++ (`ARammsPawn`, `ARammsSportsCar`, `ARammsOffroadCar`, the wheels, `ARammsGameMode`,
`URammsUI`, `Variant_*`) and the `ChaosVehicles` module dependency. Class redirects in
`Config/DefaultEngine.ini` map `RammsPawn` and `RammsSportsCar` to `RammsSkeletalRobotPawn` for
assets saved elsewhere. The `ChaosVehiclesPlugin` entry, removed by the same change, is enabled in
`Ramms.uproject` again (a later branch merge put it back); no module of the project depends on it.

If the chair needs mass or damping changed, set it on the physics asset (or a `BodyInstance`
override in the Blueprint), where it can be seen. `Scripts/pie_tests/base_component/run_chaos.sh`
checks the chair: drive, turn, constraint motors, control surface, arm, Enhanced Input, HUD,
RammsAccess and the lift controller.

### Arm and gripper masses

The Kinova arm (`gen3_6dof`, which despite the name is the 7-DOF Gen3: base plus 7 links) and the
gripper (`kinova_gripper`, a Robotiq 2F-85) override every body's mass with the link masses of
MuJoCo Menagerie's `kinova_gen3/gen3.xml` and `robotiq_2f85/2f85.xml` (rammp-org/ramms-assets#5),
so the Chaos and MuJoCo robots agree (`mujoco/gen3_2f85` carries the same figures):

| Arm bone | Gen3 link | kg | | Gripper bone (per side) | 2F-85 body | kg |
|---|---|---|---|---|---|---|
| `base_link` | base_link | 1.697 | | `base` | base | 0.777 |
| `link_0` | shoulder_link | 1.377 | | `link_0_*` | driver | 0.009 |
| `link_1` | half_arm_1_link | 1.164 | | `link_1_*` | coupler | 0.014 |
| `link_2` | half_arm_2_link | 1.164 | | `link_2_*` | spring_link | 0.022 |
| `link_3` | forearm_link | 0.930 | | `link_3_*` | follower | 0.013 |
| `link_4` | spherical_wrist_1_link | 0.678 | | `end_*` | pad | 0.0035 |
| `link_5` | spherical_wrist_2_link | 0.678 | | | | |
| `link_6` | bracelet_link (vision) | 0.500 | | | | |

That is 8.19 kg of arm and 0.90 kg of gripper (Kinova lists 8.2 kg for the 7-DOF arm, Robotiq
0.925 kg). Centres of mass and inertia still come from the bodies' boxes. Before this the boxes gave
11.3 kg and 1.15 kg, and the 90 cm `ArmWorkspaceTrigger` sphere on `link_1` (query-and-probe, so
welded in as if it were solid) added 411 kg to that link. The trigger is now query-only, which
keeps it out of the body while it still overlaps `Interactable` objects.

The chair Blueprint uses the trigger for a reach: when an actor tagged `Target` (`Map_Demo`'s two
buttons) comes into it, arm teleop goes off and the end effector goes to the button's pose
(`SetArmTargetActor`). The arm comes back to teleop through `Retract Arm` (then
`On Joint Targets Reached` runs `EnableArmTeleop`) 1 s after the reach lands, or as soon as the
button leaves the trigger, or 8 s after it came into range if the reach still has not landed (a
pose the arm cannot match). While teleop is off the control surface refuses `arm.*` and
`gripper.*`.
