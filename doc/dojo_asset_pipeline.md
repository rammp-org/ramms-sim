# Dojo articulated furniture

**Status (2026-12-09): the imported furniture ships; the importer's fixes are in an open PR; the MJCF and USD outputs are untested.** Added 2026-08-01 (rammp-org/ramms-sim#27, rammp-org/ramms-assets#3). The importer fixes wait in rammp-org/ramms-sim#54, open since 2026-09-20. The Blender half (the exporter, the annotate pass, the `dojo_*` joint properties) lives in [rammp-org/ramms-blender-plugin](https://github.com/rammp-org/ramms-blender-plugin), documented in its [docs/dojo_asset_pipeline.md](https://github.com/rammp-org/ramms-blender-plugin/blob/main/docs/dojo_asset_pipeline.md). For articulated household assets on MuJoCo or Chaos, the tested route is SimReady: RammsWorldGen's README, [Articulated SimReady assets in MuJoCo](https://github.com/rammp-org/ramms-worldgen#articulated-simready-assets-in-mujoco).

Household assets with doors and drawers a robot should open (cabinets, fridges, microwaves, stoves) are authored in Blender as static parts plus a joint spec per mover (`{type: revolute|prismatic, axis, pivot, limits}`, in `rig_manifest.json` and as `dojo_*` properties on the parts), exported, and assembled in Unreal from that spec.

## What ships

- 66 Blueprints, `BP_<asset>`, in the RammsAssets plugin under `/RammsAssets/Furniture/DojoParts/Blueprints`: cabinets and kitchen cabinets, fridges, microwaves, stoves, and small kitchen props (pots, pans, dishes, cutlery, toasters, blenders). Meshes, textures and the `MI_<asset>_<group>` instances of `M_Dojo_Master`, `M_Dojo_Master_Glass` and `M_Dojo_Master_Masked` are beside them.
- Each Blueprint is a Chaos rig: one simulated `StaticMeshComponent` per rigid part and one `PhysicsConstraintComponent` per joint. A revolute joint is twist-limited with frame X on the hinge axis; a prismatic joint is limited along linear X, its frame shifted half the travel so the motion runs from closed to open.
- Collision is `UCX_` boxes, one per connected mesh island of a part. The furniture is built from panels, so a drawer is a bottom and four walls and can hold objects.
- `Content/Maps/Map_Dojo` places several of them (fridge, kitchen cabinets, microwaves, mini-fridge).

The joint signs were reviewed, not simulation-tested across all 66. If a door opens the wrong way, flip that mover's `dojo_limits` sign in Blender (`[0, 120]` to `[-120, 0]`) and re-export, or adjust the constraint in the Blueprint for a quick test.

## Re-importing an export

`Scripts/ue_import_dojo_parts.py` imports a static-parts export: one folder per asset with `<asset>__root.fbx` and one FBX per mover (origin at its pivot), the baked BaseColor/ORM/Normal textures and `rig_manifest.json`. The exporter's `CONFIG["export_mode"]` must be `"static_parts"`; its default is `"skeletal"`. Run the importer in the editor (Tools > Execute Python Script) or push it over Python remote execution:

```
python Scripts/editor_remote_exec.py --file Scripts/ue_import_dojo_parts.py
```

(`editor_remote_exec.py` finds the editor on multicast 239.0.0.1:6766.) Two settings at the top of the script:

- `SOURCE_DIR`, the export folder. On main it is a hardcoded path on one machine; rammp-org/ramms-sim#54 reads it from `unreal._ramms_dojo_export_dir` or `RAMMS_DOJO_EXPORT_DIR` instead. That PR also fixes stale subobject handles that silently flatten the Blueprint's hierarchy, a missing texture key that imports the asset's folder, and the Interchange flag left off after the run.
- `DEST_DIR`, `/Game/DojoParts` on main and in #54. The shipped copy is `/RammsAssets/Furniture/DojoParts`, so to update it, set `DEST_DIR` to that path and delete its `Meshes` and `Blueprints` first (gotcha 3). The default makes a second copy under `/Game`.

The masters are built on the first run if they are missing (parameters `Tint`, `RoughnessScale`, `MetallicScale`, glass `Opacity`; the masked master is for alpha-cutout cutlery).

### Importer gotchas

Hard-won; do not simplify them away.

1. **Interchange ignores the `FbxImportUI` options and the `UCX_` meshes.** The script sets `Interchange.FeatureFlags.Import.FBX 0` to route through the legacy FBX importer. This was found on UE 5.7; on 5.8 the CVar still exists and defaults to 1 (checked in #54), but the Interchange behaviour was not re-tested.
2. **The legacy importer defaults `convert_scene_unit` off** and reads the metre-unit FBX as centimetres, everything 100 times too small. The script turns it on.
3. **Reimporting over an existing asset reuses the settings stored on that asset** and ignores new task options. If import options change, delete the destination's `Meshes` and `Blueprints` and import fresh.
4. **Revolute signs**: UE's twist about the `make_rot_from_x` frame matches the Blender-space rotation sign directly (found on CabinetB's french doors); do not negate the range.

Coordinates: the exporter writes metres, Z up; manifest positions and axes map to Unreal as `ue = (x, -y, z) * 100`.

## MJCF and USD outputs

The exporter can also write `<asset>_mjcf.xml` (bodies, `hinge`/`slide` joints with ranges, box collision geoms, OBJ visual geoms, an `<inertial>` per part from `dojo_mass`) and `<asset>.usda` (UsdPhysics articulation, rigid bodies, box colliders, revolute and prismatic joints, axes snapped to the dominant world axis). Neither has been loaded in RAMMS, and no export is committed. MuJoCo in RAMMS is URLab with RammsMujocoSupport (the `RammsMujocoPhysics` plugin is an empty placeholder); an MJCF would enter a level through URLab's MJCF import as an `AMjArticulation`, the way the SimReady assets do. RammsNewtonPhysics steps URLab's model and reads no USD, so the `.usda` is only for tools outside the sim. The Blueprints above are Chaos rigs, not URLab articulations, so they are not part of a MuJoCo scene.

## Left open

- Merge or close rammp-org/ramms-sim#54.
- Simulation-test the joint signs of all 66 Blueprints.
- Furniture on MuJoCo levels: import the MJCF outputs, or convert the Blueprints to URLab articulations.
- Where the source `dojo.blend` lives is not recorded.
- The legacy skeletal mode's Unreal importer (`ue_import_dojo.py`) is in no branch of this repository; `UCabinetPhysicsTools::CreateBoxPhysicsAsset` (`Source/Ramms/Furniture/CabinetPhysicsTools.h`), which builds box physics assets for those skeletal meshes, remains.
- `Scripts/dojo_articulated_export.py` and `Scripts/dojo_scene_fixes.py` are copies of ramms-blender-plugin's `pipeline/` files, identical on 2026-12-09: pick one home for them.
- ramms-blender-plugin's `docs/dojo_asset_pipeline.md` is stale on the Unreal side (UE 5.7, port 6776, `/Game/DojoParts`, RammsMujocoPhysics, 65 Blueprints); for the Unreal half this page supersedes it.
