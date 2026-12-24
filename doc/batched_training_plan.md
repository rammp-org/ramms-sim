# Batched training on MuJoCo Warp

**Status (2026-12-24): agreed; phase 1 is done, phase 2 is next.**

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
| MuJoCo on all 48 threads | 216,000 |
| 8,192 robots, MuJoCo Warp 3.11 | 230,000 |
| 4,096 robots, MuJoCo Warp 4.1 | 389,000 |
| The same, with the omni wheels' rollers fixed | 1,282,000 |
| MuJoCo on all threads, rollers fixed | 277,000 |

So the GPU is for many robots at once, never for the one in the editor, and MuJoCo on the processor is a strong baseline:
a small training job may not need the GPU.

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
2. **A training model of RAMMP Gen1.** The scene of any RAMMS map exported as one model file, and the omni wheels'
   rollers replaced by something cheaper that still slips sideways. *Done when* it drives, turns and climbs the curb
   within agreed limits of the full model, and the arm grasps as it does in the full model.
3. **Thousands of robots in one process.** Resets, randomisation, and RAMMS's torque limits, brakes and drive profiles
   applied to every robot, set up as mjlab tasks: reaching for and grasping an object with the arm, and climbing a curb.
   *Done when* a first policy for each trains on the PC.
4. **Back into RAMMS.** The policies run in headless instances on MuJoCo with cameras, and a sample of the training
   robots can be watched in Unreal. *Done when* a policy's results in training and in RAMMS can be compared side by side.
5. **Newton for soft bodies.** Seat cushions, cloth and other deformables.

## What a training model must get right

- **Rollers.** The omni wheels' free rollers are 120 of the chair's 170 degrees of freedom. Fixing them triples the
  GPU's speed, but the wheels then need another way to slip sideways.
- **What RAMMS does to the model while it runs.** Brakes, stops, torque limits and stiffened drives are edits of the
  MuJoCo model at every step. In a batch they have to be applied per robot.
- **Holding still.** RAMMS raises MuJoCo's noslip pass for what is parked or held. MuJoCo Warp 3.11 refuses it; 4.1 has
  it, at a fifth of the speed for one robot.
- **Object masses, for the arm.** MuJoCo weighs a prop from its visual mesh and its collision pieces together, and its
  default overcounts a concave mesh: the grasp map's table weighs 447 kg and its bottle 4.1 kg. They need real masses.
- **Agreement.** MuJoCo Warp ends the 2 s drive 3 cm (3.11) or 6 cm (4.1) from MuJoCo; rounding alone moves MuJoCo 3.11
  by 1.3 cm.
