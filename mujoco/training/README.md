# A RAMMP Gen1 to train on

Training runs thousands of robots at once on the GPU ([the plan](../../doc/batched_training_plan.md)). RAMMS's own RAMMP Gen1 is heavy for that: 120 of its 170 degrees of freedom are the omni wheels' rollers. This folder makes a training model of any scene with that robot. For driving and curbs it is 21 times as fast as the full model, for the arm 13 times, and it does both the same way.

| File | What it does |
|---|---|
| `training_model.py` | Makes the training model of a scene: the model as built here, or any RAMMS map |
| `compare.py` | Weighs and measures the full and the training model, drives them, takes them through a gap, along a ledge and over curbs, has them pick things up, and checks that they agree |
| `bench.py` | Measures a scene's speed with many robots, on the GPU and on the processor |
| `train.py` | Trains a policy, thousands of robots at once: [Training a policy](#training-a-policy) |
| `arm_task.py`, `curb_task.py` | What there is to train: picking things up from a table, and crossing curbs |
| `check_policy.py` | Runs a trained policy on the full robot, and films it |
| `policies/` | A trained policy for each, and [how well they do](#training-a-policy) |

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
| Omni wheel without | 24 or 36 rollers on a hub | a sphere on the hub, with no more friction than pushing its rollers sideways takes, and the scrub of its two rows when the robot turns |
| Drive wheel | cylinder | a thin disc at each edge of its tread (MuJoCo Warp gives a cylinder on a box one contact, the discs one each); 5 mm wider each side |
| Linkages that only follow | bodies closed by constraints | part of what they hang on, as posed at the lifts' zero |
| Pieces that are boxes | convex meshes, from RAMMS | boxes |
| Drawing-only geoms | there | gone |

Everything else stays as it was, names and masses included, so a controller for one runs the other. What to know:

- **A powered omni wheel is a ball, so do not read its joint.** The joint's speed is in the ball's own turning frame, and the motor's `actuator_length`, its angle, jumps at half a turn. Its speed is the motor's `actuator_velocity`, or `wheel_speed` in `rammp_gen1/build_rammp_gen1_mjcf.py`, which works for both models.
- **`--arm stowed` takes the arm out** (its joints, motors and `arm_stow`), as weight on the seat: for driving and curbs. The default, `--arm moving`, keeps it whole.
- **`--chair parked` takes the chair's motion out**: it stands where it is, and only the arm moves.
- **It slips sideways more easily.** A powered omni wheel has neither its rollers' drag nor their scrub. Pushed sideways at 0.5 m/s on its omni wheels alone, the training model goes 0.71 m, the full one 0.24 m.
- **A plane is the best floor.** On a box, MuJoCo Warp's contact normals for the discs are off by some 0.003 rad.

`training_model.convert` turns a state of the full model into one of the training model. The named keyframes come across that way.

## Things in a map

RAMMS gives a prop the weight of its drawn mesh and its collision pieces together, at water's density: the grasp map's drinks can weighs 3 kg and its table 447 kg. For the arm they need real masses, and what is not to move is better fixed. A name is any part of the prop's or its mesh's; robots are left alone, and what was found is printed:

```bash
python mujoco/training/training_model.py Saved/train/grasp_full/scene.xml Saved/train/grasp --mass soda_can=0.35 --mass milk=1 --fix table --drop cupboard
```

## Training a policy

`train.py` trains with [mjlab](https://github.com/mujocolab/mjlab), a framework built on MuJoCo Warp, and PPO. It takes an environment of its own, with Python 3.10 to 3.13:

```bash
pip install torch --index-url https://download.pytorch.org/whl/cu128
pip install mjlab==1.6.2 "warp-lang==1.17.0"       # Warp 1.20 needs an NVIDIA driver of 580 or newer

python mujoco/training/train.py arm --out Saved/train/arm
python mujoco/training/check_policy.py arm Saved/train/arm/policy.onnx --clip arm.mp4
```

Install torch first: mjlab alone brings one without the GPU on Windows. `check_policy.py` needs `imageio-ffmpeg` for `--clip`.

| | `arm` | `curb` |
|---|---|---|
| The robot | the chair parked, its arm folded | the arm folded, 27 degrees of freedom |
| What it faces | a table 5 cm under to 40 cm over the arm's base; on it a box 4 to 7.4 cm wide, 6 to 20 cm high, 100 to 800 g | a curb of 1 to 15 cm, up or down, within 4° of square |
| What it is to do | pick the box up and hold it at a goal 10 to 30 cm up | cross at the speed asked for (15 to 30 cm/s), stop past it, its lifts back where they were |
| Success | the box held within 3 cm of the goal, upright and still, for half a second, and neither it nor the arm ever on the rider harder than 5 N | stopped within 10 cm of 35 cm past the edge for half a second, all six wheels down, level within 3° and its lifts within a fifth of their range of where they were; and on the way never leaning over 6°, nor its frame on anything harder than 50 N |
| What the policy sees | its joints, their speeds and targets, the gripper and the hand; the box, its size, the goal and the table from the arm's base; what it did last | its tilt and motion; its lifts, their targets and what they carry; its wheels' speeds; how far each wheel is past the edge and over the ground, how far it has to go, the step's height, its heading and the speed asked for; what it did last |
| What it sets, every 20 ms | how fast each joint's target moves, within what the Gen3's joints can do; how far the gripper is to close | where the six lifts are to go, at their own speed; the chair's speed and turning |
| Failure | the box over or off the table, or it or the arm touching the rider | the frame on the curb, leaning over 6°, or off its way |
| Varied | the box, the pads' friction, the chair's lean, noise on what it sees and an error of up to 6 mm each way in where the box and the table are | the seat's and the rider's weight, the wheels' grip, noise on what it sees and an error of up to 1.5 cm in where the curb is and 5 mm in how high |

- **The curb grows with the robot.** Each starts at 1 cm. One that crosses gets a higher curb, one that does not a lower one.
- **Sight is given, not trained.** The box's and the curb's places come from the simulation, with noise. In RAMMS or on the robot they are for perception to supply.
- **The rider is in the way.** The arm collides with the chair and a rough shape of its rider here, 1 cm bigger all round than in the check, so that it learns to go round them. In RAMMS the robot collides only with the world, so `check_policy.py` adds the rider to the full robot, and lets the arm collide with them and the chair.
- **A policy is one file**, `policy.onnx`: what it sees in, what it sets out. Its inputs are in the order of the task's observation groups, its outputs what `ArmAction` and `ChairAction` take.
- **Going on.** `--resume model_N.pt` goes on from a policy it has saved, which it does every 100 iterations. A file called `stop` in the output folder ends a run at the next of those.

The two in [`policies/`](policies) came out of the command above, one run each from nothing: `arm` in 3,000 iterations and 2.5 hours, `curb` in 1,500 and 2 hours, both at once on an RTX 5090. `check_policy.py` without a policy runs them. How many of 200 tries succeeded on 2026-12-24, each on the same 200:

| | Full model | Training model | on MuJoCo Warp |
|---|---|---|---|
| `arm` | 170 | 176 | 179 |
| `curb`, 5 to 15 cm, up and down | 200 | 200 | 200 |

- **`curb`** takes 6.5 to 13 s from 5 to 50 cm ahead of the edge to stopped past it, leans 5.4° at most and never puts its frame down.
- **`arm`** never touched the rider on the full robot. In 23 of its 30 failures there it knocked the box over or dropped it; in the other 7 it brought the box to within 5 cm of the goal but did not hold it there still and upright for long enough.

## How close the training model is

`compare.py --warp` on 2026-12-24 (MuJoCo and MuJoCo Warp 3.11.0, RTX 5090):

| | Full model | Training model | on MuJoCo Warp |
|---|---|---|---|
| Wheels at ±2 rad/s for 2 s, left | 110° | 106° | 106° |
| the same, right | −100° | −102° | −102° |
| An arc, wheels at 1 and 3 rad/s | 55° | 50° | 50° |
| Pushed ahead at 0.5 m/s, on its omni wheels alone | 1.07 m | 1.44 m | 1.44 m |
| Pushed sideways | 0.24 m | 0.71 m | 0.71 m |
| Through a 75 cm gap in 6 s | 3.10 m | 3.11 m | 3.11 m |
| A drive wheel over a 15 cm ledge: roll | −6.2° | −7.1° | −7.0° |
| A 5 cm step met at 55°: how far in 4 s, not up it | 0.73 m | 0.89 m | 0.89 m |
| Up a 15 cm curb: from the edge to stopped | 18.2 s | 18.1 s | 18.1 s |
| worst pitch | 2.8° | 2.8° | 2.8° |
| Down a 15 cm curb: from the edge to stopped | 17.4 s | 17.3 s | 17.3 s |
| stability margin | 9.6 cm | 9.6 cm | 8.8 cm |
| A 300 g box lifted and held: slip in 5 s | 0.5 mm | 0.6 mm | 0.6 mm |

At the curbs every other measurement is within 0.1 s, 0.1° and 0.1 cm of the full model's. The stability margin is the least but for 2% of the crossing: the very least is one instant's, and differs by centimetres from one machine to another.
