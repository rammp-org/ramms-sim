# A RAMMP Gen1 to train on

Training runs thousands of robots at once on the GPU ([the plan](../../doc/batched_training_plan.md)). RAMMS's own RAMMP Gen1 is heavy for that: 120 of its 170 degrees of freedom are the omni wheels' rollers. This folder turns any scene with that robot into one that is 15 times as fast and drives, climbs curbs and picks things up the same way.

| File | What it does |
|---|---|
| `training_model.py` | Makes the training model of a scene: the model as built here, or any RAMMS map |
| `compare.py` | Drives the full and the training model, takes them over curbs and has them pick things up, and checks that they agree |
| `bench.py` | Measures a scene's speed with many robots, on the GPU and on the processor |

```bash
# the robot on a floor with a curb
python mujoco/training/training_model.py mujoco/rammp_gen1/rammp_gen1_powered_front_scene.xml out/gen1 --arm stowed

# a RAMMS map: run it headless, save its scene, make the training model of that
python Scripts/headless/export_scene.py out/curb_full
python mujoco/training/training_model.py out/curb_full/scene.xml out/curb --arm stowed

python mujoco/training/compare.py --warp
python mujoco/training/bench.py out/curb/scene.xml
```

They need `mujoco` 3.11 and `numpy`; `--warp` and `bench.py` also need `mujoco-warp` 3.11.

## What is different in it

| | Full model | Training model |
|---|---|---|
| Omni wheel with a motor | 24 barrel rollers on a hub | a sphere on a ball joint, its motor turning it about the axle |
| Omni wheel without | 24 or 36 rollers on a hub | a sphere fixed to its arm, without friction but for the scrub of its two rows when the robot turns |
| Drive wheel | cylinder | capsule of the same radius and width (MuJoCo Warp gives a cylinder on a box one contact, a capsule two) |
| Linkages that only follow | bodies closed by constraints | part of what they hang on |
| Pieces that are boxes | convex meshes, from RAMMS | boxes |
| Drawing-only geoms | there | gone |

Names, masses, joints, motors and the rest of the model stay as they were, so a controller for one runs the other. Two things to know:

- **Read a powered omni wheel's speed from its actuator** (`actuator_velocity`), not from its joint. A ball joint's speed is given in the ball's own turning frame. The actuator's is about the axle in both models.
- **`--arm stowed` takes the arm out** (its joints, motors and `arm_stow`), as weight on the seat: for driving and curbs. The default, `--arm moving`, keeps it whole.

`training_model.convert` turns a state of the full model into one of the training model. The `home` keyframe comes across that way.

## Things in a map

RAMMS gives a prop the weight of its drawn mesh and its collision pieces together, at water's density: the grasp map's drinks can weighs 3 kg and its table 447 kg. For the arm they need real masses, and what is not to move is better fixed. Names are part of the prop's or its mesh's name:

```bash
python mujoco/training/training_model.py out/grasp_full/scene.xml out/grasp --mass soda_can=0.35 --mass milk=1 --fix table --drop cupboard
```

## Results

`compare.py --warp` on 2026-12-24 (MuJoCo and MuJoCo Warp 3.11.0, RTX 5090):

| | Full model | with round rollers | Training model | on MuJoCo Warp |
|---|---|---|---|---|
| Wheels at ±2 rad/s for 2 s, left | 94° | 119° | 119° | 119° |
| the same, right | −81° | −108° | −117° | −118° |
| An arc, wheels at 1 and 3 rad/s | 50° | 62° | 60° | 61° |
| Up a 15 cm curb: from the edge to stopped | 18.2 s | 18.2 s | 18.1 s | 18.1 s |
| worst pitch | 2.8° | 2.8° | 2.8° | 2.8° |
| Down a 15 cm curb: from the edge to stopped | 17.5 s | 17.3 s | 17.3 s | 17.3 s |
| least stability margin | 7.9 cm | 7.0 cm | 6.9 cm | 5.7 cm |
| A 300 g box lifted and held: slip in 5 s | 2.3 mm | 2.4 mm | 2.1 mm | 1.8 mm |
| A 350 g can | 3.7 mm | 3.3 mm | 3.4 mm | 5.8 mm |

Distances agree within 3 cm, and every other curb measurement within 0.2 s, 0.1° and 0.1 cm of clearance. The least stability margin is one instant's and moves by itself: the full model's own, down an 8 cm curb, is 5.8 cm on one machine and 8.8 cm on another.

The full model turns a quarter less than the others, and slides some 20 cm while it does. Its roller meshes have 16 sides and roll like it: pushed sideways at 0.5 m/s on its omni wheels alone, the robot stops within 17 cm. So driving is held against the full model with round rollers, an ellipsoid each; at curbs and with the arm all agree.
