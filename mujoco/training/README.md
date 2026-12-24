# A RAMMP Gen1 to train on

Training runs thousands of robots at once on the GPU ([the plan](../../doc/batched_training_plan.md)). RAMMS's own RAMMP Gen1 is heavy for that: 120 of its 170 degrees of freedom are the omni wheels' rollers. This folder makes a training model of any scene with that robot. For driving and curbs it is 14 times as fast as the full model, for the arm 8 times, and it does both the same way.

| File | What it does |
|---|---|
| `training_model.py` | Makes the training model of a scene: the model as built here, or any RAMMS map |
| `compare.py` | Weighs and measures the full and the training model, drives them, takes them through a gap, along a ledge and over curbs, has them pick things up, and checks that they agree |
| `bench.py` | Measures a scene's speed with many robots, on the GPU and on the processor |

```bash
# the robot on a floor with a curb
python mujoco/training/training_model.py mujoco/rammp_gen1/rammp_gen1_powered_front_scene.xml Saved/train/gen1 --arm stowed

# a RAMMS map: run it headless, save its scene, make the training model of that
python Scripts/headless/export_scene.py Saved/train/curb_full
python mujoco/training/training_model.py Saved/train/curb_full/scene.xml Saved/train/curb --arm stowed

python mujoco/training/compare.py --warp
python mujoco/training/bench.py Saved/train/curb/scene.xml
```

They need `mujoco` 3.11 and `numpy`; `--warp` and `bench.py` also need `mujoco-warp` 3.11, and `export_scene.py` needs `pyzmq` and `msgpack`. The training scene goes in a folder of its own, not beside the scene it is made from.

## What is different in it

| | Full model | Training model |
|---|---|---|
| Omni wheel with a motor | 24 barrel rollers on a hub | a sphere on a ball joint, its motor turning it about the axle |
| Omni wheel without | 24 or 36 rollers on a hub | a sphere fixed to its arm, without friction but for the scrub of its two rows when the robot turns |
| Drive wheel | cylinder | a thin disc at each edge of its tread (MuJoCo Warp gives a cylinder on a box one contact, the discs one each); 5 mm wider each side |
| Linkages that only follow | bodies closed by constraints | part of what they hang on, as posed at the lifts' zero |
| Pieces that are boxes | convex meshes, from RAMMS | boxes |
| Drawing-only geoms | there | gone |

Everything else stays as it was, names and masses included, so a controller for one runs the other. What to know:

- **A powered omni wheel is a ball, so do not read its joint.** The joint's speed is in the ball's own turning frame, and the motor's `actuator_length`, its angle, jumps at half a turn. Its speed is the motor's `actuator_velocity`, or `wheel_speed` in `rammp_gen1/build_rammp_gen1_mjcf.py`, which works for both models.
- **`--arm stowed` takes the arm out** (its joints, motors and `arm_stow`), as weight on the seat: for driving and curbs. The default, `--arm moving`, keeps it whole.
- **It coasts further.** The rollers' damping is gone: pushed sideways at 0.5 m/s on its omni wheels alone, it goes 3.8 m in 8 s, where the full model with round rollers goes 1.5 m. A powered omni wheel does not scrub when the robot turns.
- **A plane is the best floor.** On a box, MuJoCo Warp's contact normals for the discs are off by some 0.003 rad.

`training_model.convert` turns a state of the full model into one of the training model. The named keyframes come across that way.

## Things in a map

RAMMS gives a prop the weight of its drawn mesh and its collision pieces together, at water's density: the grasp map's drinks can weighs 3 kg and its table 447 kg. For the arm they need real masses, and what is not to move is better fixed. A name is any part of the prop's or its mesh's; robots are left alone, and what was found is printed:

```bash
python mujoco/training/training_model.py Saved/train/grasp_full/scene.xml Saved/train/grasp --mass soda_can=0.35 --mass milk=1 --fix table --drop cupboard
```

## Results

`compare.py --warp` on 2026-12-24 (MuJoCo and MuJoCo Warp 3.11.0, RTX 5090):

| | Full model | with round rollers | Training model | on MuJoCo Warp |
|---|---|---|---|---|
| Wheels at ±2 rad/s for 2 s, left | 94° | 119° | 119° | 119° |
| the same, right | −81° | −108° | −117° | −117° |
| An arc, wheels at 1 and 3 rad/s | 50° | 62° | 60° | 60° |
| Through a 75 cm gap in 6 s | 3.10 m | 3.10 m | 3.11 m | 3.11 m |
| A drive wheel over a ledge: roll | −6.4° | −6.6° | −7.5° | −7.6° |
| A 5 cm step met at 55°: how far in 4 s, not up it | 0.56 m | 0.78 m | 0.94 m | 0.94 m |
| Up a 15 cm curb: from the edge to stopped | 18.2 s | 18.2 s | 18.1 s | 18.1 s |
| worst pitch | 2.8° | 2.7° | 2.8° | 2.8° |
| Down a 15 cm curb: from the edge to stopped | 17.4 s | 17.4 s | 17.3 s | 17.3 s |
| least stability margin | 7.7 cm | 7.9 cm | 7.4 cm | 5.7 cm |
| A 300 g box lifted and held: slip in 5 s | 2.3 mm | 2.4 mm | 2.3 mm | 1.8 mm |

At the curbs every other measurement is within 0.2 s, 0.1° and 0.1 cm of clearance of the full model's. The least stability margin is one instant's and moves by itself: the full model's own, down an 8 cm curb, is 5.8 cm on one machine and 8.8 cm on another.

The full model turns a quarter less than the others, and slides some 20 cm while it does. Its roller meshes have 16 sides and roll like it: pushed sideways at 0.5 m/s on its omni wheels alone, the robot stops within 17 cm. So driving is held against the full model with round rollers, an ellipsoid each. With them it turns 9° less to the right than the training model, by the rollers' damping.
