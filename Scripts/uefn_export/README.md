# RAMMP Gen1 for UEFN

Exports RAMMP Gen1 for Unreal Editor for Fortnite (UEFN), and a Verse device that drives it. The export holds:
- the base with its seat, sensors, and the Kinova Gen3 arm stowed, with a Robotiq 2F-85 gripper;
- the base's curb crossings, recorded from the MuJoCo simulation and played back.

UEFN takes neither C++, plugins nor custom vehicle physics, so the robot goes in two forms:
- **a kit**: the body and its six wheels as static meshes, which `verse/rammp_gen1_chair_device.verse` moves as a
  kinematic chair. At a curb it plays the recorded crossing as keyframes. This can be published today.
- **a skeletal mesh with the crossings as animations**: every simulated body is a bone, so the lifts, caster arms
  and linkages move. Playing skeletal animation from Verse is still experimental in UEFN (44.00). Use it for video,
  or an animated mesh device, until it can be published.

## Running it

The steps that run in the editor talk to an editor of this project through `Scripts/editor_remote_exec.py`. Start
the editor with the glTF exporter on and Live Coding off. The command line switch leaves `Ramms.uproject` alone:

```
UnrealEditor Ramms.uproject -EnablePlugins=GLTFExporter -NoLiveCoding
```

Then:

```
python Scripts/uefn_export/uefn_export.py record   # drive S0 of the curb showcase and record it (needs ramms-tools)
python Scripts/uefn_export/uefn_export.py all      # export, build, verse, preview, check
```

| Step | Where | What it does |
|---|---|---|
| `record` | editor | Plays `/Game/Maps/Showcase/Map_CurbShowcase` with `rammp_gen1` at `S0`, turns curb assist on and holds the stick forward until the robot is past the far edge, recording every visible part each frame (`Scripts/record_transforms.py`). Keep the editor's window in front: in the background it runs at a few frames a second, and the held stick lapses |
| `export` | editor | Exports every recorded mesh as glTF. The seat, mounts and sensors are exported with their materials baked. The simulated parts take their colours at runtime, so they are exported bare |
| `build` | Blender 5 | `blender/assemble.py` places the parts at the first frame, welds them and merges look-alike materials. `blender/build.py` then: simplifies to two detail levels; builds the kit, the skeleton and the clips; writes the FBX files and the kit's keyframes |
| `verse` | Python | `gen_verse_data.py` writes `verse/rammp_gen1_curb_data.verse` from the keyframes |
| `preview` | Blender | Renders the robot at each LOD and six moments of each crossing, to check by eye (after `verse`, which places the curb) |
| `check` | editor | Imports the FBX files into a scratch folder, prints their sizes and how far each clip moves the robot, and deletes the folder |

Options:
- `--work` puts the output somewhere other than `Saved/UEFN/`.
- `--station`, `--curb-cm` and `--robot` record another station.
- `--up T0 T1` and `--down T0 T1` give the clips' windows by hand. By default they come from the chassis's height:
  the climb runs from setting off to reaching the curb's height, the descent from there back to the start's.
- `--blender` points at Blender, or set `BLENDER`.

Recording a different robot means changing `group_of()` and the wheel names in `build.py`.

## What it writes (`Saved/UEFN/out/`)

| File | What it is |
|---|---|
| `Kit_<LOD>_Body.fbx` | The robot without its wheels, origin on the ground under the chassis, facing +X |
| `Kit_<LOD>_<wheel>.fbx` | Each wheel, pivoted at its centre: `drive_wheel_l/r`, `front_omni_l/r`, `rear_omni_l/r` |
| `SK_<LOD>_RAMMP_Gen1.fbx` | The skeletal mesh: a static `root`, and one bone per moving body, rigidly skinned |
| `A_RAMMP_Gen1_CurbUp.fbx`, `A_RAMMP_Gen1_CurbDown.fbx` | The crossings, from rest, with the motion in the bones (the root stays put) |
| `curb_keyframes.json` | The crossings at 10 Hz for the kit: the body in its start frame, each wheel in the body's |
| `rammp_gen1_uefn.json` | Triangle and vertex counts, wheel pivots and radii, clip lengths, where each clip ends, and where the curb face is from each clip's start |
| `preview_*.png` | The previews |

LODs:
- **Full:** every part as modelled (about 157k triangles), but the camera sensors, which are capped at 3k. Use this
  one in UEFN with Nanite on (UEFN's importer turns it on for these meshes). Tested in UEFN and clean.
- **Hi:** about 100k triangles, decimated.
- **Game:** about 25k triangles and under 20k vertices, decimated.

All three use the same 18 flat-colour materials, with no textures. All FBX files are in centimetres on Unreal's
axes: Blender's scene unit scale is 0.01, so they import at 1:1. The decimated levels tear: the CAD's many small,
open parts do not collapse cleanly, so they show holes and warped faces. Use them only where Nanite is not
available.

## Setting it up in UEFN

Tested in UEFN 44.00 on a test island.

1. **Import the kit.** Import `Kit_Full_Body.fbx` and the six `Kit_Full_<wheel>.fbx` as static meshes, as
   `SM_Gen1_Body`, `SM_Gen1_DriveWheelL`, and so on. Make sure Nanite is on for each.
2. **Add the Verse.** Add both `.verse` files from `verse/` to the project and build Verse.
3. **Make the chair's entities.** Placed static meshes are not `creative_prop`s at runtime and cannot be moved from
   Verse, so the chair is made of Scene Graph entities. Make seven:
   - **Body:** its mesh component (`SM_Gen1_Body`), a `keyframed_movement_component`, and `rammp_gen1_body`.
   - **Each wheel:** its mesh component, a `keyframed_movement_component`, and its marker component
     (`rammp_gen1_drive_wheel_l`, ...). Make the wheels children of the body.
   - **Collision:** turn `collidable` and `queryable` off on all seven mesh components. The device checks for
     obstacles itself, and the meshes would otherwise block the camera.
4. **Mark the curbs.** For each curb the chair may cross, make an entity at the bottom of the face, on the road, with
   +X pointing onto the sidewalk, and add `rammp_curb_marker` to it. It can carry a small mesh, with collision off.
5. **Place the devices.**
   - **Chair** device, with Chair Model set to Invisible.
   - **Four Input Trigger** devices on Creative Input 7 (Forward/Back) and 8 (Left/Right), with Axis Direction
     Positive or Negative, and Show on HUD off.
   - **HUD Message** device.
   - **Orbit camera** device, with Add to Players on Start off, Distance 350, Offset Y 0 and Priority 10.
   - **`rammp_gen1_chair_device`**, with the chair, the four inputs, the HUD message device and the camera
     assigned.

## The Verse device

`verse/rammp_gen1_chair_device.verse` finds the chair's parts and the curb markers by their marker components. It
drives the chair while a player sits in it:
- **Steering:** only the seated rider's inputs count (the input devices fire for every player). W and S drive. While driving, the chair turns toward where the rider looks (`LookToSteer`), at up to
  60°/s, so the mouse steers. A and D turn it in place.
- **Smoothness:** every 0.1 s it plans the next step and plays it as a short keyframed move, which clients
  interpolate. The wheels spin the same way. The seat and the camera follow with `MoveTo`.
- **Obstacles:** before each step it sweeps a box the chair's size along the move, and it stops at anything
  wall-like.
- **Ground:** probes under its corners keep it on the ground and stop it at an edge, or at a step or drop of more
  than `MaxStep` (6 cm).
- **Curbs:** driving up to a curb marker square on (within 10°, the real Gen1's limit) plays the recorded crossing.
  Facing the curb but further off square, the HUD says why it will not cross. A marker covers `CurbWidth` (4 m) of
  curb, centred on it: use one marker per 4 m, or raise `CurbWidth` on the device to the curb's length.

Limits:
- **Scene Graph only:** Verse can only sweep and probe against Scene Graph geometry; there is no general world
  trace. Ordinary placed meshes and terrain are invisible to it. The chair drives over them at a constant height and
  passes through their walls. Build the drivable area and its obstacles as entities.
- **Fixed crossings:** the clips fit only the recorded curb's height (15.2 cm at S0), with a straight face and
  level ground on both sides. A crossing still moves the chair every frame, not in keyframed steps, so it is less
  smooth than driving.
- **Camera:** Fortnite's camera devices do not follow a Verse-driven turn smoothly. A camera locked to the chair's
  heading snaps between headings, which is why the mouse aims it and the chair follows.

## Tests

```
python -I Scripts/uefn_export/tests/test_gen_verse_data.py
```

The rotator conversion (Unreal's yaw, pitch and roll from a quaternion), the Verse literals, and the generated data's
layout and face distances. The Blender and editor steps are checked by `preview` and `check`.
