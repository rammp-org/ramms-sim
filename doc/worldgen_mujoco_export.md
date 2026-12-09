# World generation MuJoCo export

**Status (2026-12-09): built (phases 1 to 3); CoACD, movable props and Newton are open.** The exact export landed 2026-11-15 (rammp-org/ramms-worldgen#11, rammp-org/ramms-mujoco-support#19, rammp-org/ramms-sim#141): MuJoCo sees a generated level's surfaces, curbs, ramps and props as boxes, convex hulls and height fields, so curb faces and millimetre lips stay vertical steps. The living references are RammsWorldGen's README, [Collision shapes](https://github.com/rammp-org/ramms-worldgen#collision-shapes), and RammsMujocoSupport's README, [Generated worlds in MuJoCo](https://github.com/rammp-org/ramms-mujoco-support#generated-worlds-in-mujoco).

## Problem

RammsWorldGen levels had Unreal (Chaos) collision only. A robot simulated by MuJoCo through URLab ignored curbs, ramps, steps, walls and props, because nothing handed that geometry to the MuJoCo spec. A generated level's collision comes from three sources, all static: PCG static-mesh spawners (instanced palette meshes, with their own simple collision or complex as simple), PCG foliage (`NoCollision`) and `ARammsProcPiece` actors (slabs, curbs, curb ramps, steps, ramps, walls, doors, bollards, planters, trees, roofs, graded ground), whose GeometryScript meshes collide complex as simple but are built analytically from `UPROPERTY` sizes.

URLab's `UMjQuickConvertComponent` did not fit: it merges every static-mesh component of one actor into one body, reads an instanced mesh as one mesh and ignores its instances, emits only mesh geoms, and caches per actor name, so an asset placed many times would be decomposed many times. URLab had no helper turning `AggGeom` boxes, spheres or capsules into MuJoCo primitives.

## Heightfield baseline (phase 0, 2026-10-20)

URLab's `AMjHeightfieldActor` raycasts the level's collision inside a box into a world-body height field, with no new code. On a test copy of `Map_Gen_MainStreet` (a 20 m square at 512 samples, about 4 cm cells, around a curb ramp with a 15 cm rise) a MuJoCo robot climbed the ramp and drove off a curb edge. Against the true Unreal surface at 20,000 random points, 99.8 % were within 0.5 cm and the ramp profile within 0.4 cm. The only error was at vertical faces: the 15 cm curb face became a slope one cell (3.9 cm) wide, about 75 degrees. A wheel meeting that slope is pushed up, which a vertical face does not do, so curb crossings on a height field are optimistic, and one fine grid covers only a small area. For those reasons the exact export was chosen over the height field on 2026-11-14.

## Decisions

- **Dependency direction**: `RammsMujocoSupport` depends on `RammsWorldGen`, which stays free of URLab. The world's collision is a backend-neutral list of world-space `FRammsCollisionShape`s (`RammsCollisionShapes.h`: box, convex points, height grid, sphere, capsule, each with a surface), from `ARammsWorldGenerator::GatherCollisionShapes`, instead of the `GetCollisionParts` accessor the sketch proposed.
- **One code path, no refactor**: a piece runs its own builder into a scratch mesh with a capture open, and every primitive appended through `Box()`, `Hull()` or `Grid()` reports itself, so the Chaos mesh and the exported shapes cannot drift apart.
- **Contacts among scenery are free**: every geom on MuJoCo's world body welds to body 0, and MuJoCo never tests two geoms of one weld body, so static scenery needs no `contype`/`conaffinity` setup. The broadphase still sorts every geom.
- **Flush neighbours are one solid**: separate geoms meeting at a seam give a body crossing it a contact on the far geom's edge whose normal leans sideways (measured 2 mm into two flush pavers: 0.28 of a 5 cm sphere's normal, 0.19 of a 10 cm wheel's, all of a roller pad's). Flush parts of one surface with a convex union are merged into one box or hull, and flush neighbouring boxes are merged (`RammsCollisionShapes::MergeFlushBoxes`). A real lip, a gap or another surface keeps its step.
- **Curb ramp flares are height grids, not wedges**: a flare's top is twisted (neither convex nor concave). Exact convex parts would be one prism per triangle, hundreds per flare; two wedges would change the surface the robot drives on. A height grid over the mesh's own vertices is exact in one geom, once the mesh splits its cells along MuJoCo's diagonal (`MatchHeightGridDiagonals`; a mismatch was up to about 4 mm on a 15 cm flare).
- **Static meshes export their Chaos simple collision**, per instance through the engine's scaling rules (`FK*Elem::GetFinalScaled`), cached per asset. A complex-as-simple mesh becomes the convex hulls of its connected parts (`AppendComponentHulls`, at most 64 per mesh). CoACD was not used.
- **Friction per surface** (from the segmentation label, else a physical material's name, else the piece kind): hard surfaces and `Default` are 1.0, as the flat slab they replace was. MuJoCo gives an equal-priority pair the larger sliding friction, so a softer surface lowers a contact only as far as the robot geom's own friction, and a higher-priority robot geom keeps its own parameters.
- **When it runs**: `URammsPhysicsEngineSubsystem` adds one `ARammsMjWorldGenContributor` per generator on a MuJoCo level (none where the level has an `AMjHeightfieldActor`, unless `ramms.mj.WorldShapes 2`), and the flat fallback slab is left out when the world supplies ground. A regeneration (`OnWorldGenerated`) recompiles through `AAMjManager::CompileModel`, which keeps robot state and keeps the old model if the compile fails.

## Phases

| Phase | Status | Notes |
|---|---|---|
| 0. Heightfield baseline | done 2026-10-20, superseded | Kept only for levels that place an `AMjHeightfieldActor` |
| 1. Procedural pieces and ground, contributor, subsystem, recompile on regeneration | built | The target run (drive the Map_Gen_MainStreet curbs under MuJoCo and compare) is not done |
| 2. Instanced and static meshes | built, without CoACD | A concave connected part is solid inside its hull |
| 3. Friction | built for MuJoCo | Procedural pieces get no physical material, so Chaos uses engine-default friction on them |
| 4. Movable props (opt-in tag, free-joint bodies with mass) | not started | |

## Measured

PIE on MuJoCo, after the review fixes: `Map_Gen_MainStreet` exports 1160 geoms and compiles in 186 ms. `Map_Gen_GradedDowntown` exports 9237 geoms (749 boxes, 70 of them flat hulls; 8456 meshes over 4939 shared assets; 32 height fields), authored in 133 ms (gather 48 ms), compiled and bound in 11.7 s. Before the fixes it was 7532 geoms in 7.3 s; the difference is one hull per connected part instead of one hull over a mesh's gaps. The tests (`Ramms.WorldGen.CollisionShapes.*`, `Ramms.MuJoCo.WorldGenExport.*`) are listed in the two READMEs.

## Left open

- A robot crossing exported curbs, compared with Chaos and with the height field: not measured. RAMMP Gen1 has had a public MuJoCo pawn (`BP_RammpGen1PoweredFront_Ramms`) since 2026-10-31, so the comparison no longer needs a private robot.
- Step cost with thousands of world geoms: not measured.
- Every recompile (a robot spawned, a structural edit) pays URLab's full compile of the world geoms, 11.7 s on the graded downtown, even though the authored spec is reused. `ExportRadius` or `ramms.mj.WorldShapesRadius` is the lever until that is cheaper.
- Levels with `bGenerateOnBeginPlay` compile twice at PIE start: the first compile has no world yet, the recompile on `OnWorldGenerated` brings it in. Avoiding it would need a URLab hook that defers the first compile until generation finishes.
- CoACD, cached per asset plus content hash, for concave parts of complex-as-simple palette meshes.
- Remaining seams: flush parts whose union is not convex, flush hulls in different pieces, hulls against height fields (a flare against its ramp). Their effect on a crossing is not measured, nor whether Chaos bumps on the internal walls between its prisms.
- Chaos friction per surface, to match the MuJoCo export.
- Moving traffic: cars are tagged `RammsDynamic` and skipped, so MuJoCo does not see them.
- Packaged builds: the complex-as-simple hulls read `TriMeshGeometries` (cooked collision); untested in a package.
- The Newton backend gets none of this.
