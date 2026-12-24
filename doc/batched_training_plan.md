# Batched training on MuJoCo Warp

**Status (2026-12-24): agreed; phases 1 and 2 are done, phase 3 is next.**

Train policies for RAMMP's chairs and arms with thousands of simulated robots on one GPU, then run them in RAMMS, where
there are cameras, people and the robots' own controllers. [Parallel simulation](PARALLEL_SIM_PLAN.md) is the other half:
many complete RAMMS instances side by side, with rendering, for evaluation and for policies that need images.

## Why, and how fast

Measured on the PC (24-core Threadripper 9960X, RTX 5090) with RAMMP Gen1 on its curb map, in physics steps a second,
all robots together. Real time for one robot is 500.

| | Steps/s |
| --- | --- |
| One robot, MuJoCo on one core | 7,300 |
| One robot, MuJoCo Warp on the GPU | 480 (3.11), 640 (4.1) |
| 8 headless RAMMS instances | 9,900 |
| MuJoCo on all 48 threads | 219,000 |
| 8,192 robots, MuJoCo Warp | 242,000 (3.11), 439,000 (4.1) |

So the GPU is for many robots at once, never for the one in the editor. With this robot it is no faster than the
processor. With the [training model](../mujoco/training/README.md) of it, it is:

| | Degrees of freedom | 8,192 robots on the GPU | MuJoCo on all 48 threads |
| --- | --- | --- | --- |
| RAMMP Gen1 as RAMMS has it | 170 | 242,000 | 219,000 |
| Training model, for the arm | 40 | 1,964,000 | 395,000 |
| Training model, for driving and curbs (arm stowed) | 25 | 3,286,000 | 844,000 |

All with MuJoCo 3.11; 4.1 is about twice as fast again. These are for chairs driving about; climbing curbs and
running a policy cost more.

## Decisions

Taken on 2026-12-24.

1. **MuJoCo Warp directly, not through Newton.** It takes RAMMS's own compiled model. Newton imports the model and writes
   another from it, which loses sensors and keyframes and had to be corrected in several places
   ([RammsNewtonPhysics](https://github.com/rammp-org/ramms-newton-physics#readme)). mjlab, a training framework built on
   MuJoCo Warp, is the starting point for the training side.
2. **The first tasks are arm manipulation and curb climbing.**
3. **Start on MuJoCo 3.11**, the version in RAMMS. MuJoCo 3.11 and 4.1 end the same 2 s drive 7 cm apart, more than
   rounding explains. Moving RAMMS to MuJoCo 4 is a project of its own.
4. **Newton is for what MuJoCo lacks: soft bodies** (seat cushions, cloth), after the training work.

## Phases

1. **Make today's Newton backend safe and honest.** Done: a robot whose brakes it cannot carry stays on MuJoCo, the
   versions are pinned, a GPU that cannot be used is a failed test and not a skipped one, and contacts match MuJoCo's.
2. **A training model of RAMMP Gen1.** Done, in [`mujoco/training`](../mujoco/training/README.md). `Scripts/headless/export_scene.py` saves any RAMMS
   map's scene as one model file, and `training_model.py` makes the training model of it: each omni wheel is a sphere,
   on a ball joint its motor turns about the axle, instead of 24 to 36 rollers. It drives, climbs and descends curbs of
   8 and 15 cm, stops where the full model does at gaps, ledges and steps, and picks up a box and a can as it does, on
   MuJoCo and on MuJoCo Warp (`compare.py`).
3. **Thousands of robots in one process.** Resets, randomisation, and RAMMS's torque limits, brakes and drive profiles
   applied to every robot, set up as mjlab tasks: reaching for and grasping an object with the arm, and climbing a curb.
   *Done when* a first policy for each trains on the PC.
4. **Back into RAMMS.** The policies run in headless instances on MuJoCo with cameras, and a sample of the training
   robots can be watched in Unreal. *Done when* a policy's results in training and in RAMMS can be compared side by side.
5. **Newton for soft bodies.** Seat cushions, cloth and other deformables.

## What a training model must get right

- **Rollers.** Solved, but it brought up the full model's: their meshes have 16 sides and roll like it. Pushed sideways
  at 0.5 m/s on its omni wheels, RAMMP Gen1 stops within 17 cm, and it turns a quarter less than with round rollers. The
  training model is round. Until RAMMS's is too, a policy meets a chair in RAMMS that turns less than the one it learnt on.
- **What RAMMS does to the model while it runs.** Brakes, stops, torque limits and stiffened drives are edits of the
  MuJoCo model at every step. In a batch they have to be applied per robot.
- **Holding still.** RAMMS raises MuJoCo's noslip pass for what is parked or held. MuJoCo Warp 3.11 refuses it; 4.1 has
  it, at a fifth of the speed for one robot.
- **Object masses, for the arm.** MuJoCo weighs a prop from its visual mesh and its collision pieces together, and its
  default overcounts a concave mesh: the grasp map's table weighs 447 kg and its bottle 4.1 kg. `training_model.py`
  sets real ones (`--mass soda_can=0.35`) and fixes what is not to move; RAMMS's own maps still have the others.
- **Agreement.** MuJoCo Warp ends the 2 s drive 3 cm (3.11) or 6 cm (4.1) from MuJoCo; rounding alone moves MuJoCo 3.11
  by 1.3 cm.
