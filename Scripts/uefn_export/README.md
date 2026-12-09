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
| `preview` | Blender | Renders the robot and six moments of each crossing, to check by eye |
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
- **Game:** about 25k triangles and under 20k vertices.
- **Hi:** about 100k triangles.

Both use the same 18 flat-colour materials, with no textures. All FBX files are in centimetres on Unreal's axes:
Blender's scene unit scale is 0.01, so they import at 1:1. The game detail level is a first pass. The CAD's many
small loose parts do not decimate cleanly, so it needs another pass, for example simplified wheels and sensors, or
a normal map baked from Hi.

## The Verse device

`verse/rammp_gen1_chair_device.verse` (a draft, not yet compiled in UEFN) works over:
- the kit's seven props;
- a Chair device that carries the rider;
- four Input Trigger devices, held to drive;
- a HUD Message device.

It drives the chair as a two-wheel-drive base on level ground and spins the wheels. For the curbs, each curb the
chair should cross needs a marker: an invisible prop at the bottom of the face, on the road, with +X pointing onto
the sidewalk. Driving up to a marker square on (within 10°, the real Gen1's limit) plays the recorded crossing. The
crossing snaps the chair to the clip's start pose first. Further off square, the HUD says why it will not cross.

Before building on it, try these in a test island:
- whether a seated player stays seated while the chair device is teleported every frame;
- whether `TeleportTo` every frame looks smooth to the other players, or needs `MoveTo` or Scene Graph's keyframed
  movement instead;
- whether `Character.Move` (`/Fortnite.com/Input`) reaches Verse while the player is seated. It would give an
  analogue stick instead of four buttons.

Limits:
- **No physics:** no collision, and it drives level only.
- **Fixed crossings:** the clips fit only the recorded curb's height (15.2 cm at S0), with a straight face and
  level ground on both sides.

## Tests

```
python -I Scripts/uefn_export/tests/test_gen_verse_data.py
```

The rotator conversion (Unreal's yaw, pitch and roll from a quaternion), the Verse literals, and the generated data's
layout and face distances. The Blender and editor steps are checked by `preview` and `check`.
